"""Reference HMAC adapter for a merchant's authorised middleware/POS bridge.

This is not a claim that Paytm, a bank, NPCI, PhonePe or Google Pay signs with this format. A real provider
adapter must follow that provider's published signature rules and map its verified event into this contract.
"""
from __future__ import annotations
import hashlib
import hmac
import json
from datetime import datetime, timezone
from .contracts import CanonicalPayment, ProviderCapabilities


class HmacPartnerAdapter:
    provider = "PARTNER_HMAC"

    @property
    def capabilities(self):
        return ProviderCapabilities(inbound_webhook=True, sales_orders=True)

    def verify_inbound_event(self, raw_body: bytes, headers: dict[str, str], secret: str) -> bool:
        supplied = headers.get("x-pulse-signature", "")
        if supplied.startswith("sha256="):
            supplied = supplied[7:]
        expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
        return bool(supplied) and hmac.compare_digest(supplied, expected)

    def normalise_payment(self, payload: dict, connection: object) -> CanonicalPayment:
        status = str(payload.get("status", "")).upper()
        if status not in {"SUCCESS", "FAILED", "PENDING", "UNKNOWN"}:
            raise ValueError("unsupported payment status")
        txn_at = datetime.fromisoformat(str(payload["txn_at"]).replace("Z", "+00:00"))
        if txn_at.tzinfo is None:
            txn_at = txn_at.replace(tzinfo=timezone.utc)
        return CanonicalPayment(
            provider=str(getattr(connection, "provider")),
            provider_txn_id=str(payload["provider_txn_id"]), amount_paise=int(payload["amount_paise"]),
            currency=str(payload.get("currency", "INR")).upper(), status=status,
            txn_at=txn_at.astimezone(timezone.utc), payment_mode=payload.get("payment_mode"),
            bank_txn_id=payload.get("bank_txn_id"), external_order_ref=payload.get("external_order_ref"),
            terminal_id=payload.get("terminal_id"), outlet_id=payload.get("outlet_id"))
