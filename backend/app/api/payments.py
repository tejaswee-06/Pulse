"""Merchant-facing payment routes. Every query is filtered by the authenticated merchant."""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..config import PAYTM_HOSTS
from ..context import AppContext
from ..models import (Merchant, PaymentOrder, PaymentTransaction, ProviderConnection, SalesOrder)
from ..schemas import CreateOrderRequest, CreateOrderResponse, DynamicQRRequest, POSPaymentRequest, PaymentList, PaymentOut, payment_to_out
from ..services.payments import OrderError, check_order_status, create_order, payload_for_stream
from .deps import current_merchant, current_merchant_stream, get_ctx, get_db, issue_stream_token

log = logging.getLogger("pulse.payments")
router = APIRouter(prefix="/api/v1/payments", tags=["payments"])


@router.post("/create-order", response_model=CreateOrderResponse, status_code=201)
def create_order_route(req: CreateOrderRequest, merchant: Merchant = Depends(current_merchant),
                       ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db)):
    try:
        order, token = create_order(db, ctx.settings, merchant, req, ctx.client_factory)
    except OrderError as e:
        raise HTTPException(e.status_code, e.detail) from None
    host = PAYTM_HOSTS[order.environment]
    return CreateOrderResponse(
        order_id=order.order_id, amount_paise=order.amount_paise, currency=order.currency, txn_token=token,
        token_expires_at=order.token_expires_at, mid=order.mid, paytm_host=host,
        checkout_script_url=f"{host}/merchantpgpui/checkoutjs/merchants/{order.mid}.js",
        environment_label="TEST" if order.is_test else "LIVE",
        link_state="LINKED" if order.customer_key else "UNMATCHED")




