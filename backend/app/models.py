"""Persistence model for the live payment feed (guide §11 + the P1 customer/ledger contract).

Money is integer paise. Timestamps are UTC. Raw provider events are kept separate from the normalised
payment record. Uniqueness constraints make double counting structurally impossible.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (JSON, Boolean, ForeignKey, ForeignKeyConstraint, Index, Integer, String,
                        UniqueConstraint, CheckConstraint)
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base, UTCDateTime, utcnow


class Merchant(Base):
    __tablename__ = "merchant"
    merchant_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    category: Mapped[str | None] = mapped_column(String(80))
    timezone: Mapped[str] = mapped_column(String(60), default="Asia/Kolkata")
    scenario_id: Mapped[str | None] = mapped_column(String(10))
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class MerchantApiKey(Base):
    """Server-side merchant authentication. Only a SHA-256 hash of the key is stored."""
    __tablename__ = "merchant_api_key"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchant.merchant_id"), index=True)
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    label: Mapped[str] = mapped_column(String(100), default="default")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Customer(Base):
    """Pseudonymous, merchant-scoped customer key (same identifiers as P1: CUSTOMER_######)."""
    __tablename__ = "customer"
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchant.merchant_id"), primary_key=True)
    customer_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    customer_created_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    consent_status: Mapped[str] = mapped_column(String(20), default="UNKNOWN")
    opt_out_status: Mapped[str] = mapped_column(String(20), default="NOT_OPTED_OUT")
    customer_status: Mapped[str] = mapped_column(String(20), default="ACTIVE")
    customer_dq_flag: Mapped[str | None] = mapped_column(String(20))
    acquisition_channel: Mapped[str | None] = mapped_column(String(40))
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)


class MerchantPaytmConnection(Base):
    __tablename__ = "merchant_paytm_connection"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchant.merchant_id"), index=True)
    provider: Mapped[str] = mapped_column(String(20), default="PAYTM")
    mid: Mapped[str] = mapped_column(String(64), unique=True)
    environment: Mapped[str] = mapped_column(String(12), default="staging")
    # Reference to where the key lives (e.g. "env:PAYTM_MERCHANT_KEY"); never the key itself.
    secret_reference: Mapped[str] = mapped_column(String(200))
    website_name: Mapped[str] = mapped_column(String(40), default="WEBSTAGING")
    webhook_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(20), default="ACTIVE")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class PaymentOrder(Base):
    """Internal order saved BEFORE Paytm is called; the webhook joins to this by ORDERID."""
    __tablename__ = "payment_order"
    order_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchant.merchant_id"), index=True)
    customer_key: Mapped[str | None] = mapped_column(String(64))
    campaign_id: Mapped[str | None] = mapped_column(String(64), index=True)
    experiment_id: Mapped[str | None] = mapped_column(String(64))
    assignment_arm: Mapped[str | None] = mapped_column(String(20))
    exposure_ref: Mapped[str | None] = mapped_column(String(64))
    amount_paise: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    channel: Mapped[str] = mapped_column(String(30), default="PAYTM_PG_CHECKOUT")
    mid: Mapped[str] = mapped_column(String(64))
    environment: Mapped[str] = mapped_column(String(12), default="staging")
    is_test: Mapped[bool] = mapped_column(Boolean, default=True)
    # Optional link to the merchant's invoice/sales order (separate from this payment intent).
    sales_order_id: Mapped[str | None] = mapped_column(ForeignKey("sales_order.sales_order_id"), index=True)
    qr_code_id: Mapped[str | None] = mapped_column(String(80))
    qr_data: Mapped[str | None] = mapped_column(String(3000))
    # CREATED -> INITIATED -> PAID | FAILED | PENDING | UNKNOWN | AMOUNT_MISMATCH | MANUAL_REVIEW | ABANDONED
    status: Mapped[str] = mapped_column(String(20), default="CREATED", index=True)
    token_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    status_check_count: Mapped[int] = mapped_column(Integer, default=0)
    next_status_check_at: Mapped[datetime | None] = mapped_column(UTCDateTime, index=True)
    anomaly: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    __table_args__ = (
        CheckConstraint("amount_paise > 0", name="ck_order_amount_positive"),
        ForeignKeyConstraint(["merchant_id", "customer_key"], ["customer.merchant_id", "customer.customer_key"],
                             name="fk_order_customer"),
    )


