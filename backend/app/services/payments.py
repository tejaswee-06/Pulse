"""Order creation and verified-status application (the only code that may mark money as received)."""
from __future__ import annotations

import logging
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings
from ..database import utcnow
from ..integrations.paytm.client import PaytmClient, PaytmError, StatusResult
from ..models import (Customer, CustomerPaymentSummary, Merchant, MerchantPaytmConnection, PaymentOrder,
                      PaymentTransaction, StatusCheckAttempt)
from ..schemas import CreateOrderRequest, payment_to_out, summary_to_out
from .customers import recompute_customer_summary, refresh_qualifying

log = logging.getLogger("pulse.payments")

TOKEN_TTL = timedelta(minutes=15)   # Paytm documents txnToken validity as 15 minutes
# Paytm "delayed notification" status-query schedule (guide §10): bounded, stops at a terminal status.
CHECK_SCHEDULE = [timedelta(minutes=m) for m in (15, 30, 60, 360, 720, 1440, 2880, 4320)]


class OrderError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code, self.detail = status_code, detail


def new_order_id() -> str:
    # Paytm orderId: alphanumeric plus @ - _ . ; <= 50 chars. Pulse ids are opaque and unguessable.
    return "PLS" + secrets.token_hex(10).upper()


def pending_txn_placeholder(order_id: str) -> str:
    return f"PENDING:{order_id}"


def next_check_time(order: PaymentOrder) -> datetime | None:
    i = order.status_check_count
    return order.created_at + CHECK_SCHEDULE[i] if i < len(CHECK_SCHEDULE) else None


def compute_amount(req: CreateOrderRequest, settings: Settings) -> int:
    total = sum(i.unit_price_paise * i.quantity - i.discount_paise + i.tax_paise for i in req.items) if req.items else None
    if req.items and any(i.discount_paise > i.unit_price_paise * i.quantity for i in req.items):
        raise OrderError(422, "an item discount cannot exceed its line gross amount")
    if total is not None and req.amount_paise is not None and total != req.amount_paise:
        raise OrderError(422, "amount_paise does not match the bill computed from items")
    amount = total if total is not None else req.amount_paise
    assert amount is not None
    if amount < settings.min_order_paise or amount > settings.max_order_paise:
        raise OrderError(422, f"amount must be between {settings.min_order_paise} and "
                              f"{settings.max_order_paise} paise")
    return amount


def create_order(db: Session, settings: Settings, merchant: Merchant, req: CreateOrderRequest,
                 client_factory) -> tuple[PaymentOrder, str]:
    """Saves the order (with customer/campaign links) BEFORE calling Paytm, then initiates. Returns (order, token)."""
    amount = compute_amount(req, settings)
    conn = db.scalar(select(MerchantPaytmConnection).where(
        MerchantPaytmConnection.merchant_id == merchant.merchant_id, MerchantPaytmConnection.status == "ACTIVE"))
    if conn is None:
        raise OrderError(409, "No active Paytm connection for this merchant")
    if req.customer_key is not None and db.get(Customer, (merchant.merchant_id, req.customer_key)) is None:
        # Same answer for "unknown" and "belongs to another merchant": no cross-tenant probing.
        raise OrderError(404, "customer_key not found for this merchant")

    now = utcnow()
    order_id = new_order_id()
    sales_order_id = None
    if req.items:
        from types import SimpleNamespace
        from .sales import create_sales_order
        lines = [SimpleNamespace(sku=i.sku, name=i.name or i.sku, category=i.category, unit=i.unit,
                                 quantity=i.quantity, unit_price_paise=i.unit_price_paise,
                                 discount_paise=i.discount_paise, tax_paise=i.tax_paise,
                                 unit_cogs_paise=i.unit_cogs_paise) for i in req.items]
        sale_payload = SimpleNamespace(
            external_order_ref=req.external_order_ref or order_id, customer_key=req.customer_key,
            order_at=now, status="OPEN", items=lines, total_paise=amount,
            campaign_id=req.campaign_id, experiment_id=req.experiment_id,
            assignment_arm=req.assignment_arm, is_test=settings.is_test_environment)
        sales_order = create_sales_order(db, merchant, sale_payload, source="PULSE_CHECKOUT")
        sales_order_id = sales_order.sales_order_id
    order = PaymentOrder(
        order_id=order_id, merchant_id=merchant.merchant_id, customer_key=req.customer_key,
        campaign_id=req.campaign_id, experiment_id=req.experiment_id, assignment_arm=req.assignment_arm,
        exposure_ref=req.exposure_ref, amount_paise=amount, currency="INR", mid=conn.mid,
        environment=conn.environment, is_test=conn.environment != "production", sales_order_id=sales_order_id, status="CREATED",
        created_at=now, updated_at=now,
    )
    db.add(order)
    db.add(PaymentTransaction(
        merchant_id=merchant.merchant_id, order_id=order.order_id, customer_key=req.customer_key,
        source="PAYTM_LIVE", provider="PAYTM", provider_txn_id=pending_txn_placeholder(order.order_id),
        mid=conn.mid, amount_paise=amount, currency="INR", verified_status="PENDING", txn_at=now,
        is_test=order.is_test, is_qualifying=False))
    db.commit()   # the order must exist before Paytm can ever send a webhook for it

    try:
        client: PaytmClient = client_factory(conn)
        callback = settings.paytm_callback_url
        if not callback:
            raise PaytmError("PAYTM_CALLBACK_URL is not configured")
        token = client.initiate_transaction(order_id=order.order_id, amount_paise=amount,
                                            cust_id=req.customer_key or f"GUEST_{order.order_id}",
                                            callback_url=callback)
    except Exception as exc:
        order.status, order.anomaly = "INITIATE_FAILED", "INITIATE_FAILED"
        db.commit()
        log.warning("initiate failed order=%s err=%s", order.order_id, type(exc).__name__)
        raise OrderError(502, "Could not start the Paytm checkout; please retry") from None

    order.status = "INITIATED"
    order.token_expires_at = now + TOKEN_TTL
    order.next_status_check_at = next_check_time(order)   # reconciliation safety net if the webhook never arrives
    db.commit()
    return order, token