@router.post("/paytm-pos/initiate", status_code=201)
def initiate_paytm_pos_payment(req: POSPaymentRequest, merchant: Merchant = Depends(current_merchant),
                               ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db)):
    """Send an invoice payment request to an authorised Paytm ECR terminal. ACCEPTED is not SUCCESS."""
    from urllib.parse import urlsplit
    from ..context import resolve_secret
    from ..integrations.paytm.pos import PaytmPOSClient
    from ..services.payments import new_order_id, pending_txn_placeholder
    from ..models import OrderPaymentAllocation, ReconciliationIssue
    from ..database import utcnow

    candidates = list(db.scalars(select(ProviderConnection).where(
        ProviderConnection.merchant_id == merchant.merchant_id, ProviderConnection.provider == "PAYTM",
        ProviderConnection.channel == "POS_CARD", ProviderConnection.access_mode == "API",
        ProviderConnection.status == "ACTIVE")))
    if req.provider_connection_id is not None:
        candidates = [c for c in candidates if c.id == req.provider_connection_id]
    if not candidates:
        raise HTTPException(409, "No matching active, authorised Paytm POS/ECR connection is configured")
    if len(candidates) > 1:
        raise HTTPException(409, "Multiple POS terminals are configured; provide provider_connection_id")
    conn = candidates[0]
    if not conn.authorisation_ref or not conn.secret_reference or not conn.external_account_id or not conn.terminal_id:
        raise HTTPException(409, "Paytm POS connection needs merchant approval, MID, TID and a secret reference")
    capabilities = conn.capabilities or {}
    channel_id = str(capabilities.get("channel_id") or "")
    if not channel_id:
        raise HTTPException(409, "Paytm-provided ECR channel_id is required in connection capabilities")
    host = ctx.settings.paytm_pos_base_url
    if not host and conn.environment == "staging":
        host = "https://securestage.paytmpayments.com"
    if not host:
        raise HTTPException(503, "Set PAYTM_POS_BASE_URL to the production ECR host provided by Paytm")
    parsed = urlsplit(host)
    allowed = ("paytmpayments.com", "paytmpayments.in", "paytm.in")
    if parsed.scheme != "https" or not parsed.hostname or not any(
            parsed.hostname == d or parsed.hostname.endswith("." + d) for d in allowed):
        raise HTTPException(503, "Paytm POS endpoint must be an approved Paytm HTTPS domain")

    sales_order = db.scalar(select(SalesOrder).where(SalesOrder.sales_order_id == req.sales_order_id,
                                                   SalesOrder.merchant_id == merchant.merchant_id))
    if sales_order is None:
        raise HTTPException(404, "Sales order not found")
    if sales_order.status not in ("OPEN", "PARTIALLY_PAID"):
        raise HTTPException(409, "Only an unpaid or partially paid sales order can be sent to the POS terminal")
    already_allocated = db.scalar(select(func.coalesce(func.sum(OrderPaymentAllocation.allocated_paise), 0)).where(
        OrderPaymentAllocation.sales_order_id == sales_order.sales_order_id)) or 0
    due = max(0, sales_order.total_paise - already_allocated)
    amount = req.amount_paise or due
    if due <= 0 or amount > due:
        raise HTTPException(422, f"POS amount must be positive and no greater than the remaining invoice balance ({due} paise)")

    now = utcnow(); order_id = new_order_id()
    order = PaymentOrder(order_id=order_id, merchant_id=merchant.merchant_id,
        customer_key=sales_order.customer_key, campaign_id=sales_order.campaign_id,
        experiment_id=sales_order.experiment_id, assignment_arm=sales_order.assignment_arm,
        amount_paise=amount, currency="INR", channel="PAYTM_POS_ECR", mid=conn.external_account_id,
        environment=conn.environment, is_test=conn.environment != "production",
        sales_order_id=sales_order.sales_order_id, status="CREATED", created_at=now, updated_at=now)
    tx = PaymentTransaction(merchant_id=merchant.merchant_id, order_id=order_id,
        customer_key=sales_order.customer_key, source="PAYTM_LIVE", provider="PAYTM",
        provider_txn_id=pending_txn_placeholder(order_id), mid=conn.external_account_id,
        connection_id=conn.id, source_channel="PAYTM_POS_ECR", verification_level="PENDING_PROVIDER",
        data_freshness="REAL_TIME", external_order_ref=sales_order.external_order_ref,
        terminal_id=conn.terminal_id, outlet_id=conn.outlet_id, amount_paise=amount, currency="INR",
        verified_status="PENDING", txn_at=now, is_test=order.is_test, is_qualifying=False)
    db.add_all([order, tx]); db.commit()
    try:
        client = PaytmPOSClient(mid=conn.external_account_id, terminal_id=conn.terminal_id,
            merchant_key=resolve_secret(conn.secret_reference), host=host, channel_id=channel_id,
            version=str(capabilities.get("version") or "3.1"), timeout=ctx.settings.http_timeout_seconds)
        response = client.sale(merchant_transaction_id=order_id, amount_paise=amount,
            transaction_at=now, merchant_reference_no=sales_order.external_order_ref, payment_mode=req.payment_mode)
    except Exception as exc:
        order.status, order.anomaly, order.next_status_check_at = "INITIATE_FAILED", "POS_ECR_REQUEST_FAILED", None
        tx.verified_status, tx.provider_status, tx.anomaly = "UNKNOWN", "REQUEST_ERROR", "POS_ECR_REQUEST_FAILED"
        db.commit()
        log.warning("Paytm POS ECR sale request failed order=%s err=%s", order_id, type(exc).__name__)
        raise HTTPException(502, "Paytm POS request failed; check terminal connectivity and ECR configuration") from None
    if response["result_status"].upper() == "A":
        order.status, order.next_status_check_at = "POS_ACCEPTED", utcnow() + timedelta(seconds=10)
        tx.provider_status = "ACCEPTED"
    else:
        order.status, order.anomaly, order.next_status_check_at = "FAILED", "POS_ECR_NOT_ACCEPTED", None
        tx.provider_status, tx.verified_status, tx.anomaly = response["result_status"] or "F", "FAILED", "POS_ECR_NOT_ACCEPTED"
    db.commit()
    return {"order_id": order_id, "sales_order_id": sales_order.sales_order_id,
            "merchant_transaction_id": order_id, "amount_paise": amount,
            "terminal_id": conn.terminal_id, "request_state": order.status,
            "result_code": response["result_code"], "message": response["result_message"],
            "note": "Paytm ECR ACCEPTED only means the terminal accepted the request. Call verify after the customer completes payment; PULSE records SUCCESS only after status enquiry."}