class PaymentTransaction(Base):
    """Normalised payment record: one row per order (live) or per P1 ledger purchase (history)."""
    __tablename__ = "payment_transaction"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchant.merchant_id"), index=True)
    order_id: Mapped[str | None] = mapped_column(ForeignKey("payment_order.order_id"), unique=True)
    customer_key: Mapped[str | None] = mapped_column(String(64), index=True)
    source: Mapped[str] = mapped_column(String(20), default="PAYTM_LIVE")        # PAYTM_LIVE | P1_HISTORY
    provider: Mapped[str] = mapped_column(String(20), default="PAYTM")
    provider_txn_id: Mapped[str] = mapped_column(String(80))
    bank_txn_id: Mapped[str | None] = mapped_column(String(80))
    mid: Mapped[str | None] = mapped_column(String(64))
    connection_id: Mapped[int | None] = mapped_column(ForeignKey("provider_connection.id"), index=True)
    source_channel: Mapped[str] = mapped_column(String(32), default="PAYTM_PG_CHECKOUT")
    verification_level: Mapped[str] = mapped_column(String(24), default="PROVIDER_VERIFIED")
    data_freshness: Mapped[str] = mapped_column(String(20), default="REAL_TIME")
    external_order_ref: Mapped[str | None] = mapped_column(String(100), index=True)
    terminal_id: Mapped[str | None] = mapped_column(String(64))
    outlet_id: Mapped[str | None] = mapped_column(String(64))
    amount_paise: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    payment_mode: Mapped[str | None] = mapped_column(String(20))
    provider_status: Mapped[str | None] = mapped_column(String(30))
    verified_status: Mapped[str] = mapped_column(String(12), default="PENDING")   # PENDING|SUCCESS|FAILED|UNKNOWN
    txn_at: Mapped[datetime | None] = mapped_column(UTCDateTime, index=True)
    refunded_paise: Mapped[int] = mapped_column(Integer, default=0)
    reversed_paise: Mapped[int] = mapped_column(Integer, default=0)
    is_qualifying: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    is_test: Mapped[bool] = mapped_column(Boolean, default=False)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    anomaly: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    __table_args__ = (
        UniqueConstraint("merchant_id", "provider", "provider_txn_id", name="uq_payment_merchant_provider_txn"),
        Index("ix_payment_merchant_customer_time", "merchant_id", "customer_key", "txn_at"),
        CheckConstraint("amount_paise > 0", name="ck_txn_amount_positive"),
    )

    @property
    def net_paise(self) -> int:
        return self.amount_paise - self.refunded_paise - self.reversed_paise if self.verified_status == "SUCCESS" else 0


class PaymentEvent(Base):
    """Immutable-ish log of every provider notification (webhook / callback), deduplicated by payload hash."""
    __tablename__ = "payment_event"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    provider: Mapped[str] = mapped_column(String(20), default="PAYTM")
    event_type: Mapped[str] = mapped_column(String(20))        # PAYMENT_STATUS | REFUND_STATUS | CALLBACK
    merchant_id: Mapped[str | None] = mapped_column(String(40), index=True)
    mid: Mapped[str | None] = mapped_column(String(64))
    order_id: Mapped[str | None] = mapped_column(String(50), index=True)
    txn_id: Mapped[str | None] = mapped_column(String(80))
    received_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    signature_valid: Mapped[bool] = mapped_column(Boolean)
    payload_hash: Mapped[str] = mapped_column(String(64))
    # RECEIVED | PROCESSED | QUARANTINED | REJECTED_BAD_SIGNATURE | REJECTED_UNKNOWN_MID | PROCESS_ERROR
    processing_state: Mapped[str] = mapped_column(String(30), default="RECEIVED")
    delivery_count: Mapped[int] = mapped_column(Integer, default=1)
    detail: Mapped[str | None] = mapped_column(String(300))
    # Minimised payload: payer identifiers (email / mobile / VPA / card) are never kept.
    payload: Mapped[dict | None] = mapped_column(JSON)

    __table_args__ = (UniqueConstraint("event_type", "payload_hash", name="uq_event_payload"),)


class RefundEvent(Base):
    __tablename__ = "refund_event"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchant.merchant_id"), index=True)
    refund_id: Mapped[str] = mapped_column(String(80))
    txn_id: Mapped[str | None] = mapped_column(String(80))
    order_id: Mapped[str] = mapped_column(ForeignKey("payment_order.order_id"), index=True)
    refund_amount_paise: Mapped[int] = mapped_column(Integer)
    refund_status: Mapped[str] = mapped_column(String(12))     # SUCCESS | PENDING | FAILED
    refund_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    applied: Mapped[bool] = mapped_column(Boolean, default=False)
    anomaly: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    __table_args__ = (UniqueConstraint("merchant_id", "refund_id", name="uq_refund_merchant_refid"),)


