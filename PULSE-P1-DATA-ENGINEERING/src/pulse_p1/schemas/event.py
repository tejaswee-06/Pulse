"""Consent / opt-out change events.

Purchase, payment-failure, refund and reversal events are represented directly
as transaction rows (``transaction_type`` + statuses) and carry a
``source_event_id``; they are not duplicated here. Campaign-exposure events are
owned by P3 and are not part of the P1 contract.
"""
from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field

from .base import CONSENT, PSEUDONYMOUS_ID, SYSTEM, EntitySpec, FieldSpec


class ConsentEventType(str, Enum):
    CONSENT_GRANTED = "CONSENT_GRANTED"
    CONSENT_DENIED = "CONSENT_DENIED"
    OPT_OUT = "OPT_OUT"


# Logical event families covered by the P1 data model (for documentation).
EVENT_FAMILIES = {
    "PURCHASE": "transaction row: transaction_type=PURCHASE, status SUCCESS",
    "PAYMENT_FAILURE": "transaction row: transaction_type=PURCHASE, status FAILED",
    "REFUND": "transaction row: transaction_type=REFUND",
    "REVERSAL": "transaction row: transaction_type=REVERSAL",
    "CONSENT_CHANGE": "consent_events row (this entity)",
    "CAMPAIGN_EXPOSURE": "NOT in P1 contract — owned by P3 (assignment/exposure ledger)",
}

EVENT_ENTITY = EntitySpec(
    name="consent_event",
    description="Append-only history of consent capture and opt-out changes for a customer key.",
    storage="data/raw/consent_events.csv",
    fields=[
        FieldSpec("event_id", "consent_event", "string", "Unique event id.", constraints=r"^EVT_\d{8}$",
                  key="PK", privacy=SYSTEM),
        FieldSpec("merchant_id", "consent_event", "string", "Merchant tenant.", key="FK -> merchant.merchant_id"),
        FieldSpec("customer_id", "consent_event", "string", "Customer key.", key="FK -> customer.customer_id",
                  privacy=PSEUDONYMOUS_ID),
        FieldSpec("event_type", "consent_event", "string", "Consent change type.",
                  allowed_values=[e.value for e in ConsentEventType], privacy=CONSENT),
        FieldSpec("event_timestamp", "consent_event", "timestamp_tz", "When the change took effect."),
        FieldSpec("ingestion_timestamp", "consent_event", "timestamp_tz", "When PULSE received it.", privacy=SYSTEM),
        FieldSpec("source", "consent_event", "string", "Synthetic capture surface.",
                  allowed_values=["QR_FLOW", "MERCHANT_APP", "IMPORT"], privacy=SYSTEM),
        FieldSpec("is_synthetic", "consent_event", "boolean", "Always true.", allowed_values=["true"], privacy=SYSTEM),
    ],
)


class ConsentEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(pattern=r"^EVT_\d{8}$")
    merchant_id: str
    customer_id: str
    event_type: ConsentEventType
    event_timestamp: datetime
    ingestion_timestamp: datetime
    source: str
    is_synthetic: bool = True