@router.post("/paytm-pos/{order_id}/verify", response_model=PaymentOut)
def verify_paytm_pos_payment(order_id: str, merchant: Merchant = Depends(current_merchant),
                             ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db)):
    """Check ECR status; validate MID/TID/merchant order/amount before a payment can count."""
    from ..context import resolve_secret
    from ..integrations.paytm.pos import PaytmPOSClient
    from ..models import OrderPaymentAllocation, StatusCheckAttempt, ReconciliationIssue
    from ..services.customers import recompute_customer_summary, refresh_qualifying
    from ..services.all_channels import allocate_to_sales_order
    from ..database import utcnow

    order = _own_order(db, merchant, order_id)
    if order.channel != "PAYTM_POS_ECR":
        raise HTTPException(409, "This is not a Paytm POS/ECR payment")
    conn = db.scalar(select(ProviderConnection).where(ProviderConnection.id == db.scalar(
        select(PaymentTransaction.connection_id).where(PaymentTransaction.order_id == order_id)),
        ProviderConnection.merchant_id == merchant.merchant_id, ProviderConnection.status == "ACTIVE"))
    if conn is None or not conn.secret_reference or not conn.terminal_id:
        raise HTTPException(503, "Authorised Paytm POS terminal connection is unavailable")
    host = ctx.settings.paytm_pos_base_url or ("https://securestage.paytmpayments.com" if order.environment == "staging" else "")
    if not host:
        raise HTTPException(503, "PAYTM_POS_BASE_URL is required for production POS status checks")
    try:
        client = PaytmPOSClient(mid=order.mid, terminal_id=conn.terminal_id,
            merchant_key=resolve_secret(conn.secret_reference), host=host,
            channel_id=str((conn.capabilities or {}).get("channel_id") or ""),
            version=str((conn.capabilities or {}).get("version") or "3.1"),
            timeout=ctx.settings.http_timeout_seconds)
        checked = client.status(merchant_transaction_id=order.order_id, transaction_at=order.created_at)
    except Exception as exc:
        log.warning("Paytm POS status enquiry failed order=%s err=%s", order_id, type(exc).__name__)
        raise HTTPException(502, "Paytm POS status could not be checked; payment remains unconfirmed") from None

    body = checked["body"]; tx = db.scalar(select(PaymentTransaction).where(PaymentTransaction.order_id == order_id))
    order.status_check_count += 1
    status = checked["verified_status"]
    identity_ok = (str(body.get("paytmMid") or "") == order.mid and
        str(body.get("paytmTid") or "") == conn.terminal_id and
        str(body.get("merchantTransactionId") or "") == order.order_id)
    try:
        amount_ok = int(str(body.get("transactionAmount"))) == order.amount_paise
    except (TypeError, ValueError):
        amount_ok = False
    changed = False
    if not identity_ok:
        order.status, order.anomaly, tx.anomaly = "MANUAL_REVIEW", "POS_IDENTITY_MISMATCH", "POS_IDENTITY_MISMATCH"
        tx.verified_status = "UNKNOWN"
        db.add(ReconciliationIssue(merchant_id=merchant.merchant_id, connection_id=conn.id,
            payment_transaction_id=tx.id, sales_order_id=order.sales_order_id, issue_type="POS_IDENTITY_MISMATCH",
            severity="CRITICAL", detail="Paytm POS status response did not match MID, TID and merchantTransactionId"))
        changed = True
    elif status == "SUCCESS" and not amount_ok:
        order.status, order.anomaly, tx.anomaly = "AMOUNT_MISMATCH", "POS_AMOUNT_MISMATCH", "POS_AMOUNT_MISMATCH"
        tx.verified_status = "UNKNOWN"; changed = True
    elif status == "SUCCESS":
        acquirement = str(body.get("acquirementId") or order.order_id)[:80]
        duplicate = db.scalar(select(PaymentTransaction.id).where(
            PaymentTransaction.merchant_id == merchant.merchant_id, PaymentTransaction.provider == "PAYTM",
            PaymentTransaction.provider_txn_id == acquirement, PaymentTransaction.id != tx.id))
        if duplicate:
            order.status, order.anomaly, tx.anomaly = "MANUAL_REVIEW", "POS_DUPLICATE_ACQUIRER_ID", "POS_DUPLICATE_ACQUIRER_ID"
            tx.verified_status = "UNKNOWN"
            db.add(ReconciliationIssue(merchant_id=merchant.merchant_id, connection_id=conn.id,
                payment_transaction_id=tx.id, issue_type="POS_DUPLICATE_ACQUIRER_ID", severity="CRITICAL",
                detail="Paytm POS acquirementId already belongs to another transaction"))
        else:
            tx.provider_txn_id = acquirement
            tx.bank_txn_id = str(body.get("retrievalReferenceNo") or "")[:80] or None
            tx.payment_mode = str(body.get("payMethod") or "")[:20] or None
            tx.provider_status, tx.verified_status = checked["result_status"], "SUCCESS"
            tx.verification_level, tx.data_freshness = "POS_STATUS_VERIFIED", "REAL_TIME"
            tx.txn_at = utcnow(); tx.anomaly = order.anomaly = None
            order.status, order.next_status_check_at = "PAID", None
            refresh_qualifying(tx)
            so = db.get(SalesOrder, order.sales_order_id) if order.sales_order_id else None
            if so is not None:
                allocate_to_sales_order(db, tx, so, amount_paise=tx.net_paise)
            if tx.customer_key:
                recompute_customer_summary(db, ctx.settings, merchant.merchant_id, tx.customer_key)
            changed = True
    elif status == "FAILED":
        tx.provider_status, tx.verified_status = checked["result_status"], "FAILED"
        order.status, order.next_status_check_at = "FAILED", None
        changed = True
    else:
        tx.provider_status = checked["result_status"] or "UNKNOWN"
        order.status, order.next_status_check_at = "POS_ACCEPTED", utcnow() + timedelta(seconds=10)

    db.add(StatusCheckAttempt(order_id=order_id, merchant_id=merchant.merchant_id, trigger="POS_STATUS",
        result_status=checked["result_status"] or None, signature_valid=None,
        outcome=f"POS_STATUS:{checked['verified_status']}"))
    db.commit()
    if changed:
        from ..services.payments import payload_for_stream
        # Stream event payload is shaped like payment.updated but only after successful state changes.
        ctx.broker.publish(merchant.merchant_id, "payment.updated",
            {"payment": payment_to_out(tx, campaign_id=order.campaign_id, assignment_arm=order.assignment_arm).model_dump(mode="json")})
    return payment_to_out(tx, campaign_id=order.campaign_id, assignment_arm=order.assignment_arm)