class StatusCheckAttempt(Base):
    """Every Transaction Status API call, kept for audit / reconciliation."""
    __tablename__ = "status_check_attempt"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[str] = mapped_column(String(50), index=True)
    merchant_id: Mapped[str] = mapped_column(String(40))
    attempted_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    trigger: Mapped[str] = mapped_column(String(20))           # WEBHOOK | CALLBACK | RECONCILE
    result_status: Mapped[str | None] = mapped_column(String(30))
    signature_valid: Mapped[bool | None] = mapped_column(Boolean)
    outcome: Mapped[str | None] = mapped_column(String(200))


class CustomerPaymentSummary(Base):
    """Derived, always recomputed from qualifying payment_transaction rows (so it can never double count)."""
    __tablename__ = "customer_payment_summary"
    merchant_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    customer_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    successful_payment_count: Mapped[int] = mapped_column(Integer, default=0)
    live_payment_count: Mapped[int] = mapped_column(Integer, default=0)
    first_paid_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    last_paid_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    gross_paid_paise: Mapped[int] = mapped_column(Integer, default=0)
    refunded_paise: Mapped[int] = mapped_column(Integer, default=0)
    net_paid_paise: Mapped[int] = mapped_column(Integer, default=0)
    frequency_90d: Mapped[int] = mapped_column(Integer, default=0)
    recency_days: Mapped[int | None] = mapped_column(Integer)
    segment_key: Mapped[str] = mapped_column(String(30), default="NO_PURCHASE_HISTORY")
    segment_id: Mapped[str | None] = mapped_column(String(80))
    lifecycle_label: Mapped[str] = mapped_column(String(20), default="NONE")   # see services/customers.py
    as_of_date: Mapped[str | None] = mapped_column(String(10))
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    __table_args__ = (
        ForeignKeyConstraint(["merchant_id", "customer_key"], ["customer.merchant_id", "customer.customer_key"],
                             name="fk_summary_customer"),
    )


class CampaignAssignment(Base):
    """Experiment assignment (treatment / holdout) supplied by the campaign engine (P2/P3)."""
    __tablename__ = "campaign_assignment"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchant.merchant_id"), index=True)
    campaign_id: Mapped[str] = mapped_column(String(64), index=True)
    customer_key: Mapped[str] = mapped_column(String(64))
    arm: Mapped[str] = mapped_column(String(20))               # TREATMENT | HOLDOUT
    assigned_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    __table_args__ = (
        UniqueConstraint("merchant_id", "campaign_id", "customer_key", name="uq_assignment_once"),
        ForeignKeyConstraint(["merchant_id", "customer_key"], ["customer.merchant_id", "customer.customer_key"],
                             name="fk_assignment_customer"),
        CheckConstraint("arm IN ('TREATMENT','HOLDOUT')", name="ck_assignment_arm"),
    )


# -------------------------------------------------------------------------------------------------
# All-channel merchant transaction and product intelligence extension.
# -------------------------------------------------------------------------------------------------

class ProviderConnection(Base):
    """Merchant-authorised connection to one payment, acquiring, POS, or sales provider.

    A connection is only operational after the merchant has authorised the provider and supplied
    provider-issued credentials/entitlements. Secret values are never stored here; only references.
    """
    __tablename__ = "provider_connection"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchant.merchant_id"), index=True)
    provider: Mapped[str] = mapped_column(String(40))       # PAYTM, HDFC, ICICI, PHONEPE, PINE_LABS, ...
    channel: Mapped[str] = mapped_column(String(32))        # STATIC_QR, DYNAMIC_QR, UPI_ACQUIRER, POS_CARD, SALES_POS
    connection_name: Mapped[str] = mapped_column(String(100))
    external_account_id: Mapped[str | None] = mapped_column(String(100))
    environment: Mapped[str] = mapped_column(String(12), default="production")
    outlet_id: Mapped[str | None] = mapped_column(String(64))
    terminal_id: Mapped[str | None] = mapped_column(String(64))
    access_mode: Mapped[str] = mapped_column(String(24), default="REPORT_IMPORT")  # WEBHOOK, API, SDK_BRIDGE, REPORT_IMPORT
    secret_reference: Mapped[str | None] = mapped_column(String(200))
    capabilities: Mapped[dict | None] = mapped_column(JSON)
    authorisation_ref: Mapped[str | None] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(20), default="PENDING_APPROVAL")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    __table_args__ = (
        UniqueConstraint("merchant_id", "provider", "channel", "external_account_id", name="uq_provider_connection_account"),
    )


