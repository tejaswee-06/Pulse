"""Customer entity (pseudonymous, merchant-scoped)."""
from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field

from .base import CONSENT, INTERNAL, PSEUDONYMOUS_ID, SYSTEM, EntitySpec, FieldSpec

CUSTOMER_ID_PATTERN = r"^CUSTOMER_\d{6}$"


class ConsentStatus(str, Enum):
    GRANTED = "GRANTED"
    DENIED = "DENIED"
    UNKNOWN = "UNKNOWN"   # raw NULL / missing is normalised to UNKNOWN


class OptOutStatus(str, Enum):
    NOT_OPTED_OUT = "NOT_OPTED_OUT"
    OPTED_OUT = "OPTED_OUT"


class CustomerStatus(str, Enum):
    ACTIVE = "ACTIVE"
    DEACTIVATED = "DEACTIVATED"


CUSTOMER_ENTITY = EntitySpec(
    name="customer",
    description="Pseudonymous customer key registered with exactly one merchant. No names, phones or emails.",
    storage="data/raw/customers.csv",
    fields=[
        FieldSpec("customer_id", "customer", "string", "Pseudonymous synthetic customer key.",
                  constraints=CUSTOMER_ID_PATTERN, key="PK", privacy=PSEUDONYMOUS_ID),
        FieldSpec("merchant_id", "customer", "string", "Owning merchant tenant.",
                  key="FK -> merchant.merchant_id"),
        FieldSpec("customer_created_at", "customer", "timestamp_tz",
                  "When the key was first registered with the merchant (may predate history)."),
        FieldSpec("first_purchase_at", "customer", "timestamp_tz",
                  "Source-reported first purchase time. May predate the history window. "
                  "Analytics use transaction-derived dates, not this field.",
                  required=False, nullable=True, privacy=SYSTEM),
        FieldSpec("consent_status", "customer", "string",
                  "Marketing-contact consent as of snapshot. Raw NULL => UNKNOWN (not eligible).",
                  nullable=True, allowed_values=[e.value for e in ConsentStatus], privacy=CONSENT),
        FieldSpec("opt_out_status", "customer", "string", "Whether the customer has opted out.",
                  allowed_values=[e.value for e in OptOutStatus], privacy=CONSENT),
        FieldSpec("customer_status", "customer", "string", "Account state with the merchant.",
                  allowed_values=[e.value for e in CustomerStatus]),
        FieldSpec("acquisition_channel", "customer", "string", "Synthetic metadata: how the key was registered.",
                  allowed_values=["QR_PAYMENT", "QR_OPT_IN", "IMPORTED_HISTORY"], privacy=INTERNAL),
        FieldSpec("is_synthetic", "customer", "boolean", "Always true.", allowed_values=["true"], privacy=SYSTEM),
    ],
)


class Customer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_id: str = Field(pattern=CUSTOMER_ID_PATTERN)
    merchant_id: str
    customer_created_at: datetime
    first_purchase_at: datetime | None = None
    consent_status: ConsentStatus
    opt_out_status: OptOutStatus
    customer_status: CustomerStatus
    acquisition_channel: str
    is_synthetic: bool = True