@router.post("/dynamic-qr", status_code=201)
def create_dynamic_qr(req: DynamicQRRequest, merchant: Merchant = Depends(current_merchant),
                      ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db)):
    """Create a Paytm order-specific UPI QR for a merchant-authorised/enabled DQR connection."""
    from types import SimpleNamespace
    from ..context import resolve_secret
    from ..integrations.paytm.qr import PaytmDynamicQRClient, PaytmQRError
    from ..models import PaymentTransaction
    from ..services.payments import new_order_id, pending_txn_placeholder
    from ..services.customers import recompute_customer_summary
    from ..database import utcnow

    candidates = list(db.scalars(select(ProviderConnection).where(
        ProviderConnection.merchant_id == merchant.merchant_id,
        ProviderConnection.provider == "PAYTM", ProviderConnection.channel == "DYNAMIC_QR",
        ProviderConnection.status == "ACTIVE", ProviderConnection.access_mode == "API")))
    if req.provider_connection_id is not None:
        candidates = [c for c in candidates if c.id == req.provider_connection_id]
    if not candidates:
        raise HTTPException(409, "No matching active, authorised Paytm Dynamic QR connection is configured")
    if len(candidates) > 1:
        raise HTTPException(409, "Multiple Dynamic QR terminals are configured; provide provider_connection_id")
    conn = candidates[0]
    if not conn.authorisation_ref or not conn.secret_reference or not conn.external_account_id or not conn.terminal_id:
        raise HTTPException(409, "Dynamic QR connection is missing Paytm authorisation, MID, terminal ID or secret reference")
    client_id = str((conn.capabilities or {}).get("client_id") or ctx.settings.paytm_client_id or "")
    if not client_id:
        raise HTTPException(503, "PAYTM_CLIENT_ID must be configured as provided by Paytm")
    host = ctx.settings.paytm_dqr_base_url
    if not host and conn.environment == "staging":
        host = "https://securestage.paytmpayments.com"
    if not host:
        raise HTTPException(503, "Set PAYTM_DQR_BASE_URL to the production endpoint approved by Paytm")
    from urllib.parse import urlsplit
    parsed_host = urlsplit(host)
    allowed_hosts = ("paytmpayments.com", "paytmpayments.in", "paytm.in")
    if parsed_host.scheme != "https" or not parsed_host.hostname or not any(
            parsed_host.hostname == d or parsed_host.hostname.endswith("." + d) for d in allowed_hosts):
        raise HTTPException(503, "Paytm Dynamic QR endpoint must be a verified Paytm HTTPS domain")

    sales_order = db.scalar(select(SalesOrder).where(
        SalesOrder.sales_order_id == req.sales_order_id, SalesOrder.merchant_id == merchant.merchant_id))
    if sales_order is None:
        raise HTTPException(404, "Sales order not found")
    if sales_order.status != "OPEN":
        raise HTTPException(409, "Only an OPEN, unpaid sales order can create a Dynamic QR")
    if sales_order.total_paise <= 0:
        raise HTTPException(422, "Sales order total must be positive")
    if db.scalar(select(PaymentOrder.order_id).where(PaymentOrder.sales_order_id == sales_order.sales_order_id)):
        raise HTTPException(409, "A payment order already exists for this sales order")

    now = utcnow()
    order_id = new_order_id()
    order = PaymentOrder(order_id=order_id, merchant_id=merchant.merchant_id,
                         customer_key=sales_order.customer_key, campaign_id=sales_order.campaign_id,
                         experiment_id=sales_order.experiment_id, assignment_arm=sales_order.assignment_arm,
                         amount_paise=sales_order.total_paise, currency="INR", channel="PAYTM_DYNAMIC_QR",
                         mid=conn.external_account_id, environment=conn.environment,
                         is_test=conn.environment != "production", sales_order_id=sales_order.sales_order_id,
                         status="CREATED", created_at=now, updated_at=now)
    tx = PaymentTransaction(merchant_id=merchant.merchant_id, order_id=order_id,
                            customer_key=sales_order.customer_key, source="PAYTM_LIVE", provider="PAYTM",
                            provider_txn_id=pending_txn_placeholder(order_id), mid=conn.external_account_id,
                            connection_id=conn.id, source_channel="PAYTM_DYNAMIC_QR",
                            verification_level="PENDING_PROVIDER", data_freshness="REAL_TIME",
                            external_order_ref=sales_order.external_order_ref, terminal_id=conn.terminal_id,
                            outlet_id=conn.outlet_id, amount_paise=sales_order.total_paise, currency="INR",
                            verified_status="PENDING", txn_at=now, is_test=order.is_test, is_qualifying=False)
    db.add(order); db.add(tx); db.commit()

    try:
        key = resolve_secret(conn.secret_reference)
        qr_client = PaytmDynamicQRClient(mid=conn.external_account_id, merchant_key=key,
                                           client_id=client_id, host=host,
                                           channel_id=str((conn.capabilities or {}).get("channel_id") or "WEB"),
                                           timeout=ctx.settings.http_timeout_seconds)
        result = qr_client.create_qr(order_id=order_id, amount_paise=sales_order.total_paise,
                                     pos_id=conn.terminal_id, order_details=req.order_details,
                                     invoice_details=req.invoice_details or sales_order.external_order_ref,
                                     display_name=req.display_name)
    except Exception as exc:
        order.status, order.anomaly = "INITIATE_FAILED", "DYNAMIC_QR_CREATE_FAILED"
        db.commit()
        log.warning("Paytm Dynamic QR create failed order=%s err=%s", order_id, type(exc).__name__)
        raise HTTPException(502, "Could not create the Paytm Dynamic QR; check merchant DQR entitlement and provider configuration") from None

    order.qr_code_id, order.qr_data = result.qr_code_id, result.qr_data[:3000]
    order.status, order.updated_at = "QR_CREATED", utcnow()
    order.next_status_check_at = utcnow() + timedelta(seconds=15)
    db.commit()
    return {"order_id": order_id, "sales_order_id": sales_order.sales_order_id,
            "amount_paise": order.amount_paise, "currency": "INR", "qr_code_id": result.qr_code_id,
            "qr_data": result.qr_data, "qr_image_base64": result.image_base64,
            "environment_label": "TEST" if order.is_test else "LIVE",
            "verification_state": "PENDING_PAYMENT", "data_freshness": "REAL_TIME"}