class Product(Base):
    """Merchant-scoped product catalogue. SKU is never assumed globally unique."""
    __tablename__ = "product"
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchant.merchant_id"), primary_key=True)
    sku: Mapped[str] = mapped_column(String(80), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    category: Mapped[str | None] = mapped_column(String(100))
    unit: Mapped[str] = mapped_column(String(30), default="unit")
    base_cogs_paise: Mapped[int | None] = mapped_column(Integer)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class StatementImportBatch(Base):
    """Immutable provenance for merchant-authorised transaction report imports."""
    __tablename__ = "statement_import_batch"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchant.merchant_id"), index=True)
    connection_id: Mapped[int] = mapped_column(ForeignKey("provider_connection.id"), index=True)
    provider: Mapped[str] = mapped_column(String(40))
    file_sha256: Mapped[str] = mapped_column(String(64))
    safe_filename: Mapped[str] = mapped_column(String(160))
    period_start: Mapped[datetime | None] = mapped_column(UTCDateTime)
    period_end: Mapped[datetime | None] = mapped_column(UTCDateTime)
    row_count: Mapped[int] = mapped_column(Integer, default=0)
    accepted_count: Mapped[int] = mapped_column(Integer, default=0)
    duplicate_count: Mapped[int] = mapped_column(Integer, default=0)
    rejected_count: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="PROCESSING")
    imported_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    __table_args__ = (UniqueConstraint("connection_id", "file_sha256", name="uq_statement_connection_hash"),)


class SalesOrder(Base):
    """Merchant invoice/order; deliberately separate from one payment attempt/order."""
    __tablename__ = "sales_order"
    sales_order_id: Mapped[str] = mapped_column(String(60), primary_key=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchant.merchant_id"), index=True)
    external_order_ref: Mapped[str | None] = mapped_column(String(100))
    customer_key: Mapped[str | None] = mapped_column(String(64), index=True)
    source: Mapped[str] = mapped_column(String(32), default="MERCHANT_POS")
    connection_id: Mapped[int | None] = mapped_column(ForeignKey("provider_connection.id"), index=True)
    import_batch_id: Mapped[int | None] = mapped_column(ForeignKey("statement_import_batch.id"))
    campaign_id: Mapped[str | None] = mapped_column(String(64), index=True)
    experiment_id: Mapped[str | None] = mapped_column(String(64))
    assignment_arm: Mapped[str | None] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="PAID")
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    subtotal_paise: Mapped[int] = mapped_column(Integer, default=0)
    discount_paise: Mapped[int] = mapped_column(Integer, default=0)
    tax_paise: Mapped[int] = mapped_column(Integer, default=0)
    total_paise: Mapped[int] = mapped_column(Integer)
    refunded_paise: Mapped[int] = mapped_column(Integer, default=0)
    reversed_paise: Mapped[int] = mapped_column(Integer, default=0)
    order_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    is_test: Mapped[bool] = mapped_column(Boolean, default=False)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    __table_args__ = (
        ForeignKeyConstraint(["merchant_id", "customer_key"], ["customer.merchant_id", "customer.customer_key"],
                             name="fk_sales_order_customer"),
        UniqueConstraint("merchant_id", "source", "external_order_ref", name="uq_sales_order_external_ref"),
        CheckConstraint("total_paise >= 0", name="ck_sales_order_total_nonnegative"),
    )


class SalesOrderItem(Base):
    __tablename__ = "sales_order_item"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sales_order_id: Mapped[str] = mapped_column(ForeignKey("sales_order.sales_order_id", ondelete="CASCADE"), index=True)
    merchant_id: Mapped[str] = mapped_column(String(40))
    sku: Mapped[str] = mapped_column(String(80))
    product_name_snapshot: Mapped[str] = mapped_column(String(200))
    quantity: Mapped[int] = mapped_column(Integer)
    returned_quantity: Mapped[int] = mapped_column(Integer, default=0)
    unit_price_paise: Mapped[int] = mapped_column(Integer)
    discount_paise: Mapped[int] = mapped_column(Integer, default=0)
    tax_paise: Mapped[int] = mapped_column(Integer, default=0)
    unit_cogs_paise: Mapped[int | None] = mapped_column(Integer)

    __table_args__ = (
        ForeignKeyConstraint(["merchant_id", "sku"], ["product.merchant_id", "product.sku"], name="fk_sales_item_product"),
        CheckConstraint("quantity > 0", name="ck_sales_item_quantity_positive"),
        CheckConstraint("returned_quantity >= 0 AND returned_quantity <= quantity", name="ck_sales_item_return_quantity"),
    )


class OrderPaymentAllocation(Base):
    """Allocation of multiple tender transactions (UPI + card + cash etc.) to one sales invoice."""
    __tablename__ = "order_payment_allocation"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sales_order_id: Mapped[str] = mapped_column(ForeignKey("sales_order.sales_order_id"), index=True)
    payment_transaction_id: Mapped[int] = mapped_column(ForeignKey("payment_transaction.id"), index=True)
    allocated_paise: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    __table_args__ = (
        UniqueConstraint("sales_order_id", "payment_transaction_id", name="uq_order_payment_allocation"),
        CheckConstraint("allocated_paise > 0", name="ck_allocation_positive"),
    )


