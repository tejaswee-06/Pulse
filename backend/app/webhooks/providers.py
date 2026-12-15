"""Reference signed-provider webhook bridge.

Real PSP/acquirer webhooks must be verified with that provider's own signature algorithm and field contract.
This route is a documented HMAC contract for merchant-authorised middleware bridges, not a universal bank webhook.
"""
from __future__ import annotations
import hashlib
import json
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from ..context import AppContext, SecretUnavailable, resolve_secret
from ..database import utcnow
from ..integrations.providers.hmac_partner import HmacPartnerAdapter
from ..models import ProviderConnection, ProviderEvent, ReconciliationIssue
from ..services.all_channels import ingest_payment, parse_provider_datetime
from ..api.deps import get_ctx, get_db

router = APIRouter(tags=["provider-webhooks"])
MAX_BODY_BYTES = 64 * 1024
adapter = HmacPartnerAdapter()


@router.post("/api/v1/webhooks/connections/{connection_id}")
async def ingest_partner_event(connection_id: int, request: Request,
                               ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db)):
    raw = await request.body()
    if len(raw) > MAX_BODY_BYTES:
        raise HTTPException(413, "Payload too large")
    conn = db.get(ProviderConnection, connection_id)
    if conn is None or conn.status != "ACTIVE" or conn.access_mode != "WEBHOOK":
        raise HTTPException(404, "Connection not found")
    if not conn.secret_reference:
        raise HTTPException(503, "Webhook secret is not configured")
    try:
        secret = resolve_secret(conn.secret_reference)
    except SecretUnavailable:
        raise HTTPException(503, "Webhook is temporarily unavailable") from None

    payload_hash = hashlib.sha256(raw).hexdigest()
    try:
        payload = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(400, "Expected a JSON event") from None
    if not isinstance(payload, dict):
        raise HTTPException(400, "Expected a JSON object")
    event_id = str(payload.get("event_id", ""))[:120]
    event_type = str(payload.get("event_type", "")).upper()
    if not event_id or event_type != "PAYMENT_STATUS":
        raise HTTPException(422, "event_id and event_type=PAYMENT_STATUS are required")

    signature_valid = adapter.verify_inbound_event(raw, dict(request.headers), secret)
    if not signature_valid:
        # Do NOT persist an untrusted external_event_id in the unique provider-event ledger: an
        # attacker could pre-play an ID and poison the later authentic delivery. Store a separate
        # reconciliation/security issue that has no provider event id or raw payload.
        db.add(ReconciliationIssue(merchant_id=conn.merchant_id, connection_id=conn.id,
                                   issue_type="INVALID_PROVIDER_SIGNATURE", severity="ERROR",
                                   detail="An inbound provider event failed HMAC validation"))
        db.commit()
        raise HTTPException(401, "Invalid provider signature")

    prior = db.scalar(select(ProviderEvent).where(ProviderEvent.connection_id == conn.id,
                                                   ProviderEvent.external_event_id == event_id))
    if prior:
        if prior.payload_hash != payload_hash:
            db.add(ReconciliationIssue(merchant_id=conn.merchant_id, connection_id=conn.id,
                                       issue_type="EVENT_ID_PAYLOAD_CONFLICT", severity="ERROR",
                                       detail=f"Provider event id {event_id} was replayed with different contents"))
            db.commit()
            raise HTTPException(409, "Event id was already used with different contents")
        return {"received": True, "duplicate": True, "processing_state": prior.processing_state}

    # Allowlist only canonical non-PII payment fields. Payer VPA/mobile/name are not persisted.
    safe = {k: payload.get(k) for k in ("provider_txn_id", "amount_paise", "currency", "status", "txn_at",
                                         "payment_mode", "bank_txn_id", "external_order_ref", "terminal_id", "outlet_id")
            if payload.get(k) is not None}
    ev = ProviderEvent(merchant_id=conn.merchant_id, connection_id=conn.id, provider=conn.provider,
                       external_event_id=event_id, event_type=event_type, payload_hash=payload_hash,
                       signature_valid=True, processing_state="RECEIVED", payload=safe, received_at=utcnow())
    db.add(ev)
    db.flush()
    try:
        canonical = adapter.normalise_payment(safe, conn)
        tx, created = ingest_payment(
            db, ctx.settings, conn, provider_txn_id=canonical.provider_txn_id,
            amount_paise=canonical.amount_paise, currency=canonical.currency, status=canonical.status,
            txn_at=canonical.txn_at, payment_mode=canonical.payment_mode, bank_txn_id=canonical.bank_txn_id,
            external_order_ref=canonical.external_order_ref, terminal_id=canonical.terminal_id,
            outlet_id=canonical.outlet_id, verification_level="PROVIDER_WEBHOOK",
            data_freshness="NEAR_REAL_TIME", source="PROVIDER_WEBHOOK")
        ev.processing_state = "PROCESSED" if created else "DUPLICATE_PAYMENT"
        db.commit()
        return {"received": True, "duplicate": not created, "provider_transaction_id": tx.provider_txn_id,
                "verified_status": tx.verified_status, "verification_level": tx.verification_level,
                "data_freshness": tx.data_freshness}
    except Exception as exc:
        db.rollback()
        raise HTTPException(422, f"Provider event could not be processed: {type(exc).__name__}") from None
