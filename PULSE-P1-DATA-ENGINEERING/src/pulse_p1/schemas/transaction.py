"""Transaction entity (raw payment records)."""
from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .base import BEHAVIOURAL, INTERNAL, PSEUDONYMOUS_ID, SYSTEM, EntitySpec, FieldSpec

TRANSACTION_ID_PATTERN = r"^TXN_\d{8}$"


class TransactionType(str, Enum):
    PURCHASE = "PURCHASE"
    REFUND = "REFUND"
    REVERSAL = "REVERSAL"


class TransactionStatus(str, Enum):
    """Masterplan 'status' field: SUCCESS / FAILED / REFUNDED / REVERSED."""
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    REFUNDED = "REFUNDED"
    REVERSED = "REVERSED"


class PaymentStatus(str, Enum):
    """Payment-rail outcome of this record's money movement."""
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"


# Allowed (transaction_type, transaction_status, payment_status) combinations.
VALID_STATUS_COMBINATIONS: set[tuple[str, str, str]] = {
    ("PURCHASE", "SUCCESS", "SUCCESS"),
    ("PURCHASE", "FAILED", "FAILED"),
    ("REFUND", "REFUNDED", "SUCCESS"),
    ("REVERSAL", "REVERSED", "SUCCESS"),
}

# Raw spellings accepted and normalised (rule TXN-ST-002).
STATUS_NORMALISATION: dict[str, str] = {
    "SUCCESS": "SUCCESS", "SUCCEEDED": "SUCCESS", "SUCCESSFUL": "SUCCESS", "CAPTURED": "SUCCESS",
    "FAILED": "FAILED", "FAILURE": "FAILED", "DECLINED": "FAILED",
    "REFUNDED": "REFUNDED", "REFUND": "REFUNDED",
    "REVERSED": "REVERSED", "REVERSAL": "REVERSED",
}

TRANSACTION_ENTITY = EntitySpec(
    name="transaction",
    description="One raw money-movement record: purchase attempt, refund or reversal.",
    storage="data/raw/transactions.csv",
    fields=[
        FieldSpec("transaction_id", "transaction", "string",
                  "Unique idempotent transaction reference. Duplicates are de-duplicated or quarantined.",
                  constraints=TRANSACTION_ID_PATTERN, key="PK (after de-duplication)", privacy=INTERNAL),
        FieldSpec("merchant_id", "transaction", "string", "Merchant tenant.", nullable=True,
                  key="FK -> merchant.merchant_id"),
        FieldSpec("customer_id", "transaction", "string", "Pseudonymous customer key.",
                  key="FK -> customer.customer_id (same merchant)", privacy=PSEUDONYMOUS_ID),
        FieldSpec("transaction_timestamp", "transaction", "timestamp_tz",
                  "When the money movement happened. Normalised to merchant-local timezone.",
                  nullable=True, constraints="ISO-8601; must not be after dataset as-of time"),
        FieldSpec("ingestion_timestamp", "transaction", "timestamp_tz",
                  "When PULSE received the record. Used for late-arrival and freshness checks.",
                  constraints="ISO-8601; expected >= transaction_timestamp", privacy=SYSTEM),
        FieldSpec("amount_paise", "transaction", "integer",
                  "Absolute amount of this record in paise. Refund/reversal rows carry a positive amount; "
                  "direction comes from transaction_type.",
                  units="paise (1 INR = 100 paise)", constraints="integer > 0", privacy=BEHAVIOURAL),
        FieldSpec("currency", "transaction", "string", "ISO currency code.", allowed_values=["INR"]),
        FieldSpec("transaction_status", "transaction", "string", "Masterplan status field.",
                  allowed_values=[e.value for e in TransactionStatus]),
        FieldSpec("payment_status", "transaction", "string", "Payment-rail outcome.",
                  allowed_values=[e.value for e in PaymentStatus]),
        FieldSpec("transaction_type", "transaction", "string", "Kind of money movement.",
                  allowed_values=[e.value for e in TransactionType]),
        FieldSpec("payment_method", "transaction", "string", "Payment instrument family (masterplan §17).",
                  allowed_values=["UPI", "CARD", "WALLET"]),
        FieldSpec("refund_reference", "transaction", "string",
                  "For REFUND rows: transaction_id of the original PURCHASE.", required=False, nullable=True,
                  key="FK -> transaction.transaction_id"),
        FieldSpec("reversal_reference", "transaction", "string",
                  "For REVERSAL rows: transaction_id of the original PURCHASE.", required=False, nullable=True,
                  key="FK -> transaction.transaction_id"),
        FieldSpec("source_event_id", "transaction", "string",
                  "Upstream source event identifier for traceability/idempotency.", key="UNIQUE", privacy=SYSTEM),
        FieldSpec("is_synthetic", "transaction", "boolean", "Always true.", allowed_values=["true"], privacy=SYSTEM),
    ],
)


class Transaction(BaseModel):
    """Validated (post-normalisation) transaction record."""
    model_config = ConfigDict(extra="ignore")

    transaction_id: str = Field(pattern=TRANSACTION_ID_PATTERN)
    merchant_id: str
    customer_id: str
    transaction_timestamp: datetime
    ingestion_timestamp: datetime | None = None
    amount_paise: int = Field(gt=0)
    currency: str = "INR"
    transaction_status: TransactionStatus
    payment_status: PaymentStatus
    transaction_type: TransactionType
    payment_method: str
    refund_reference: str | None = None
    reversal_reference: str | None = None
    source_event_id: str
    is_synthetic: bool = True

    @field_validator("transaction_timestamp")
    @classmethod
    def _tz(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            raise ValueError("transaction_timestamp must be timezone-aware")
        return v

    @model_validator(mode="after")
    def _combination(self) -> "Transaction":
        combo = (self.transaction_type.value, self.transaction_status.value, self.payment_status.value)
        if combo not in VALID_STATUS_COMBINATIONS:
            raise ValueError(f"invalid status combination {combo}")
        if self.transaction_type == TransactionType.REFUND and not self.refund_reference:
            raise ValueError("REFUND requires refund_reference")
        if self.transaction_type == TransactionType.REVERSAL and not self.reversal_reference:
            raise ValueError("REVERSAL requires reversal_reference")
        return self