class ProviderEvent(Base):
    """Deduplicated, minimised inbound event from a merchant-authorised provider adapter."""
    __tablename__ = "provider_event"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchant.merchant_id"), index=True)
    connection_id: Mapped[int] = mapped_column(ForeignKey("provider_connection.id"), index=True)
    provider: Mapped[str] = mapped_column(String(40))
    external_event_id: Mapped[str] = mapped_column(String(120))
    event_type: Mapped[str] = mapped_column(String(40))
    payload_hash: Mapped[str] = mapped_column(String(64))
    signature_valid: Mapped[bool] = mapped_column(Boolean)
    processing_state: Mapped[str] = mapped_column(String(24), default="RECEIVED")
    payload: Mapped[dict | None] = mapped_column(JSON)
    received_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    __table_args__ = (UniqueConstraint("connection_id", "external_event_id", name="uq_provider_event_external_id"),)


class ReconciliationIssue(Base):
    __tablename__ = "reconciliation_issue"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchant.merchant_id"), index=True)
    connection_id: Mapped[int | None] = mapped_column(ForeignKey("provider_connection.id"))
    payment_transaction_id: Mapped[int | None] = mapped_column(ForeignKey("payment_transaction.id"))
    sales_order_id: Mapped[str | None] = mapped_column(ForeignKey("sales_order.sales_order_id"))
    issue_type: Mapped[str] = mapped_column(String(40))
    severity: Mapped[str] = mapped_column(String(12), default="WARNING")
    detail: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(16), default="OPEN")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class InventorySnapshot(Base):
    __tablename__ = "inventory_snapshot"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    merchant_id: Mapped[str] = mapped_column(String(40))
    sku: Mapped[str] = mapped_column(String(80))
    quantity_on_hand: Mapped[int] = mapped_column(Integer)
    captured_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    source: Mapped[str] = mapped_column(String(32))
    connection_id: Mapped[int | None] = mapped_column(ForeignKey("provider_connection.id"))
    __table_args__ = (
        ForeignKeyConstraint(["merchant_id", "sku"], ["product.merchant_id", "product.sku"], name="fk_inventory_product"),
        CheckConstraint("quantity_on_hand >= 0", name="ck_inventory_nonnegative"),
    )


# -------------------------------------------------------------------------------------------------
# Campaign assurance, merchant accounts, settings, audit and feedback (P3 workflow + P2 learning loop).
# -------------------------------------------------------------------------------------------------

class MerchantSettings(Base):
    """Merchant-editable settings. The UPI destination is a display/reference value only: it is never
    used to infer that a payment happened (a static VPA is not a transaction feed)."""
    __tablename__ = "merchant_settings"
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchant.merchant_id"), primary_key=True)
    display_name: Mapped[str | None] = mapped_column(String(120))
    upi_destination_vpa: Mapped[str | None] = mapped_column(String(100))
    upi_destination_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    language: Mapped[str] = mapped_column(String(10), default="en")         # en | hinglish
    monthly_campaign_budget_paise: Mapped[int | None] = mapped_column(Integer)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class MerchantUser(Base):
    __tablename__ = "merchant_user"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchant.merchant_id"), index=True)
    email: Mapped[str] = mapped_column(String(200), unique=True)
    password_hash: Mapped[str] = mapped_column(String(300))
    role: Mapped[str] = mapped_column(String(12), default="OWNER")           # OWNER | STAFF | VIEWER
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    __table_args__ = (CheckConstraint("role IN ('OWNER','STAFF','VIEWER')", name="ck_user_role"),)


class UserSession(Base):
    """Opaque session token; only its SHA-256 hash is stored."""
    __tablename__ = "user_session"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("merchant_user.id"), index=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchant.merchant_id"), index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)