@dataclass
class ApplyOutcome:
    changed: bool
    tx: PaymentTransaction
    summary: CustomerPaymentSummary | None
    note: str


def _parse_txn_time(value: str | None, fallback: datetime) -> datetime:
    """Paytm 'yyyy-MM-dd HH:mm:ss[.S]' is IST; stored as UTC."""
    if not value:
        return fallback
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(value.strip(), fmt).replace(tzinfo=ZoneInfo("Asia/Kolkata")).astimezone(
                timezone.utc)
        except ValueError:
            continue
    return fallback


def record_attempt(db: Session, order: PaymentOrder, trigger: str, result: StatusResult | None, outcome: str) -> None:
    db.add(StatusCheckAttempt(order_id=order.order_id, merchant_id=order.merchant_id, trigger=trigger,
                              result_status=result.result_status if result else None,
                              signature_valid=result.signature_valid if result else None, outcome=outcome[:200]))


def apply_status_result(db: Session, settings: Settings, order: PaymentOrder, result: StatusResult,
                        trigger: str) -> ApplyOutcome:
    """Validate a Transaction Status response against the stored order and update state exactly once.

    Nothing is marked successful unless: signature valid, MID + ORDERID match, amount/currency match,
    status is terminal SUCCESS. SUCCESS is never downgraded; counted at most once per order.
    """
    tx = db.scalar(select(PaymentTransaction).where(PaymentTransaction.order_id == order.order_id))
    assert tx is not None, "order without transaction row"
    now = utcnow()
    order.status_check_count += 1

    def finish(note: str, changed: bool = False) -> ApplyOutcome:
        record_attempt(db, order, trigger, result, note)
        order.updated_at = now
        refresh_qualifying(tx)
        summary = None
        if tx.customer_key and changed:
            summary = recompute_customer_summary(db, settings, order.merchant_id, tx.customer_key)
        return ApplyOutcome(changed, tx, summary, note)

    if not result.signature_valid:
        order.next_status_check_at = next_check_time(order)
        log.warning("SECURITY status response with invalid signature order=%s", order.order_id)
        return finish("INVALID_RESPONSE_SIGNATURE")
    if result.mid != order.mid or result.order_id != order.order_id:
        order.anomaly = tx.anomaly = "MID_OR_ORDER_MISMATCH"
        order.next_status_check_at = None
        log.warning("SECURITY status response MID/ORDERID mismatch order=%s", order.order_id)
        return finish("MID_OR_ORDER_MISMATCH")

    status = result.verified_status
    if status == "SUCCESS":
        if result.amount_paise != order.amount_paise or (result.currency or "INR") != order.currency:
            order.status, order.anomaly, tx.anomaly = "AMOUNT_MISMATCH", "AMOUNT_MISMATCH", "AMOUNT_MISMATCH"
            tx.verified_status, order.next_status_check_at = "UNKNOWN", None
            log.warning("amount mismatch order=%s expected=%s got=%s", order.order_id, order.amount_paise,
                        result.amount_paise)
            return finish("AMOUNT_MISMATCH", changed=True)
        if tx.verified_status == "SUCCESS" and tx.provider_txn_id == result.txn_id:
            order.next_status_check_at = None
            return finish("ALREADY_APPLIED")                       # idempotent replay
        tx.verified_status, tx.provider_status = "SUCCESS", result.result_status
        tx.provider_txn_id = result.txn_id or tx.provider_txn_id
        tx.bank_txn_id, tx.payment_mode = result.bank_txn_id, result.payment_mode
        tx.txn_at = _parse_txn_time(result.txn_date, now)
        tx.anomaly = order.anomaly = None
        order.status, order.next_status_check_at = "PAID", None
        if order.sales_order_id:
            from .all_channels import allocate_to_sales_order
            from ..models import SalesOrder
            sales_order = db.get(SalesOrder, order.sales_order_id)
            if sales_order is not None:
                allocate_to_sales_order(db, tx, sales_order, amount_paise=tx.net_paise)
                sales_order.status = "PAID"
        return finish("SUCCESS_APPLIED", changed=True)

    if tx.verified_status == "SUCCESS":                             # never downgrade a confirmed payment
        log.warning("SECURITY ignoring %s after SUCCESS order=%s", status, order.order_id)
        return finish("IGNORED_AFTER_SUCCESS")

    tx.provider_status = result.result_status
    tx.bank_txn_id = result.bank_txn_id or tx.bank_txn_id
    if result.txn_id:
        tx.provider_txn_id = result.txn_id
    if status == "FAILED":
        tx.verified_status, order.status, order.next_status_check_at = "FAILED", "FAILED", None
        return finish("FAILURE_RECORDED", changed=True)
    # PENDING / UNKNOWN(NO_RECORD_FOUND): stay unresolved and keep the bounded retry schedule.
    tx.verified_status = "PENDING" if status == "PENDING" else tx.verified_status
    order.status = "PENDING" if status == "PENDING" else ("UNKNOWN" if order.status != "INITIATED" else "INITIATED")
    nxt = next_check_time(order)
    order.next_status_check_at = nxt
    if nxt is None:   # schedule exhausted
        order.status = "ABANDONED" if status == "UNKNOWN" else "MANUAL_REVIEW"
        if order.status == "MANUAL_REVIEW":
            tx.anomaly = order.anomaly = "UNRESOLVED_AFTER_72H"
    return finish("STILL_UNRESOLVED:" + result.result_status)


