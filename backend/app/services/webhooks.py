"""Paytm webhook / callback ingestion: verify -> persist once -> acknowledge -> process asynchronously."""
from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..context import AppContext, SecretUnavailable, resolve_secret
from ..database import session_scope, utcnow
from ..integrations.paytm.checksum import verify_signature
from ..integrations.paytm.client import amount_to_paise
from ..models import MerchantPaytmConnection, PaymentEvent, PaymentOrder, PaymentTransaction, RefundEvent
from .customers import recompute_customer_summary, refresh_qualifying
from .payments import apply_status_result, check_order_status, payload_for_stream, record_attempt

log = logging.getLogger("pulse.webhooks")

# Only these provider fields are retained. Payer identifiers (email, mobile, VPA, card data) are dropped.
KEEP_FIELDS = {"MID", "ORDERID", "TXNID", "BANKTXNID", "TXNAMOUNT", "CURRENCY", "STATUS", "RESPCODE", "RESPMSG",
               "PAYMENTMODE", "GATEWAYNAME", "BANKNAME", "TXNDATE", "TXNDATETIME", "TXNTYPE", "REFUNDID", "REFID",
               "REFUNDAMOUNT", "REFUNDAMT", "TOTALREFUNDAMT", "REFUNDTYPE", "REFUNDDATE", "ARN"}
REFUND_ID_KEYS = ("REFUNDID", "REFID", "REFUND_ID")
REFUND_AMOUNT_KEYS = ("REFUNDAMOUNT", "REFUNDAMT")


@dataclass
class IngestResult:
    http_status: int
    body: dict
    event_id: int | None = None
    process: bool = False