class Campaign(Base):
    """Merchant campaign + experiment design. Configuration is frozen (hash) at approval."""
    __tablename__ = "campaign"
    campaign_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchant.merchant_id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    objective: Mapped[str] = mapped_column(String(30))         # WIN_BACK | GROW_OCCASIONAL | RETAIN_REGULAR | WELCOME_NEW | PRODUCT_PUSH
    target_cohort: Mapped[str] = mapped_column(String(30))     # P1 segment key or ALL_ELIGIBLE
    product_skus: Mapped[list | None] = mapped_column(JSON)
    offer_type: Mapped[str] = mapped_column(String(20), default="PERCENT_OFF")   # PERCENT_OFF | FLAT_OFF | NON_PRICE
    discount_percent: Mapped[int] = mapped_column(Integer, default=0)
    flat_discount_paise: Mapped[int] = mapped_column(Integer, default=0)
    channel: Mapped[str] = mapped_column(String(30), default="SIMULATED_MESSAGE")
    start_at: Mapped[datetime] = mapped_column(UTCDateTime)
    end_at: Mapped[datetime] = mapped_column(UTCDateTime)
    baseline_days: Mapped[int] = mapped_column(Integer, default=30)
    budget_paise: Mapped[int] = mapped_column(Integer, default=0)
    fixed_cost_paise: Mapped[int] = mapped_column(Integer, default=0)
    cost_per_message_paise: Mapped[int] = mapped_column(Integer, default=0)
    holdout_percent: Mapped[int] = mapped_column(Integer, default=20)
    target_audience_size: Mapped[int | None] = mapped_column(Integer)
    expected_metric: Mapped[str] = mapped_column(String(30), default="CONVERSION")
    min_detectable_effect_pp: Mapped[float] = mapped_column(default=5.0)
    # DRAFT | PREFLIGHT_READY | PREFLIGHT_BLOCKED | APPROVED | RUNNING | COMPLETED | CANCELLED
    status: Mapped[str] = mapped_column(String(20), default="DRAFT", index=True)
    data_mode: Mapped[str] = mapped_column(String(8), default="REAL")       # REAL | DEMO
    config_hash: Mapped[str | None] = mapped_column(String(64))
    preflight: Mapped[dict | None] = mapped_column(JSON)
    preflight_config_hash: Mapped[str | None] = mapped_column(String(64))
    recommendation: Mapped[dict | None] = mapped_column(JSON)
    assignment_seed: Mapped[str | None] = mapped_column(String(40))
    approved_by: Mapped[str | None] = mapped_column(String(200))
    approved_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    frozen_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    result: Mapped[dict | None] = mapped_column(JSON)
    created_by: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)
    __table_args__ = (
        CheckConstraint("holdout_percent >= 5 AND holdout_percent <= 50", name="ck_campaign_holdout"),
        CheckConstraint("discount_percent >= 0 AND discount_percent <= 90", name="ck_campaign_discount"),
        CheckConstraint("budget_paise >= 0", name="ck_campaign_budget"),
    )


class CampaignExposure(Base):
    """What was actually sent / shown to a customer. Simulated deliveries are always flagged."""
    __tablename__ = "campaign_exposure"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchant.merchant_id"), index=True)
    campaign_id: Mapped[str] = mapped_column(ForeignKey("campaign.campaign_id"), index=True)
    customer_key: Mapped[str] = mapped_column(String(64))
    channel: Mapped[str] = mapped_column(String(30))
    # SIMULATED_DELIVERED | SIMULATED_FAILED | DELIVERED | FAILED | QUEUED
    delivery_status: Mapped[str] = mapped_column(String(24))
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    receipt_ref: Mapped[str | None] = mapped_column(String(80))
    cost_paise: Mapped[int] = mapped_column(Integer, default=0)
    exposed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    __table_args__ = (UniqueConstraint("campaign_id", "customer_key", name="uq_exposure_once"),)


class CampaignOutcomeFeedback(Base):
    """P2 learning loop record. Only rows with eligible_for_training=True may ever be used for retraining."""
    __tablename__ = "campaign_outcome_feedback"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchant.merchant_id"), index=True)
    campaign_id: Mapped[str] = mapped_column(ForeignKey("campaign.campaign_id"), unique=True)
    recommendation: Mapped[dict | None] = mapped_column(JSON)
    target_cohort: Mapped[str] = mapped_column(String(30))
    product_skus: Mapped[list | None] = mapped_column(JSON)
    predicted_opportunity_score: Mapped[float | None] = mapped_column()
    incremental_conversion_pp: Mapped[float | None] = mapped_column()
    incremental_contribution_paise: Mapped[int | None] = mapped_column(Integer)
    campaign_cost_paise: Mapped[int] = mapped_column(Integer, default=0)
    net_campaign_contribution_paise: Mapped[int | None] = mapped_column(Integer)
    validity_grade: Mapped[str] = mapped_column(String(2))
    verdict: Mapped[str] = mapped_column(String(14))
    data_mode: Mapped[str] = mapped_column(String(8))
    eligible_for_training: Mapped[bool] = mapped_column(Boolean, default=False)
    exclusion_reason: Mapped[str | None] = mapped_column(String(200))
    recorded_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    merchant_id: Mapped[str] = mapped_column(String(40), index=True)
    actor: Mapped[str] = mapped_column(String(200))
    action: Mapped[str] = mapped_column(String(60))
    entity_type: Mapped[str] = mapped_column(String(40))
    entity_id: Mapped[str | None] = mapped_column(String(80))
    detail: Mapped[dict | None] = mapped_column(JSON)
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)


