"""Canonical ingest for authorised non-PG payment feeds and report imports."""
from __future__ import annotations

from datetime import datetime, timezone
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import Settings
from ..database import utcnow
from ..models import (Customer, OrderPaymentAllocation, PaymentTransaction, ProviderConnection,
                      ReconciliationIssue, SalesOrder)
from .customers import recompute_customer_summary, refresh_qualifying


def parse_provider_datetime(value: str | None) -> datetime:
    if not value:
        return utcnow()
    raw = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(raw)
        return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)
    except ValueError as exc:
        raise ValueError("txn_at must be ISO-8601 with an optional timezone") from exc


def _find_sales_order(db: Session, merchant_id: str, external_ref: str | None) -> SalesOrder | None:
    if not external_ref:
        return None
    return db.scalar(select(SalesOrder).where(SalesOrder.merchant_id == merchant_id,
                                               SalesOrder.external_order_ref == external_ref))


def allocate_to_sales_order(db: Session, tx: PaymentTransaction, order: SalesOrder | None,
                             amount_paise: int | None = None) -> bool:
    """Allocate a verified tender to an invoice, never allocating more than the invoice balance."""
    if order is None or tx.verified_status != "SUCCESS":
        return False
    existing = db.scalar(select(OrderPaymentAllocation).where(
        OrderPaymentAllocation.sales_order_id == order.sales_order_id,
        OrderPaymentAllocation.payment_transaction_id == tx.id))
    if existing:
        return True
    already = db.scalar(select(func.coalesce(func.sum(OrderPaymentAllocation.allocated_paise), 0)).where(
        OrderPaymentAllocation.sales_order_id == order.sales_order_id)) or 0
    available = max(0, order.total_paise - already)
    allocation = amount_paise if amount_paise is not None else tx.net_paise
    if allocation <= 0 or allocation > available:
        db.add(ReconciliationIssue(merchant_id=tx.merchant_id, connection_id=tx.connection_id,
                                   payment_transaction_id=tx.id, sales_order_id=order.sales_order_id,
                                   issue_type="ALLOCATION_MISMATCH", severity="ERROR",
                                   detail=f"Payment allocation {allocation} paise exceeds invoice balance {available} paise"))
        return False
    db.add(OrderPaymentAllocation(sales_order_id=order.sales_order_id, payment_transaction_id=tx.id,
                                  allocated_paise=allocation))
    db.flush()
    updated_allocated = already + allocation
    if updated_allocated >= order.total_paise:
        order.status = "PAID"
    elif updated_allocated > 0:
        order.status = "PARTIALLY_PAID"
    return True


def ingest_payment(db: Session, settings: Settings, connection: ProviderConnection, *,
                   provider_txn_id: str, amount_paise: int, currency: str = "INR", status: str,
                   txn_at: datetime, payment_mode: str | None = None, bank_txn_id: str | None = None,
                   external_order_ref: str | None = None, customer_key_hint: str | None = None,
                   terminal_id: str | None = None, outlet_id: str | None = None, verification_level: str = "PROVIDER_WEBHOOK",
                   data_freshness: str = "NEAR_REAL_TIME", source: str = "PROVIDER_FEED") -> tuple[PaymentTransaction, bool]:
    """Persist a normalized payment once. Caller must have authenticated its source first."""
    if connection.status != "ACTIVE":
        raise ValueError("Provider connection is not active")
    if not provider_txn_id or len(provider_txn_id) > 80:
        raise ValueError("provider_txn_id is required and must be <= 80 characters")
    if amount_paise <= 0 or amount_paise > 2_000_000_000:
        raise ValueError("amount_paise is outside supported bounds")
    if currency != "INR":
        raise ValueError("Only INR is supported in this prototype")
    status = status.upper()
    if status not in {"SUCCESS", "FAILED", "PENDING", "UNKNOWN"}:
        raise ValueError("status must be SUCCESS, FAILED, PENDING or UNKNOWN")

    existing = db.scalar(select(PaymentTransaction).where(
        PaymentTransaction.merchant_id == connection.merchant_id,
        PaymentTransaction.provider == connection.provider,
        PaymentTransaction.provider_txn_id == provider_txn_id))
    if existing:
        # Replayed/late provider messages can improve metadata but must not downgrade confirmed success.
        linked_order = _find_sales_order(db, connection.merchant_id, external_order_ref or existing.external_order_ref)
        incoming_customer = linked_order.customer_key if linked_order else customer_key_hint
        if incoming_customer and db.get(Customer, (connection.merchant_id, incoming_customer)) is None:
            raise ValueError("customer_key does not belong to this merchant")
        if existing.customer_key and incoming_customer and existing.customer_key != incoming_customer:
            db.add(ReconciliationIssue(merchant_id=connection.merchant_id, connection_id=connection.id,
                                       payment_transaction_id=existing.id,
                                       issue_type="CUSTOMER_LINK_CONFLICT", severity="ERROR",
                                       detail="A duplicate provider transaction resolved to a different customer"))
            db.flush()
            return existing, False
        if existing.customer_key is None and incoming_customer:
            existing.customer_key = incoming_customer
            existing.updated_at = utcnow()
            db.flush()
            if existing.verified_status == "SUCCESS":
                recompute_customer_summary(db, settings, existing.merchant_id, incoming_customer)
        if existing.verified_status != "SUCCESS" and status == "SUCCESS":
            existing.verified_status = "SUCCESS"
            existing.provider_status = status
            existing.txn_at = txn_at
            existing.bank_txn_id = bank_txn_id or existing.bank_txn_id
            existing.payment_mode = payment_mode or existing.payment_mode
            existing.verification_level = verification_level
            existing.data_freshness = data_freshness
            existing.updated_at = utcnow()
            refresh_qualifying(existing)
            db.flush()
            if existing.customer_key:
                recompute_customer_summary(db, settings, existing.merchant_id, existing.customer_key)
            so = linked_order
            allocate_to_sales_order(db, existing, so)
            return existing, True
        return existing, False

    so = _find_sales_order(db, connection.merchant_id, external_order_ref)
    customer_key = so.customer_key if so else customer_key_hint
    if customer_key and db.get(Customer, (connection.merchant_id, customer_key)) is None:
        raise ValueError("customer_key does not belong to this merchant")
    tx = PaymentTransaction(
        merchant_id=connection.merchant_id, order_id=None, customer_key=customer_key,
        source=source, provider=connection.provider, provider_txn_id=provider_txn_id,
        bank_txn_id=bank_txn_id, mid=connection.external_account_id, connection_id=connection.id,
        source_channel=connection.channel, verification_level=verification_level,
        data_freshness=data_freshness, external_order_ref=external_order_ref,
        terminal_id=terminal_id or connection.terminal_id, outlet_id=outlet_id or connection.outlet_id,
        amount_paise=amount_paise, currency=currency, payment_mode=payment_mode,
        provider_status=status, verified_status=status, txn_at=txn_at,
        is_qualifying=False, is_test=connection.environment != "production", is_synthetic=False,
        created_at=utcnow(), updated_at=utcnow())
    db.add(tx)
    # Let a concurrent duplicate raise IntegrityError to the caller; callers that process
    # batches wrap each row in a SAVEPOINT so one duplicate cannot roll back the whole batch.
    db.flush()

    refresh_qualifying(tx)
    if status == "SUCCESS":
        allocate_to_sales_order(db, tx, so)
        if tx.customer_key:
            recompute_customer_summary(db, settings, tx.merchant_id, tx.customer_key)
    return tx, True