@router.post("/dynamic-qr/{order_id}/verify", response_model=PaymentOut)
def verify_dynamic_qr(order_id: str, merchant: Merchant = Depends(current_merchant),
                     ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db)):
    """Verify a DQR payment server-to-server; never infer success from a payer screenshot."""
    from types import SimpleNamespace
    from ..context import resolve_secret
    from ..integrations.paytm.client import PaytmClient, PaytmCredentials
    from ..services.payments import apply_status_result, payload_for_stream
    from ..config import PAYTM_HOSTS
    order = _own_order(db, merchant, order_id)
    if order.channel != "PAYTM_DYNAMIC_QR":
        raise HTTPException(409, "This is not a Dynamic QR order")
    tx_for_connection = db.scalar(select(PaymentTransaction).where(PaymentTransaction.order_id == order.order_id))
    conn = db.get(ProviderConnection, tx_for_connection.connection_id) if tx_for_connection and tx_for_connection.connection_id else None
    if conn is None or conn.merchant_id != merchant.merchant_id or conn.provider != "PAYTM" or conn.channel != "DYNAMIC_QR" or conn.status != "ACTIVE" or not conn.secret_reference:
        raise HTTPException(503, "Paytm Dynamic QR connection is unavailable")
    try:
        key = resolve_secret(conn.secret_reference)
        # DQR status uses the same Paytm environment host as QR creation. Production DQR
        # endpoint is merchant-specific/approved and therefore must be configured explicitly.
        dqr_host = ctx.settings.paytm_dqr_base_url or PAYTM_HOSTS[order.environment]
        status_client = PaytmClient(PaytmCredentials(mid=order.mid, merchant_key=key,
                                  website_name=ctx.settings.paytm_website_name, host=dqr_host),
                                  timeout=ctx.settings.http_timeout_seconds)
        result = status_client.transaction_status(order.order_id)
    except Exception as exc:
        log.warning("Paytm Dynamic QR status failed order=%s err=%s", order.order_id, type(exc).__name__)
        raise HTTPException(502, "Paytm status could not be checked; payment remains unconfirmed") from None
    outcome = apply_status_result(db, ctx.settings, order, result, "DYNAMIC_QR_MANUAL")
    db.commit()
    if outcome.changed:
        ctx.broker.publish(order.merchant_id, "payment.updated", payload_for_stream(db, outcome))
    tx = db.scalar(select(PaymentTransaction).where(PaymentTransaction.order_id == order.order_id))
    return payment_to_out(tx, campaign_id=order.campaign_id, assignment_arm=order.assignment_arm)