# ================================================================================================================
# Growth layer (Checkpoint 05): subscriptions, referrals, unified rewards, expenses and the merchant network.
# Every row is tenant-scoped by merchant_id. Uniqueness constraints make duplicate rewards structurally impossible.
# ================================================================================================================
class MerchantSubscription(Base):
    """Starter / Growth / Pro plan. Billing is a labelled DEMO flow unless a real billing provider is connected."""
    __tablename__ = "merchant_subscription"
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchant.merchant_id"), primary_key=True)
    plan: Mapped[str] = mapped_column(String(12), default="STARTER")             # STARTER | GROWTH | PRO
    status: Mapped[str] = mapped_column(String(12), default="ACTIVE")            # ACTIVE | TRIAL | CANCELLED
    billing_mode: Mapped[str] = mapped_column(String(12), default="DEMO")        # DEMO | PROVIDER
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    current_period_end: Mapped[datetime] = mapped_column(UTCDateTime)
    cancel_at_period_end: Mapped[bool] = mapped_column(Boolean, default=False)
    pending_plan: Mapped[str | None] = mapped_column(String(12))                 # downgrade applied at period end
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class SubscriptionEvent(Base):
    """Plan history and (demo) billing records."""
    __tablename__ = "subscription_event"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchant.merchant_id"), index=True)
    event_type: Mapped[str] = mapped_column(String(24))      # STARTED | UPGRADED | DOWNGRADE_SCHEDULED | DOWNGRADED | CANCELLED | RESUMED | RENEWED | INVOICE
    from_plan: Mapped[str | None] = mapped_column(String(12))
    to_plan: Mapped[str | None] = mapped_column(String(12))
    amount_paise: Mapped[int] = mapped_column(Integer, default=0)
    billing_mode: Mapped[str] = mapped_column(String(12), default="DEMO")
    actor: Mapped[str | None] = mapped_column(String(200))
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)


class UsageCounter(Base):
    """Monthly usage per feature (copilot messages, simulations, voice characters) for plan limits."""
    __tablename__ = "usage_counter"
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchant.merchant_id"), primary_key=True)
    period: Mapped[str] = mapped_column(String(7), primary_key=True)              # YYYY-MM (UTC)
    feature: Mapped[str] = mapped_column(String(40), primary_key=True)
    count: Mapped[int] = mapped_column(Integer, default=0)