def payload_hash(params: dict[str, str]) -> str:
    canonical = json.dumps({k: params[k] for k in sorted(params) if k != "CHECKSUMHASH"}, separators=(",", ":"),
                           sort_keys=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _minimise(params: dict[str, str]) -> dict[str, str]:
    return {k: v for k, v in params.items() if k in KEEP_FIELDS}


def _store(db: Session, event_type: str, params: dict[str, str], *, merchant_id: str | None, valid: bool,
           state: str, detail: str | None = None) -> tuple[PaymentEvent, bool]:
    """Insert the event once per (type, payload hash). Returns (event, is_new)."""
    h = payload_hash(params)
    existing = db.scalar(select(PaymentEvent).where(PaymentEvent.event_type == event_type,
                                                    PaymentEvent.payload_hash == h))
    if existing is not None:
        existing.delivery_count += 1
        db.commit()
        return existing, False
    ev = PaymentEvent(event_type=event_type, merchant_id=merchant_id, mid=params.get("MID"),
                      order_id=params.get("ORDERID"), txn_id=params.get("TXNID"), signature_valid=valid,
                      payload_hash=h, processing_state=state, detail=detail, payload=_minimise(params),
                      received_at=utcnow())
    db.add(ev)
    try:
        db.commit()
    except IntegrityError:        # concurrent identical delivery won the race
        db.rollback()
        existing = db.scalar(select(PaymentEvent).where(PaymentEvent.event_type == event_type,
                                                        PaymentEvent.payload_hash == h))
        if existing is None:
            raise
        existing.delivery_count += 1
        db.commit()
        return existing, False
    return ev, True


def ingest(db: Session, event_type: str, params: dict[str, str]) -> IngestResult:
    """Verify authenticity and persist. Never mutates payment/customer data (that happens in processing)."""
    params = dict(params)
    checksum = params.pop("CHECKSUMHASH", None)
    if not checksum:
        return IngestResult(400, {"detail": "Missing checksum"})
    mid = params.get("MID")
    conn = db.scalar(select(MerchantPaytmConnection).where(MerchantPaytmConnection.mid == mid,
                                                           MerchantPaytmConnection.status == "ACTIVE")) if mid else None
    if conn is None:
        _store(db, event_type, params, merchant_id=None, valid=False, state="REJECTED_UNKNOWN_MID")
        log.warning("SECURITY webhook for unknown MID")
        return IngestResult(404, {"detail": "Unknown merchant MID"})
    try:
        key = resolve_secret(conn.secret_reference)
    except SecretUnavailable:
        log.error("merchant key unavailable for connection %s", conn.id)
        return IngestResult(503, {"detail": "Temporarily unavailable"})   # Paytm will retry
    if not verify_signature(params, key, checksum):
        _store(db, event_type, params, merchant_id=conn.merchant_id, valid=False, state="REJECTED_BAD_SIGNATURE")
        log.warning("SECURITY invalid webhook signature merchant=%s order=%s", conn.merchant_id, params.get("ORDERID"))
        return IngestResult(401, {"detail": "Invalid Paytm signature"})
    ev, is_new = _store(db, event_type, params, merchant_id=conn.merchant_id, valid=True, state="RECEIVED")
    # A replay of an already-processed event is acknowledged and ignored; an unprocessed/failed one is retried.
    process = is_new or ev.processing_state in ("RECEIVED", "PROCESS_ERROR")
    return IngestResult(200, {"received": True, **({} if is_new else {"duplicate": True})}, ev.id, process)


# ---------------------------------------------------------------------------------------------------------
# Asynchronous processing
# ---------------------------------------------------------------------------------------------------------
def _finish(db: Session, ev: PaymentEvent, state: str, detail: str | None = None) -> None:
    ev.processing_state, ev.detail = state, (detail or None)
    db.commit()


def process_event(ctx: AppContext, event_id: int) -> None:
    """Entry point for BackgroundTasks / workers. Own session; never raises into the web layer."""
    try:
        with session_scope(ctx.session_factory) as db:
            ev = db.get(PaymentEvent, event_id)
            if ev is None or not ev.signature_valid:
                return
            if ev.event_type == "REFUND_STATUS":
                _process_refund(ctx, db, ev)
            else:
                _process_payment(ctx, db, ev)
    except Exception:
        log.exception("event processing crashed event=%s", event_id)
        with session_scope(ctx.session_factory) as db:
            ev = db.get(PaymentEvent, event_id)
            if ev is not None and ev.processing_state == "RECEIVED":
                ev.processing_state, ev.detail = "PROCESS_ERROR", "unexpected error"


def _load_order(db: Session, ev: PaymentEvent) -> PaymentOrder | None:
    order = db.get(PaymentOrder, ev.order_id) if ev.order_id else None
    if order is None or order.merchant_id != ev.merchant_id or order.mid != ev.mid:
        return None        # unknown order, or an order belonging to another merchant/MID: never attach
    return order


def _process_payment(ctx: AppContext, db: Session, ev: PaymentEvent) -> None:
    order = _load_order(db, ev)
    if order is None:
        return _finish(db, ev, "QUARANTINED", "unknown ORDERID for this merchant")
    p = ev.payload or {}
    webhook_amount = amount_to_paise(p.get("TXNAMOUNT")) if p.get("TXNAMOUNT") is not None else None
    if ev.event_type == "PAYMENT_STATUS" and webhook_amount is not None and (
            webhook_amount != order.amount_paise or (p.get("CURRENCY") or "INR") != order.currency):
        order.anomaly = "AMOUNT_MISMATCH"
        tx = db.scalar(select(PaymentTransaction).where(PaymentTransaction.order_id == order.order_id))
        if tx is not None and tx.verified_status != "SUCCESS":
            tx.anomaly = "AMOUNT_MISMATCH"
        log.warning("SECURITY webhook amount mismatch order=%s", order.order_id)
        return _finish(db, ev, "QUARANTINED", "webhook amount differs from the order amount")
    trigger = "CALLBACK" if ev.event_type == "CALLBACK" else "WEBHOOK"
    outcome = check_order_status(db, ctx.settings, ctx.client_factory, order, trigger)
    if outcome is None:
        db.commit()
        return _finish(db, ev, "PROCESS_ERROR", "status verification unavailable; will be reconciled")
    db.commit()
    _finish(db, ev, "PROCESSED", outcome.note)
    if outcome.changed or outcome.note.startswith("STILL_UNRESOLVED"):
        ctx.broker.publish(order.merchant_id, "payment.updated", payload_for_stream(db, outcome))


def _first(params: dict[str, str], keys: tuple[str, ...]) -> str | None:
    return next((params[k] for k in keys if params.get(k)), None)


def _process_refund(ctx: AppContext, db: Session, ev: PaymentEvent) -> None:
    """Refund notification: confirm with Paytm's signed Refund Status API, add a refund event once,
    reduce net paid. The original payment row and event history are never erased."""
    order = _load_order(db, ev)
    p = ev.payload or {}
    refund_id = _first(p, REFUND_ID_KEYS)
    if order is None or not refund_id:
        return _finish(db, ev, "QUARANTINED", "unknown ORDERID or missing refund id")
    tx = db.scalar(select(PaymentTransaction).where(PaymentTransaction.order_id == order.order_id))
    if tx is None or tx.verified_status != "SUCCESS":
        return _finish(db, ev, "QUARANTINED", "refund for a payment that is not a confirmed success")
    conn = db.scalar(select(MerchantPaytmConnection).where(MerchantPaytmConnection.mid == order.mid))
    try:
        confirmed = ctx.client_factory(conn).refund_status(order.order_id, refund_id)
    except Exception as exc:
        log.warning("refund status check failed order=%s err=%s", order.order_id, type(exc).__name__)
        return _finish(db, ev, "PROCESS_ERROR", "refund verification unavailable")
    if not confirmed["signature_valid"]:
        log.warning("SECURITY refund status response with invalid signature order=%s", order.order_id)
        return _finish(db, ev, "PROCESS_ERROR", "invalid refund status response signature")
    body = confirmed["body"]
    raw_status = str((body.get("resultInfo") or {}).get("resultStatus", ""))
    status = {"TXN_SUCCESS": "SUCCESS", "TXN_FAILURE": "FAILED", "PENDING": "PENDING"}.get(raw_status, "PENDING")
    amount = amount_to_paise(body.get("refundAmount") if body.get("refundAmount") is not None
                             else _first(p, REFUND_AMOUNT_KEYS))
    if amount is None or amount <= 0:
        return _finish(db, ev, "QUARANTINED", "refund amount missing or invalid")

    rf = db.scalar(select(RefundEvent).where(RefundEvent.merchant_id == order.merchant_id,
                                             RefundEvent.refund_id == refund_id))
    if rf is None:
        rf = RefundEvent(merchant_id=order.merchant_id, refund_id=refund_id, txn_id=tx.provider_txn_id,
                         order_id=order.order_id, refund_amount_paise=amount, refund_status=status,
                         refund_at=utcnow())
        db.add(rf)
    else:
        rf.refund_status = status
    changed = False
    if status == "SUCCESS" and not rf.applied:
        if tx.refunded_paise + tx.reversed_paise + amount > tx.amount_paise:
            rf.anomaly = "REFUND_EXCEEDS_PAYMENT"          # recorded, but never applied
        else:
            tx.refunded_paise += amount
            rf.applied, changed = True, True
            refresh_qualifying(tx)
    db.flush()
    summary = recompute_customer_summary(db, ctx.settings, tx.merchant_id, tx.customer_key) \
        if changed and tx.customer_key else None
    db.commit()
    _finish(db, ev, "PROCESSED", f"refund {status}" + (" applied" if changed else ""))
    if changed:
        from .payments import ApplyOutcome
        ctx.broker.publish(order.merchant_id, "payment.updated",
                           payload_for_stream(db, ApplyOutcome(True, tx, summary, "REFUND_APPLIED")))
