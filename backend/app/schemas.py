"""API request/response models (Pydantic v2). Nothing secret and no payer identifiers ever appear here."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .models import CustomerPaymentSummary, PaymentTransaction


class OrderItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sku: str = Field(min_length=1, max_length=80)
    name: str | None = Field(default=None, max_length=200)
    category: str | None = Field(default=None, max_length=100)
    unit: str = Field(default="unit", max_length=30)
    unit_price_paise: int = Field(gt=0)
    quantity: int = Field(gt=0, le=1000)
    discount_paise: int = Field(default=0, ge=0)
    tax_paise: int = Field(default=0, ge=0)
    unit_cogs_paise: int | None = Field(default=None, ge=0)


class CreateOrderRequest(BaseModel):
    """Either ``items`` (server computes the total) or ``amount_paise``. If both are sent they must agree."""
    model_config = ConfigDict(extra="forbid")
    amount_paise: int | None = Field(default=None, gt=0)
    items: list[OrderItem] | None = Field(default=None, min_length=1, max_length=100)
    customer_key: str | None = Field(default=None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_\-]+$")
    campaign_id: str | None = Field(default=None, max_length=64)
    experiment_id: str | None = Field(default=None, max_length=64)
    assignment_arm: Literal["TREATMENT", "HOLDOUT"] | None = None
    exposure_ref: str | None = Field(default=None, max_length=64)
    external_order_ref: str | None = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def _need_amount_or_items(self):
        if self.amount_paise is None and not self.items:
            raise ValueError("provide amount_paise or items")
        return self


class CreateOrderResponse(BaseModel):
    order_id: str
    amount_paise: int
    currency: str
    txn_token: str
    token_expires_at: datetime
    mid: str
    paytm_host: str
    checkout_script_url: str
    environment_label: Literal["TEST", "LIVE"]
    link_state: Literal["LINKED", "UNMATCHED"]


class PaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    order_id: str | None
    provider_txn_id: str
    source: str
    provider: str
    source_channel: str
    verification_level: str
    data_freshness: str
    environment_label: Literal["TEST", "LIVE", "SYNTHETIC"]
    amount_paise: int
    currency: str
    payment_mode: str | None
    verified_status: str
    display_status: Literal["PENDING", "SUCCESS", "FAILED", "REFUNDED", "PARTIALLY_REFUNDED", "REVERSED", "UNKNOWN"]
    refunded_paise: int
    net_paise: int
    txn_at: datetime | None
    customer_key: str | None
    link_state: Literal["LINKED", "UNMATCHED"]
    campaign_id: str | None = None
    assignment_arm: str | None = None
    anomaly: str | None = None
    external_order_ref: str | None = None


class PaymentList(BaseModel):
    items: list[PaymentOut]
    total: int
    limit: int
    offset: int


class CustomerSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    merchant_id: str
    customer_key: str
    successful_payment_count: int
    live_payment_count: int
    first_paid_at: datetime | None
    last_paid_at: datetime | None
    gross_paid_paise: int
    refunded_paise: int
    net_paid_paise: int
    frequency_90d: int
    recency_days: int | None
    segment_key: str
    segment_id: str | None
    lifecycle_label: str
    as_of_date: str | None
    eligibility_status: str | None = None
    eligibility_reason_codes: str | None = None


class CustomerPaymentsOut(BaseModel):
    summary: CustomerSummaryOut
    payments: list[PaymentOut]


class AssignmentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    customer_key: str = Field(min_length=1, max_length=64)
    arm: Literal["TREATMENT", "HOLDOUT"]


class AssignmentsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    assignments: list[AssignmentIn] = Field(min_length=1, max_length=50_000)
    assigned_at: datetime | None = None


def display_status(tx: PaymentTransaction) -> str:
    if tx.verified_status in ("PENDING", "FAILED", "UNKNOWN"):
        return tx.verified_status
    gross_removed = tx.refunded_paise + tx.reversed_paise
    if tx.reversed_paise and tx.reversed_paise >= tx.amount_paise:
        return "REVERSED"
    if gross_removed >= tx.amount_paise:
        return "REFUNDED"
    return "PARTIALLY_REFUNDED" if gross_removed > 0 else "SUCCESS"


def payment_to_out(tx: PaymentTransaction, *, campaign_id: str | None = None,
                   assignment_arm: str | None = None) -> PaymentOut:
    env = "SYNTHETIC" if tx.is_synthetic else ("TEST" if tx.is_test else "LIVE")
    return PaymentOut(
        id=tx.id, order_id=tx.order_id, provider_txn_id=tx.provider_txn_id, source=tx.source,
        provider=tx.provider, source_channel=tx.source_channel,
        verification_level=tx.verification_level, data_freshness=tx.data_freshness,
        environment_label=env, amount_paise=tx.amount_paise, currency=tx.currency, payment_mode=tx.payment_mode,
        verified_status=tx.verified_status, display_status=display_status(tx),  # type: ignore[arg-type]
        refunded_paise=tx.refunded_paise + tx.reversed_paise, net_paise=tx.net_paise, txn_at=tx.txn_at,
        customer_key=tx.customer_key, link_state="LINKED" if tx.customer_key else "UNMATCHED",
        campaign_id=campaign_id, assignment_arm=assignment_arm, anomaly=tx.anomaly,
        external_order_ref=tx.external_order_ref,
    )


def summary_to_out(s: CustomerPaymentSummary, eligibility: dict | None = None) -> CustomerSummaryOut:
    out = CustomerSummaryOut.model_validate(s)
    if eligibility:
        out.eligibility_status = eligibility["eligibility_status"]
        out.eligibility_reason_codes = eligibility["eligibility_reason_codes"]
    return out


class SalesLineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sku: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=200)
    category: str | None = Field(default=None, max_length=100)
    unit: str = Field(default="unit", max_length=30)
    quantity: int = Field(gt=0, le=100000)
    unit_price_paise: int = Field(ge=0)
    discount_paise: int = Field(default=0, ge=0)
    tax_paise: int = Field(default=0, ge=0)
    unit_cogs_paise: int | None = Field(default=None, ge=0)


class SalesOrderIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    external_order_ref: str = Field(min_length=1, max_length=100)
    customer_key: str | None = Field(default=None, max_length=64, pattern=r"^[A-Za-z0-9_\-]+$")
    order_at: datetime | None = None
    status: Literal["OPEN", "PARTIALLY_PAID", "PAID", "VOID", "REFUNDED"] = "PAID"
    items: list[SalesLineIn] = Field(min_length=1, max_length=200)
    total_paise: int | None = Field(default=None, ge=0)
    campaign_id: str | None = Field(default=None, max_length=64)
    experiment_id: str | None = Field(default=None, max_length=64)
    assignment_arm: Literal["TREATMENT", "HOLDOUT"] | None = None
    is_test: bool = False


class InventorySnapshotIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sku: str = Field(min_length=1, max_length=80)
    quantity_on_hand: int = Field(ge=0)
    captured_at: datetime | None = None


class ProviderConnectionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    merchant_id: str = Field(min_length=1, max_length=40)
    provider: str = Field(min_length=2, max_length=40, pattern=r"^[A-Z0-9_]+$")
    channel: Literal["STATIC_QR", "DYNAMIC_QR", "UPI_ACQUIRER", "POS_CARD", "SALES_POS", "STATEMENT"]
    connection_name: str = Field(min_length=1, max_length=100)
    external_account_id: str | None = Field(default=None, max_length=100)
    environment: Literal["staging", "production"] = "production"
    outlet_id: str | None = Field(default=None, max_length=64)
    terminal_id: str | None = Field(default=None, max_length=64)
    access_mode: Literal["WEBHOOK", "API", "SDK_BRIDGE", "REPORT_IMPORT"]
    secret_reference: str | None = Field(default=None, max_length=200)
    capabilities: dict | None = None
    authorisation_ref: str | None = Field(default=None, max_length=120)
    status: Literal["PENDING_APPROVAL", "ACTIVE", "DISABLED"] = "PENDING_APPROVAL"


class DynamicQRRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sales_order_id: str = Field(min_length=1, max_length=60)
    provider_connection_id: int | None = Field(default=None, gt=0)
    order_details: str | None = Field(default=None, max_length=200)
    invoice_details: str | None = Field(default=None, max_length=100)
    display_name: str | None = Field(default=None, max_length=50)


class POSPaymentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sales_order_id: str = Field(min_length=1, max_length=60)
    provider_connection_id: int | None = Field(default=None, gt=0)
    amount_paise: int | None = Field(default=None, gt=0)
    payment_mode: Literal["ALL", "CARD", "QR"] = "ALL"