class ReferralCode(Base):
    __tablename__ = "referral_code"
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchant.merchant_id"), primary_key=True)
    code: Mapped[str] = mapped_column(String(16), unique=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class MerchantReferral(Base):
    """A referred merchant. Rewarded only after verified, qualifying onboarding and an explicit approval."""
    __tablename__ = "merchant_referral"
    __table_args__ = (UniqueConstraint("referred_merchant_id", name="uq_referral_referred_once"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    referrer_merchant_id: Mapped[str] = mapped_column(ForeignKey("merchant.merchant_id"), index=True)
    referred_merchant_id: Mapped[str] = mapped_column(ForeignKey("merchant.merchant_id"))
    code: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(20), default="SIGNED_UP")   # SIGNED_UP | VERIFIED | QUALIFIED | REWARD_APPROVED | REJECTED
    signup_fingerprint: Mapped[str | None] = mapped_column(String(64))     # hash of email domain + client; fraud checks only
    reject_reason: Mapped[str | None] = mapped_column(String(120))
    reward_paise: Mapped[int] = mapped_column(Integer, default=0)
    verified_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    qualified_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    approved_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    approved_by: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class LoyaltyProgram(Base):
    """Merchant's loyalty rules. One shared rewards engine reads these; the LLM never decides eligibility."""
    __tablename__ = "loyalty_program"
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchant.merchant_id"), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    points_per_100_rupees: Mapped[int] = mapped_column(Integer, default=1)
    point_value_paise: Mapped[int] = mapped_column(Integer, default=10)          # 100 points = Rs 10
    min_redeem_points: Mapped[int] = mapped_column(Integer, default=100)
    expiry_days: Mapped[int] = mapped_column(Integer, default=180)
    repeat_every_n: Mapped[int] = mapped_column(Integer, default=5)              # every Nth purchase earns a bonus
    repeat_bonus_points: Mapped[int] = mapped_column(Integer, default=20)
    milestones: Mapped[list | None] = mapped_column(JSON)                         # [{"spend_paise": .., "bonus_points": ..}]
    tiers: Mapped[list | None] = mapped_column(JSON)                              # [{"name": .., "min_spend_90d_paise": .., "multiplier": ..}]
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class RewardOffer(Base):
    """Merchant-defined reward / incentive for a behaviour group. Starts as DRAFT; owner activates it."""
    __tablename__ = "reward_offer"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchant.merchant_id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    audience: Mapped[str] = mapped_column(String(16))              # NEW | REGULAR | INACTIVE | HIGH_VALUE | ALL
    reward_type: Mapped[str] = mapped_column(String(16))           # BONUS_POINTS | PERCENT_OFF | FLAT_OFF | FREE_ITEM
    value: Mapped[int] = mapped_column(Integer, default=0)         # points, percent, paise or units (by type)
    points_cost: Mapped[int] = mapped_column(Integer, default=0)   # points needed to redeem (0 = automatic bonus)
    max_per_customer: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(12), default="DRAFT")   # DRAFT | ACTIVE | PAUSED | ENDED
    source: Mapped[str] = mapped_column(String(20), default="MERCHANT")   # MERCHANT | COPILOT_DRAFT | SUGGESTED
    created_by: Mapped[str | None] = mapped_column(String(200))
    approved_by: Mapped[str | None] = mapped_column(String(200))
    activated_at: Mapped[datetime | None] = mapped_column(UTCDateTime)    # bonuses apply only to purchases after this
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class LoyaltyLedger(Base):
    """Append-only points ledger. (merchant, entry_type, source_ref) is unique: a purchase earns at most once,
    a refund reverses at most once per refunded amount, a redemption request is processed at most once."""
    __tablename__ = "loyalty_ledger"
    __table_args__ = (UniqueConstraint("merchant_id", "entry_type", "source_ref", name="uq_loyalty_once"),
                      Index("ix_loyalty_customer", "merchant_id", "customer_key"))
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchant.merchant_id"))
    customer_key: Mapped[str] = mapped_column(String(64))
    entry_type: Mapped[str] = mapped_column(String(12))        # EARN | BONUS | REDEEM | REVERSE | EXPIRE
    points: Mapped[int] = mapped_column(Integer)               # positive for EARN/BONUS, negative otherwise
    source_ref: Mapped[str] = mapped_column(String(120))       # TXN:<id> | REFUND:<id>:<paise> | REDEEM:<idempotency> | ...
    payment_transaction_id: Mapped[int | None] = mapped_column(ForeignKey("payment_transaction.id"))
    offer_id: Mapped[int | None] = mapped_column(ForeignKey("reward_offer.id"))
    reason: Mapped[str] = mapped_column(String(200))
    earned_at: Mapped[datetime] = mapped_column(UTCDateTime)    # business time of the underlying event
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class MerchantExpense(Base):
    """Monthly operating costs the merchant chooses to enter. Profit is only calculated when costs exist."""
    __tablename__ = "merchant_expense"
    __table_args__ = (UniqueConstraint("merchant_id", "month", "category", name="uq_expense_month_category"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchant.merchant_id"), index=True)
    month: Mapped[str] = mapped_column(String(7))               # YYYY-MM (merchant local)
    category: Mapped[str] = mapped_column(String(20))           # RENT | STAFF | UTILITIES | PAYMENT_CHARGES | MARKETING | OTHER
    amount_paise: Mapped[int] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class NetworkProfile(Base):
    """Opt-in listing in the Cross-Merchant Growth Network. Only aggregates are ever shared."""
    __tablename__ = "network_profile"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    merchant_id: Mapped[str | None] = mapped_column(ForeignKey("merchant.merchant_id"), unique=True)  # None = directory-only demo partner
    display_name: Mapped[str] = mapped_column(String(120))
    category: Mapped[str] = mapped_column(String(80))
    city: Mapped[str] = mapped_column(String(60))
    area: Mapped[str | None] = mapped_column(String(80))
    blurb: Mapped[str | None] = mapped_column(String(240))
    opted_in: Mapped[bool] = mapped_column(Boolean, default=False)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Partnership(Base):
    """A collaborative promotion between two network members. Both sides must accept before it can run."""
    __tablename__ = "partnership"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    proposer_merchant_id: Mapped[str] = mapped_column(ForeignKey("merchant.merchant_id"), index=True)
    partner_profile_id: Mapped[int] = mapped_column(ForeignKey("network_profile.id"), index=True)
    offer_text: Mapped[str] = mapped_column(String(300))
    proposer_share_percent: Mapped[int] = mapped_column(Integer, default=50)      # who pays for the joint offer
    code: Mapped[str] = mapped_column(String(16), unique=True)                    # shared redemption code
    status: Mapped[str] = mapped_column(String(12), default="PROPOSED")           # PROPOSED | ACCEPTED | DECLINED | ACTIVE | ENDED
    partner_consent_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    redemptions_at_proposer: Mapped[int] = mapped_column(Integer, default=0)
    redemptions_at_partner: Mapped[int] = mapped_column(Integer, default=0)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)