def check_order_status(db: Session, settings: Settings, client_factory, order: PaymentOrder,
                       trigger: str) -> ApplyOutcome | None:
    """Call Paytm's Transaction Status API for one order and apply the verified outcome."""
    conn = db.scalar(select(MerchantPaytmConnection).where(MerchantPaytmConnection.mid == order.mid))
    if conn is None:
        return None
    try:
        result = client_factory(conn).transaction_status(order.order_id)
    except Exception as exc:       # transport / config problem: keep order unresolved, retry soon
        order.next_status_check_at = utcnow() + timedelta(minutes=2)   # transport error: retry, don't burn a schedule slot
        record_attempt(db, order, trigger, None, f"CHECK_ERROR:{type(exc).__name__}")
        db.flush()
        log.warning("status check failed order=%s err=%s", order.order_id, type(exc).__name__)
        return None
    return apply_status_result(db, settings, order, result, trigger)


def payload_for_stream(db: Session, outcome: ApplyOutcome) -> dict:
    tx = outcome.tx
    order = db.get(PaymentOrder, tx.order_id) if tx.order_id else None
    data = {"payment": payment_to_out(tx, campaign_id=order.campaign_id if order else None,
                                      assignment_arm=order.assignment_arm if order else None).model_dump(mode="json")}
    if outcome.summary is not None:
        data["customer"] = summary_to_out(outcome.summary).model_dump(mode="json")
    return data
