"""Customer payment summaries and segment/category updates.

The summary is always RECOMPUTED from qualifying payment_transaction rows (never incremented), so
replays, retries and refunds cannot double count. Segments come from P1's own rule engine.

Lifecycle labels (guide §12):  NONE -> NEW (first qualifying purchase) -> OCCASIONAL / REGULAR / LAPSED
and REACTIVATED (a LAPSED customer paid again). P1 has no AT_RISK segment; it is intentionally not invented here.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings
from ..database import utcnow
from ..models import Customer, CustomerPaymentSummary, Merchant, PaymentTransaction
from ..p1_bridge import classify_segment


@dataclass
class _Row:
    txn_at: datetime
    amount: int
    refunded: int
    reversed_: int
    source: str


def merchant_tz(db: Session, merchant_id: str) -> ZoneInfo:
    tz = db.scalar(select(Merchant.timezone).where(Merchant.merchant_id == merchant_id)) or "Asia/Kolkata"
    return ZoneInfo(tz)


def refresh_qualifying(tx: PaymentTransaction) -> None:
    """A payment counts as a purchase only if verified SUCCESS and not refunded down to zero."""
    tx.is_qualifying = tx.verified_status == "SUCCESS" and tx.net_paise > 0 and not tx.anomaly


def _values(rows: list[_Row], tz: ZoneInfo, as_of: date, settings: Settings, merchant_id: str,
            prior: CustomerPaymentSummary | None) -> dict:
    dates = [r.txn_at.astimezone(tz).date() for r in rows]
    seg = classify_segment(settings.p1_project_dir, merchant_id, dates, as_of)
    count = len(rows)
    gross = sum(r.amount for r in rows)
    refunded = sum(r.refunded + r.reversed_ for r in rows)
    live = sum(1 for r in rows if r.source != "P1_HISTORY")
    if count == 0:
        label = "NONE"
    elif count == 1:
        label = "NEW"
    else:
        label = seg["segment_key"]
    if (prior is not None and prior.segment_key == "LAPSED" and seg["segment_key"] != "LAPSED"
            and count > prior.successful_payment_count and count > 1):
        label = "REACTIVATED"
    elif prior is not None and prior.lifecycle_label == "REACTIVATED" and count == prior.successful_payment_count:
        label = "REACTIVATED"   # sticky until the customer's next payment
    return {
        "successful_payment_count": count, "live_payment_count": live,
        "first_paid_at": min((r.txn_at for r in rows), default=None),
        "last_paid_at": max((r.txn_at for r in rows), default=None),
        "gross_paid_paise": gross, "refunded_paise": refunded, "net_paid_paise": gross - refunded,
        "frequency_90d": seg["frequency_90d"], "recency_days": seg["recency_days"],
        "segment_key": seg["segment_key"], "segment_id": seg["segment_id"], "lifecycle_label": label,
        "as_of_date": as_of.isoformat(), "updated_at": utcnow(),
    }


def _qualifying_rows(db: Session, merchant_id: str, customer_key: str | None = None) -> dict[str, list[_Row]]:
    q = select(PaymentTransaction).where(PaymentTransaction.merchant_id == merchant_id,
                                         PaymentTransaction.is_qualifying.is_(True),
                                         PaymentTransaction.customer_key.is_not(None),
                                         PaymentTransaction.txn_at.is_not(None))
    if customer_key is not None:
        q = q.where(PaymentTransaction.customer_key == customer_key)
    out: dict[str, list[_Row]] = defaultdict(list)
    for t in db.scalars(q):
        out[t.customer_key].append(_Row(t.txn_at, t.amount_paise, t.refunded_paise, t.reversed_paise, t.source))
    return out


def recompute_customer_summary(db: Session, settings: Settings, merchant_id: str, customer_key: str,
                               as_of: date | None = None) -> CustomerPaymentSummary:
    db.flush()   # sessions use autoflush=False: pending is_qualifying changes must reach the DB before we query
    tz = merchant_tz(db, merchant_id)
    as_of = as_of or datetime.now(tz).date()
    rows = _qualifying_rows(db, merchant_id, customer_key).get(customer_key, [])
    prior = db.get(CustomerPaymentSummary, (merchant_id, customer_key))
    vals = _values(rows, tz, as_of, settings, merchant_id, prior)
    if prior is None:
        prior = CustomerPaymentSummary(merchant_id=merchant_id, customer_key=customer_key)
        db.add(prior)
    for k, v in vals.items():
        setattr(prior, k, v)
    db.flush()
    return prior


def recompute_all_summaries(db: Session, settings: Settings, merchant_id: str, as_of: date | None = None) -> int:
    """Bulk (re)build for every customer of a merchant, e.g. after seeding P1 history or as a daily job
    so recency-based segments keep ageing even for customers who have not paid recently."""
    db.flush()
    tz = merchant_tz(db, merchant_id)
    as_of = as_of or datetime.now(tz).date()
    rows = _qualifying_rows(db, merchant_id)
    priors = {s.customer_key: s for s in db.scalars(select(CustomerPaymentSummary)
                                                    .where(CustomerPaymentSummary.merchant_id == merchant_id))}
    n = 0
    for (key,) in db.execute(select(Customer.customer_key).where(Customer.merchant_id == merchant_id)):
        prior = priors.get(key)
        vals = _values(rows.get(key, []), tz, as_of, settings, merchant_id, prior)
        if prior is None:
            prior = CustomerPaymentSummary(merchant_id=merchant_id, customer_key=key)
            db.add(prior)
        for k, v in vals.items():
            setattr(prior, k, v)
        n += 1
    db.flush()
    return n