def _campaign_map(db: Session, order_ids: list[str]) -> dict[str, tuple[str | None, str | None]]:
    if not order_ids:
        return {}
    rows = db.execute(select(PaymentOrder.order_id, PaymentOrder.campaign_id, PaymentOrder.assignment_arm)
                      .where(PaymentOrder.order_id.in_(order_ids)))
    return {oid: (c, a) for oid, c, a in rows}


@router.get("", response_model=PaymentList)
def list_payments(merchant: Merchant = Depends(current_merchant), db: Session = Depends(get_db),
                  status: str | None = Query(None, pattern="^(PENDING|SUCCESS|FAILED|UNKNOWN)$",
                                             description="verified status"),
                  source: str | None = Query(None, min_length=1, max_length=32, pattern="^[A-Z0-9_]+$"),
                  customer_key: str | None = Query(None, max_length=64),
                  linked: bool | None = Query(None, description="true = linked customer, false = unmatched"),
                  search: str | None = Query(None, alias="q", min_length=1, max_length=80,
                                             description="search transaction / order / invoice id or customer key"),
                  since: datetime | None = None, until: datetime | None = None,
                  limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0)):
    q = select(PaymentTransaction).where(PaymentTransaction.merchant_id == merchant.merchant_id)
    if status:
        q = q.where(PaymentTransaction.verified_status == status)
    if source:
        q = q.where(PaymentTransaction.source == source)
    if customer_key:
        q = q.where(PaymentTransaction.customer_key == customer_key)
    if linked is not None:
        q = q.where(PaymentTransaction.customer_key.is_not(None) if linked
                    else PaymentTransaction.customer_key.is_(None))
    if search:
        like = "%" + search.strip().replace("%", "").replace("_", "\\_") + "%"
        q = q.where(or_(PaymentTransaction.provider_txn_id.ilike(like, escape="\\"),
                        PaymentTransaction.order_id.ilike(like, escape="\\"),
                        PaymentTransaction.external_order_ref.ilike(like, escape="\\"),
                        PaymentTransaction.customer_key.ilike(like, escape="\\")))
    if since:
        q = q.where(PaymentTransaction.txn_at >= since)
    if until:
        q = q.where(PaymentTransaction.txn_at <= until)
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = list(db.scalars(q.order_by(PaymentTransaction.txn_at.desc(), PaymentTransaction.id.desc())
                           .limit(limit).offset(offset)))
    cmap = _campaign_map(db, [r.order_id for r in rows if r.order_id])
    items = [payment_to_out(r, campaign_id=cmap.get(r.order_id, (None, None))[0],
                            assignment_arm=cmap.get(r.order_id, (None, None))[1]) for r in rows]
    return PaymentList(items=items, total=total, limit=limit, offset=offset)



