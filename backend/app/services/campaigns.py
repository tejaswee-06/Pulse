"""Campaign customer-impact: observed counts vs holdout-adjusted (incremental) lift.

"Observed" = customers who paid after being assigned. It is NOT "caused by the campaign".
Only the difference between the TREATMENT and HOLDOUT conversion rates (same window, same definition)
may be reported as incremental, and only with enough customers per arm (P1's min_denominator_for_rate).
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import Settings
from ..database import utcnow
from ..models import CampaignAssignment, PaymentOrder, PaymentTransaction
from ..p1_bridge import load_analytics_config


def customer_impact(db: Session, settings: Settings, merchant_id: str, campaign_id: str,
                    until: datetime | None = None) -> dict:
    until = until or utcnow()
    assignments = list(db.scalars(select(CampaignAssignment).where(
        CampaignAssignment.merchant_id == merchant_id, CampaignAssignment.campaign_id == campaign_id)))
    min_n = int(load_analytics_config(str(settings.p1_project_dir))["repeat_purchase"]["min_denominator_for_rate"])
    arms: dict[str, dict] = {a: {"assigned": 0, "paying_customers": 0, "first_time_buyers": 0,
                                 "returning_buyers": 0} for a in ("TREATMENT", "HOLDOUT")}
    by_customer = {a.customer_key: a for a in assignments}
    if by_customer:
        pays: dict[str, list[datetime]] = {}
        for key, ts in db.execute(select(PaymentTransaction.customer_key, PaymentTransaction.txn_at).where(
                PaymentTransaction.merchant_id == merchant_id, PaymentTransaction.is_qualifying.is_(True),
                PaymentTransaction.customer_key.in_(list(by_customer)), PaymentTransaction.txn_at.is_not(None))):
            pays.setdefault(key, []).append(ts)
        for key, a in by_customer.items():
            arm = arms[a.arm]
            arm["assigned"] += 1
            times = sorted(pays.get(key, []))
            after = [t for t in times if a.assigned_at <= t <= until]
            if after:
                arm["paying_customers"] += 1
                if any(t < a.assigned_at for t in times):
                    arm["returning_buyers"] += 1
                else:
                    arm["first_time_buyers"] += 1
    for arm in arms.values():
        arm["conversion_rate"] = round(arm["paying_customers"] / arm["assigned"], 4) if arm["assigned"] else None

    t, h = arms["TREATMENT"], arms["HOLDOUT"]
    if t["assigned"] >= min_n and h["assigned"] >= min_n:
        lift = round(t["conversion_rate"] - h["conversion_rate"], 4)
        adjusted = {"status": "OK", "lift_pp": round(lift * 100, 2),
                    "incremental_paying_customers": round(lift * t["assigned"], 1),
                    "min_customers_per_arm": min_n}
    else:
        adjusted = {"status": "INSUFFICIENT_DATA", "lift_pp": None, "incremental_paying_customers": None,
                    "min_customers_per_arm": min_n,
                    "reason": "Both TREATMENT and HOLDOUT need at least the minimum assigned customers."}

    paid = db.execute(select(func.count(), func.coalesce(func.sum(PaymentTransaction.amount_paise), 0)).select_from(
        PaymentOrder).join(PaymentTransaction, PaymentTransaction.order_id == PaymentOrder.order_id).where(
        PaymentOrder.merchant_id == merchant_id, PaymentOrder.campaign_id == campaign_id,
        PaymentTransaction.is_qualifying.is_(True))).one()
    return {
        "campaign_id": campaign_id, "as_of": until, "window": "from each customer's assignment time until as_of",
        "observed": {"arms": arms, "campaign_tagged_paid_orders": int(paid[0]),
                     "campaign_tagged_gross_paise": int(paid[1]),
                     "note": "Observed counts are not causal. Only holdout_adjusted may be called incremental."},
        "holdout_adjusted": adjusted,
    }