@router.post("/stream-token")
def create_stream_token(merchant: Merchant = Depends(current_merchant), db: Session = Depends(get_db)):
    token, expires = issue_stream_token(db, merchant.merchant_id, ttl_seconds=120)
    return {"stream_token": token, "expires_at_epoch": expires, "expires_in_seconds": 120,
            "stream_url": f"/api/v1/payments/stream?stream_token={token}"}

@router.get("/stream")
async def stream_payments(request: Request, merchant: Merchant = Depends(current_merchant_stream),
                          ctx: AppContext = Depends(get_ctx)):
    """Server-Sent Events: verified payment updates for THIS merchant only."""
    q = ctx.broker.subscribe(merchant.merchant_id)
    heartbeat = ctx.settings.sse_heartbeat_seconds

    async def gen():
        try:
            ready = {"merchant_id": merchant.merchant_id, "environment_label": ctx.settings.environment_label}
            yield f"event: ready\ndata: {json.dumps(ready)}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=heartbeat)
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
                    continue
                yield f"id: {ev['id']}\nevent: {ev['type']}\ndata: {json.dumps(ev['data'])}\n\n"
        finally:
            ctx.broker.unsubscribe(merchant.merchant_id, q)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def _own_order(db: Session, merchant: Merchant, order_id: str) -> PaymentOrder:
    order = db.get(PaymentOrder, order_id)
    if order is None or order.merchant_id != merchant.merchant_id:
        raise HTTPException(404, "Order not found")        # identical for "missing" and "someone else's"
    return order


@router.get("/orders/{order_id}", response_model=PaymentOut)
def get_order_payment(order_id: str, merchant: Merchant = Depends(current_merchant), db: Session = Depends(get_db)):
    """Poll target for the checkout page: shows PENDING until the backend has verified a final status."""
    order = _own_order(db, merchant, order_id)
    tx = db.scalar(select(PaymentTransaction).where(PaymentTransaction.order_id == order.order_id))
    return payment_to_out(tx, campaign_id=order.campaign_id, assignment_arm=order.assignment_arm)


@router.post("/orders/{order_id}/verify", response_model=PaymentOut)
def verify_order(order_id: str, merchant: Merchant = Depends(current_merchant), ctx: AppContext = Depends(get_ctx),
                 db: Session = Depends(get_db)):
    """Ask the backend to confirm the order with Paytm's Transaction Status API now (never trusts the browser)."""
    order = _own_order(db, merchant, order_id)
    outcome = check_order_status(db, ctx.settings, ctx.client_factory, order, "MANUAL")
    db.commit()
    if outcome is not None and outcome.changed:
        ctx.broker.publish(order.merchant_id, "payment.updated", payload_for_stream(db, outcome))
    tx = db.scalar(select(PaymentTransaction).where(PaymentTransaction.order_id == order.order_id))
    return payment_to_out(tx, campaign_id=order.campaign_id, assignment_arm=order.assignment_arm)
