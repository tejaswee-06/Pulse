"""Campaign assurance: BEFORE (preflight) -> DURING (integrity monitor) -> AFTER (causal + economic verdict).

Design rules enforced here (and tested):
* Only a randomised TREATMENT vs HOLDOUT comparison is ever called incremental.
* Revenue is never called profit; contribution needs COGS for every counted line, otherwise it is unavailable.
* Discounts are already inside net revenue, so "campaign cost" is the NON-discount cost (messages, fixed costs).
* The verdict is produced by deterministic rules. No model or LLM can change it.
* Money is integer paise throughout; only reported rates are floats.
"""
from __future__ import annotations

import hashlib
import json
import math
from collections import defaultdict
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import utcnow
from ..models import (Campaign, CampaignAssignment, CampaignExposure, Customer, PaymentEvent, PaymentTransaction,
                      ProviderConnection, ProviderEvent, SalesOrder)
from ..p1_bridge import load_analytics_config
from . import stats
from .data import Purchase, latest_stock, merchant_tz, p1_features, product_unit_economics, purchases, sku_daily_units

COHORT_TO_SEGMENT = {"REGULAR": "REGULAR", "OCCASIONAL": "OCCASIONAL", "LAPSED": "LAPSED",
                     "NEW_TO_OBSERVED_HISTORY": "NO_PURCHASE_HISTORY"}
SEGMENT_TO_REPORT = {"REGULAR": "REGULAR_CUSTOMER", "OCCASIONAL": "OCCASIONAL_CUSTOMER", "LAPSED": "REACTIVATED",
                     "NO_PURCHASE_HISTORY": "NEW_TO_OBSERVED_HISTORY"}
CONFIG_FIELDS = ("name", "objective", "target_cohort", "product_skus", "offer_type", "discount_percent",
                 "flat_discount_paise", "channel", "start_at", "end_at", "baseline_days", "budget_paise",
                 "fixed_cost_paise", "cost_per_message_paise", "holdout_percent", "expected_metric",
                 "min_detectable_effect_pp", "data_mode")


def min_per_arm(settings) -> int:
    return int(load_analytics_config(str(settings.p1_project_dir))["repeat_purchase"]["min_denominator_for_rate"])


def config_hash(c: Campaign) -> str:
    cfg = {}
    for f in CONFIG_FIELDS:
        v = getattr(c, f)
        cfg[f] = v.isoformat() if isinstance(v, datetime) else v
    return hashlib.sha256(json.dumps(cfg, sort_keys=True, default=str).encode()).hexdigest()


def measurement_days(c: Campaign) -> float:
    return max((c.end_at - c.start_at).total_seconds() / 86400, 1 / 24)


def _check(code: str, status: str, detail: str, **values) -> dict:
    return {"code": code, "status": status, "detail": detail, "values": values}


# ----------------------------------------------------------------------------------------------------- audience
def audience(db: Session, settings, c: Campaign, as_of_dt: datetime | None = None) -> dict:
    """Eligible target audience as of the day before campaign start, using P1's features/segments/eligibility."""
    tz = merchant_tz(db, c.merchant_id)
    as_of = ((as_of_dt or c.start_at) - timedelta(days=1)).astimezone(tz).date()
    feats = p1_features(db, settings.p1_project_dir, c.merchant_id, as_of)
    if feats.empty:
        return {"as_of": as_of.isoformat(), "eligible": [], "segment_of": {}, "excluded": {}, "cohort_size": 0,
                "features": feats}
    want = COHORT_TO_SEGMENT.get(c.target_cohort)
    pool = feats if c.target_cohort == "ALL_ELIGIBLE" else feats[feats["segment_key"] == want]
    eligible = pool[pool["eligibility_status"] == "ELIGIBLE"]
    excluded: dict[str, int] = defaultdict(int)
    for codes in pool.loc[pool["eligibility_status"] != "ELIGIBLE", "eligibility_reason_codes"]:
        for code in str(codes).split(";"):
            excluded[code] += 1
    return {"as_of": as_of.isoformat(), "eligible": sorted(eligible["customer_id"].tolist()),
            "segment_of": dict(zip(feats["customer_id"], feats["segment_key"])), "excluded": dict(excluded),
            "cohort_size": int(len(pool)), "features": feats}


def historical_cohort_conversion(db: Session, settings, c: Campaign) -> dict:
    """Backtest: of the customers who were in this cohort one measurement-length earlier, what share bought
    in the following window? Used as the baseline rate for power; it is not a prediction."""
    days = max(1, round(measurement_days(c)))
    earlier = c.start_at - timedelta(days=days)
    tz = merchant_tz(db, c.merchant_id)
    feats = p1_features(db, settings.p1_project_dir, c.merchant_id, (earlier - timedelta(days=1)).astimezone(tz).date())
    if feats.empty:
        return {"rate": None, "n": 0}
    want = COHORT_TO_SEGMENT.get(c.target_cohort)
    pool = feats if c.target_cohort == "ALL_ELIGIBLE" else feats[feats["segment_key"] == want]
    keys = set(pool["customer_id"])
    if not keys:
        return {"rate": None, "n": 0}
    bought = {p.customer_key for p in purchases(db, c.merchant_id, earlier, c.start_at) if p.customer_key in keys}
    return {"rate": len(bought) / len(keys), "n": len(keys), "window_start": earlier.isoformat(),
            "window_end": c.start_at.isoformat()}


def estimate_spend(n_treatment: int, p_base: float, target_lift: float, aov_paise: int | None, offer_type: str,
                   discount_percent: int, flat_discount_paise: int, fixed_cost_paise: int,
                   cost_per_message_paise: int) -> dict:
    """Single spend estimator shared by preflight and the recommender (so a proposal faces the same maths)."""
    expected_buyers = n_treatment * min(1.0, p_base + target_lift)
    per_order = (aov_paise or 0) * discount_percent / 100 if offer_type == "PERCENT_OFF" else (
        flat_discount_paise if offer_type == "FLAT_OFF" else 0)
    discount = round(expected_buyers * per_order)
    messages = n_treatment * cost_per_message_paise
    return {"estimated_spend_paise": discount + messages + fixed_cost_paise, "estimated_discount_paise": discount,
            "estimated_message_cost_paise": messages, "fixed_cost_paise": fixed_cost_paise,
            "expected_buyers": round(expected_buyers, 1)}


# ---------------------------------------------------------------------------------------------------- preflight
def preflight(db: Session, settings, c: Campaign, now: datetime | None = None) -> dict:
    now = now or utcnow()
    checks: list[dict] = []
    min_n = min_per_arm(settings)
    days = measurement_days(c)
    h = c.holdout_percent / 100

    aud = audience(db, settings, c)
    n = len(aud["eligible"])
    n_h = round(n * h)
    n_t = n - n_h
    checks.append(_check("AUDIENCE_AVAILABLE", "PASS" if n >= 2 * min_n else ("FAIL" if n == 0 else "NEEDS_DATA"),
        f"{n} eligible customers in cohort {c.target_cohort} as of {aud['as_of']} (P1 segment rules).",
        eligible=n, cohort_size=aud["cohort_size"]))
    checks.append(_check("CONSENT_ELIGIBILITY", "FAIL" if aud["cohort_size"] and n == 0 else "PASS",
        "Only customers with granted consent, not opted out, active and data-quality OK are contactable (P1 eligibility).",
        excluded_by_reason=aud["excluded"]))
    checks.append(_check("SAMPLE_SIZE", "PASS" if n_t >= min_n and n_h >= min_n else "NEEDS_DATA",
        f"Planned split: {n_t} treatment / {n_h} holdout. P1 minimum per arm is {min_n}.",
        treatment=n_t, holdout=n_h, min_per_arm=min_n))

    hist = historical_cohort_conversion(db, settings, c)
    p_base = hist["rate"] if hist["rate"] is not None else 0.1
    mde = stats.mde_two_proportions(p_base, n_t, n_h) if n_t and n_h else None
    target = c.min_detectable_effect_pp / 100
    need = stats.required_n_per_arm(p_base, target, h)
    if mde is None:
        pstat = "NEEDS_DATA"
    elif mde <= target:
        pstat = "PASS"
    elif mde <= 2 * target:
        pstat = "WARN"
    else:
        pstat = "NEEDS_DATA"
    checks.append(_check("STATISTICAL_POWER", pstat,
        "Minimum detectable lift at 80% power, 5% two-sided significance, using the cohort's historical conversion "
        "as the baseline rate (floor 10% assumed if no history).",
        baseline_conversion=round(p_base, 4), baseline_source="historical_cohort_backtest" if hist["rate"] is not None
        else "ASSUMED_DEFAULT", mde_pp=round(mde * 100, 2) if mde else None,
        target_mde_pp=c.min_detectable_effect_pp,
        required_treatment=need[0] if need else None, required_holdout=need[1] if need else None))
    checks.append(_check("RANDOMISATION_DESIGN",
        "PASS" if 10 <= c.holdout_percent <= 50 else "WARN",
        "Customers are split by a seeded SHA-256 hash within each P1 segment, frozen at approval and never "
        "re-assigned. Holdout customers receive nothing.", holdout_percent=c.holdout_percent))

    # Economics for budget / margin checks.
    base_start = c.start_at - timedelta(days=c.baseline_days)
    base = purchases(db, c.merchant_id, base_start, c.start_at)
    aov = round(sum(p.net_revenue_paise for p in base) / len(base)) if base else None
    spend = estimate_spend(n_t, p_base, target, aov, c.offer_type, c.discount_percent, c.flat_discount_paise,
                           c.fixed_cost_paise, c.cost_per_message_paise)
    est_total, est_discount, est_messages = (spend["estimated_spend_paise"], spend["estimated_discount_paise"],
                                             spend["estimated_message_cost_paise"])
    if c.budget_paise <= 0 and est_total > 0:
        bstat = "FAIL"
    else:
        bstat = "PASS" if est_total <= c.budget_paise else ("WARN" if est_total <= 1.2 * c.budget_paise else "FAIL")
    checks.append(_check("BUDGET", bstat,
        "Estimated spend = expected redemptions x average order discount + messages + fixed cost. Estimate only.",
        budget_paise=c.budget_paise, estimated_spend_paise=est_total, estimated_discount_paise=est_discount,
        estimated_message_cost_paise=est_messages, fixed_cost_paise=c.fixed_cost_paise, average_order_paise=aov))

    skus = c.product_skus or []
    margin_rows, mstat = [], "PASS"
    for sku in skus:
        econ = product_unit_economics(db, c.merchant_id, sku)
        margin_rows.append(econ)
        if econ["unit_price_paise"] is None:
            mstat = "FAIL" if mstat != "FAIL" else mstat
            econ["issue"] = "UNKNOWN_SKU_OR_NO_SALES"
        elif econ["unit_margin_percent"] is None:
            econ["issue"] = "COGS_MISSING_CONTRIBUTION_WILL_BE_UNAVAILABLE"
            mstat = "WARN" if mstat == "PASS" else mstat
        elif c.offer_type == "PERCENT_OFF" and c.discount_percent >= econ["unit_margin_percent"]:
            econ["issue"] = "DISCOUNT_AT_OR_ABOVE_UNIT_MARGIN"
            mstat = "FAIL"
        elif c.offer_type == "PERCENT_OFF" and c.discount_percent > 0.6 * econ["unit_margin_percent"]:
            econ["issue"] = "DISCOUNT_CONSUMES_MOST_OF_MARGIN"
            mstat = "WARN" if mstat == "PASS" else mstat
    if not skus:
        cogs_cover = [p.cogs_paise is not None for p in base]
        share = sum(cogs_cover) / len(cogs_cover) if cogs_cover else 0
        mstat = "PASS" if share == 1 else "WARN"
        margin_rows = [{"scope": "ALL_PRODUCTS", "baseline_purchases_with_cogs_percent": round(share * 100, 1)}]
    checks.append(_check("PRODUCT_MARGIN", mstat,
        "A percentage discount at or above the product's unit margin sells every discounted unit at a loss.",
        products=margin_rows))

    inv_rows, istat = [], "PASS"
    for sku in skus:
        stock = latest_stock(db, c.merchant_id, sku)
        daily = sku_daily_units(db, c.merchant_id, sku, base_start, c.start_at)
        rate = sum(daily.values()) / max(len(daily), 1)
        need_units = math.ceil(rate * days * 1.5)
        row = {"sku": sku, "stock_units": stock, "normal_units_per_day": round(rate, 3),
               "units_needed_with_50pct_buffer": need_units}
        if stock is None:
            row["issue"] = "NO_STOCK_SNAPSHOT"
            istat = "WARN" if istat == "PASS" else istat
        elif stock == 0:
            row["issue"] = "OUT_OF_STOCK"
            istat = "FAIL"
        elif stock < need_units:
            row["issue"] = "STOCK_MAY_RUN_OUT"
            istat = "WARN" if istat == "PASS" else istat
        inv_rows.append(row)
    checks.append(_check("INVENTORY", istat if skus else "PASS",
        "Stock must cover normal demand plus a 50% buffer for the campaign period." if skus else
        "No specific products selected; inventory not constrained.", products=inv_rows))

    first_txn = db.scalar(select(func.min(PaymentTransaction.txn_at)).where(
        PaymentTransaction.merchant_id == c.merchant_id, PaymentTransaction.is_qualifying.is_(True)))
    history_days = (c.start_at - first_txn).days if first_txn else 0
    wstat = "PASS" if 7 <= days <= 60 and history_days >= c.baseline_days else (
        "FAIL" if not 7 <= days <= 60 else "NEEDS_DATA")
    checks.append(_check("MEASUREMENT_WINDOW", wstat,
        f"Measure for {days:.0f} days against a {c.baseline_days}-day pre-campaign baseline.",
        measurement_days=round(days, 2), baseline_days=c.baseline_days, history_days_available=history_days))

    ref = min(now, c.start_at) if c.data_mode == "DEMO" else now
    last_seen = db.scalar(select(func.max(PaymentTransaction.txn_at)).where(
        PaymentTransaction.merchant_id == c.merchant_id, PaymentTransaction.is_qualifying.is_(True),
        PaymentTransaction.txn_at <= ref))
    last_inv = db.scalar(select(func.max(SalesOrder.order_at)).where(
        SalesOrder.merchant_id == c.merchant_id, SalesOrder.status == "PAID", SalesOrder.order_at <= ref))
    last_seen = max([t for t in (last_seen, last_inv) if t is not None], default=None)
    age_h = (ref - last_seen).total_seconds() / 3600 if last_seen else None
    fstat = "NEEDS_DATA" if age_h is None else ("PASS" if age_h <= 72 else ("WARN" if age_h <= 168 else "NEEDS_DATA"))
    conns = [{"provider": p.provider, "channel": p.channel, "access_mode": p.access_mode, "status": p.status,
              "freshness": "BATCH" if p.access_mode == "REPORT_IMPORT" else "NEAR_REAL_TIME"}
             for p in db.scalars(select(ProviderConnection).where(ProviderConnection.merchant_id == c.merchant_id))]
    checks.append(_check("DATA_FRESHNESS", fstat, "Latest verified purchase must be recent enough to trust the baseline.",
        latest_purchase_at=last_seen.isoformat() if last_seen else None,
        age_hours=round(age_h, 1) if age_h is not None else None, connections=conns))

    linked = sum(1 for p in base if p.customer_key)
    with_items = sum(1 for p in base if p.has_invoice)
    verified_inv = sum(1 for p in base if p.has_invoice and p.payment_verified)
    cov = linked / len(base) if base else 0
    cstat = "NEEDS_DATA" if not base else ("PASS" if cov >= 0.5 else "WARN")
    checks.append(_check("PAYMENT_SOURCE_COVERAGE", cstat,
        "Share of baseline purchases linked to a known customer and to invoice line items. Unlinked purchases "
        "stay UNMATCHED and are excluded from customer-level causal claims.",
        baseline_purchases=len(base), customer_linked_percent=round(cov * 100, 1),
        with_invoice_items_percent=round(with_items / len(base) * 100, 1) if base else None,
        invoices_with_verified_payment_percent=round(verified_inv / with_items * 100, 1) if with_items else None))

    if c.data_mode == "REAL":
        checks.append(_check("START_IN_FUTURE", "PASS" if c.start_at > now else "FAIL",
            "Assignment must be frozen before the campaign starts, otherwise the comparison is biased.",
            start_at=c.start_at.isoformat()))

    statuses = {ch["status"] for ch in checks}
    status = "NOT_READY" if "FAIL" in statuses else ("NEEDS_MORE_DATA" if "NEEDS_DATA" in statuses else "READY")
    reasons = [ch["code"] for ch in checks if ch["status"] in ("FAIL", "NEEDS_DATA")]
    warnings = [ch["code"] for ch in checks if ch["status"] == "WARN"]
    return {"campaign_id": c.campaign_id, "status": status, "evaluated_at": now.isoformat(),
            "config_hash": config_hash(c), "blocking_reasons": reasons, "warnings": warnings, "checks": checks,
            "planned_split": {"treatment": n_t, "holdout": n_h}, "audience_as_of": aud["as_of"],
            "decided_by": "DETERMINISTIC_RULES"}


# ---------------------------------------------------------------------------------------------------- assignment
def assign(db: Session, settings, c: Campaign, assigned_at: datetime) -> dict:
    """Seeded hash split within each P1 segment. Existing assignments are never changed."""
    if db.scalar(select(func.count()).select_from(CampaignAssignment).where(
            CampaignAssignment.merchant_id == c.merchant_id, CampaignAssignment.campaign_id == c.campaign_id)):
        raise ValueError("Assignments already exist for this campaign and are immutable")
    aud = audience(db, settings, c)
    by_seg: dict[str, list[str]] = defaultdict(list)
    for key in aud["eligible"]:
        by_seg[aud["segment_of"].get(key, "UNKNOWN")].append(key)
    counts = {"TREATMENT": 0, "HOLDOUT": 0}
    for seg, keys in sorted(by_seg.items()):
        keys.sort(key=lambda k: hashlib.sha256(f"{c.assignment_seed}|{k}".encode()).hexdigest())
        n_h = round(len(keys) * c.holdout_percent / 100)
        for i, k in enumerate(keys):
            arm = "HOLDOUT" if i < n_h else "TREATMENT"
            db.add(CampaignAssignment(merchant_id=c.merchant_id, campaign_id=c.campaign_id, customer_key=k,
                                      arm=arm, assigned_at=assigned_at))
            counts[arm] += 1
    db.flush()
    return {"assigned_at": assigned_at.isoformat(), "audience_as_of": aud["as_of"], **counts,
            "by_segment": {s: len(k) for s, k in by_seg.items()}}


def assignments(db: Session, c: Campaign) -> dict[str, CampaignAssignment]:
    return {a.customer_key: a for a in db.scalars(select(CampaignAssignment).where(
        CampaignAssignment.merchant_id == c.merchant_id, CampaignAssignment.campaign_id == c.campaign_id))}


# ------------------------------------------------------------------------------------------------------ integrity
def integrity(db: Session, settings, c: Campaign, now: datetime | None = None) -> dict:
    now = now or utcnow()
    asg = assignments(db, c)
    checks: list[dict] = []
    arms = defaultdict(int)
    late = 0
    for a in asg.values():
        arms[a.arm] += 1
        if a.assigned_at > c.start_at:
            late += 1
    srm = stats.sample_ratio_mismatch(arms["TREATMENT"], arms["HOLDOUT"], c.holdout_percent / 100)
    frozen = (c.result or {}).get("assignment", {})
    count_ok = not frozen or (frozen.get("TREATMENT") == arms["TREATMENT"] and frozen.get("HOLDOUT") == arms["HOLDOUT"])
    astat = "FAIL" if (late or srm["mismatch"] or not count_ok or not asg) else "PASS"
    checks.append(_check("ASSIGNMENT_INTEGRITY", astat,
        "Assignments must exist before start, match the frozen counts and the planned split (sample-ratio test).",
        treatment=arms["TREATMENT"], holdout=arms["HOLDOUT"], assigned_after_start=late, srm=srm,
        matches_frozen_counts=count_ok))

    exps = list(db.scalars(select(CampaignExposure).where(CampaignExposure.campaign_id == c.campaign_id)))
    holdout_exposed = sum(1 for e in exps if asg.get(e.customer_key) and asg[e.customer_key].arm == "HOLDOUT")
    unassigned_exposed = sum(1 for e in exps if e.customer_key not in asg)
    delivered = [e for e in exps if e.delivery_status in ("DELIVERED", "SIMULATED_DELIVERED", "MERCHANT_MANUAL")]
    t_exposed = sum(1 for e in delivered if asg.get(e.customer_key) and asg[e.customer_key].arm == "TREATMENT")
    rate = t_exposed / arms["TREATMENT"] if arms["TREATMENT"] else 0
    estat = "FAIL" if holdout_exposed > 0.02 * max(arms["HOLDOUT"], 1) or unassigned_exposed else (
        "WARN" if c.status in ("RUNNING", "COMPLETED") and rate < 0.8 else "PASS")
    checks.append(_check("EXPOSURE_INTEGRITY", estat,
        "Holdout customers must never receive the offer; most treatment customers should be reached.",
        treatment_reached=t_exposed, treatment_reach_percent=round(rate * 100, 1), holdout_exposed=holdout_exposed,
        unassigned_exposed=unassigned_exposed, simulated=any(e.is_simulated for e in exps)))

    end = min(now, c.end_at)
    window = purchases(db, c.merchant_id, c.start_at, end) if end > c.start_at else []
    holdout_tagged = {p.customer_key for p in window if p.customer_key in asg and asg[p.customer_key].arm == "HOLDOUT"
                      and (p.campaign_id == c.campaign_id or p.arm == "TREATMENT")}
    cont = len(holdout_tagged) / arms["HOLDOUT"] if arms["HOLDOUT"] else 0
    checks.append(_check("CONTAMINATION", "FAIL" if cont > 0.05 else ("WARN" if holdout_tagged else "PASS"),
        "Holdout customers who redeemed the campaign offer contaminate the comparison.",
        holdout_customers_with_offer=len(holdout_tagged), contamination_percent=round(cont * 100, 2)))

    # Missing events: days in the window with no data although the baseline says purchases are normal.
    tz = merchant_tz(db, c.merchant_id)
    base = purchases(db, c.merchant_id, c.start_at - timedelta(days=c.baseline_days), c.start_at)
    base_daily = len(base) / c.baseline_days if c.baseline_days else 0
    per_day = defaultdict(int)
    for p in window:
        per_day[p.at.astimezone(tz).date()] += 1
    gap_days = []
    d, last = c.start_at.astimezone(tz).date(), (end - timedelta(microseconds=1)).astimezone(tz).date()
    while end > c.start_at and d <= last:
        # P(0 purchases | Poisson(base_daily)) < 0.1% => the day is almost certainly missing data.
        if per_day.get(d, 0) == 0 and base_daily >= 7:
            gap_days.append(d.isoformat())
        d += timedelta(days=1)
    no_invoice = sum(1 for p in window if not p.has_invoice)
    unverified = sum(1 for p in window if p.has_invoice and not p.payment_verified)
    mstat = "FAIL" if gap_days else ("WARN" if window and (no_invoice + unverified) / len(window) > 0.2 else "PASS")
    checks.append(_check("MISSING_EVENTS", mstat,
        "Days with zero purchases despite a busy baseline indicate a feed outage; purchases without invoices "
        "or without verified payments weaken product and payment evidence.",
        gap_days=gap_days, baseline_purchases_per_day=round(base_daily, 2), purchases_without_invoice=no_invoice,
        invoices_without_verified_payment=unverified))

    dup_payment = db.scalar(select(func.coalesce(func.sum(PaymentEvent.delivery_count - 1), 0)).where(
        PaymentEvent.merchant_id == c.merchant_id, PaymentEvent.received_at >= c.start_at)) or 0
    dup_provider = db.scalar(select(func.count()).select_from(ProviderEvent).where(
        ProviderEvent.merchant_id == c.merchant_id, ProviderEvent.processing_state == "DUPLICATE")) or 0
    checks.append(_check("DUPLICATE_EVENTS", "PASS",
        "Duplicate provider deliveries are absorbed by unique constraints and never double counted.",
        duplicate_payment_deliveries=int(dup_payment), duplicate_provider_events=int(dup_provider)))

    latest = max((p.at for p in window), default=None)
    if c.status == "COMPLETED" or now >= c.end_at:
        lag_h = (c.end_at - latest).total_seconds() / 3600 if latest else None
    else:
        lag_h = (now - latest).total_seconds() / 3600 if latest else None
    lstat = "PASS" if lag_h is not None and lag_h <= 48 else ("WARN" if lag_h is None and not window else "FAIL")
    if not window and now <= c.start_at:
        lstat = "PASS"
    checks.append(_check("DATA_LATENCY", lstat, "Latest data in the window must be within 48 hours of the reference time.",
        latest_purchase_at=latest.isoformat() if latest else None, lag_hours=round(lag_h, 1) if lag_h is not None else None))

    discounts = sum(p.discount_paise for p in window if p.customer_key in asg and asg[p.customer_key].arm == "TREATMENT")
    msg_cost = sum(e.cost_paise for e in exps)
    spend = discounts + msg_cost + c.fixed_cost_paise
    bstat = "PASS" if not c.budget_paise or spend <= 0.9 * c.budget_paise else (
        "WARN" if spend <= 1.2 * c.budget_paise else "FAIL")
    checks.append(_check("BUDGET", bstat, "Spend so far = discounts given to treatment + message cost + fixed cost.",
        spend_paise=spend, budget_paise=c.budget_paise, discounts_paise=discounts, message_cost_paise=msg_cost,
        utilisation_percent=round(spend / c.budget_paise * 100, 1) if c.budget_paise else None))

    failed = sum(1 for e in exps if e.delivery_status in ("FAILED", "SIMULATED_FAILED"))
    checks.append(_check("CHANNEL_DELIVERY", "WARN" if exps and failed / len(exps) > 0.1 else "PASS",
        "Share of failed deliveries.", attempted=len(exps), failed=failed,
        simulated=any(e.is_simulated for e in exps)))

    inel = 0
    if exps:
        exposed = {e.customer_key for e in exps}
        for cust in db.scalars(select(Customer).where(Customer.merchant_id == c.merchant_id,
                                                      Customer.customer_key.in_(list(exposed)))):
            if cust.opt_out_status == "OPTED_OUT" or cust.consent_status != "GRANTED":
                inel += 1
    checks.append(_check("CUSTOMER_ELIGIBILITY", "WARN" if inel else "PASS",
        "Exposed customers who are no longer contactable must be excluded from future sends.", now_ineligible=inel))

    st = {ch["status"] for ch in checks}
    overall = "BROKEN" if "FAIL" in st else ("WARNING" if "WARN" in st else "OK")
    return {"campaign_id": c.campaign_id, "status": overall, "evaluated_at": now.isoformat(),
            "failing_checks": [ch["code"] for ch in checks if ch["status"] == "FAIL"],
            "warning_checks": [ch["code"] for ch in checks if ch["status"] == "WARN"], "checks": checks}


# ----------------------------------------------------------------------------------------------------- economics
def _ci_scaled(ci: stats.DiffCI, k: float) -> dict:
    if math.isnan(ci.estimate):
        return {"estimate": None, "ci95_low": None, "ci95_high": None, "method": ci.method}
    return {"estimate": round(ci.estimate * k), "ci95_low": round(ci.low * k), "ci95_high": round(ci.high * k),
            "method": ci.method}


def evaluate(db: Session, settings, c: Campaign, now: datetime | None = None) -> dict:
    """Causal (treatment vs holdout) + economic evidence and the deterministic verdict."""
    now = now or utcnow()
    end = min(now, c.end_at)
    asg = assignments(db, c)
    min_n = min_per_arm(settings)
    integ = integrity(db, settings, c, now)
    window = purchases(db, c.merchant_id, c.start_at, end) if end > c.start_at else []
    skus = set(c.product_skus or [])

    per = {k: {"buy": 0, "net": 0, "cogs": 0, "cogs_ok": True, "units": 0, "disc": 0, "ret": 0, "gross": 0,
               "purchases": 0, "sku_units": defaultdict(int), "sku_contrib": defaultdict(int)} for k in asg}
    unmatched = {"purchases": 0, "net_revenue_paise": 0}
    unassigned_known = {"purchases": 0, "net_revenue_paise": 0}
    for p in window:
        if not p.customer_key:
            unmatched["purchases"] += 1
            unmatched["net_revenue_paise"] += p.net_revenue_paise
            continue
        if p.customer_key not in per:
            unassigned_known["purchases"] += 1
            unassigned_known["net_revenue_paise"] += p.net_revenue_paise
            continue
        r = per[p.customer_key]
        r["buy"] = 1
        r["purchases"] += 1
        r["net"] += p.net_revenue_paise
        r["disc"] += p.discount_paise
        r["ret"] += p.returns_paise
        r["gross"] += p.gross_paise
        if p.cogs_paise is None:
            r["cogs_ok"] = False
        else:
            r["cogs"] += p.cogs_paise
        for sku, u in p.units.items():
            r["sku_units"][sku] += u
            lc = p.line_cogs.get(sku)
            r["sku_contrib"][sku] += p.line_net.get(sku, 0) - (lc or 0)
            if not skus or sku in skus:
                r["units"] += u

    arm_keys = {"TREATMENT": [k for k, a in asg.items() if a.arm == "TREATMENT"],
                "HOLDOUT": [k for k, a in asg.items() if a.arm == "HOLDOUT"]}
    cogs_complete = all(per[k]["cogs_ok"] for k in asg if per[k]["purchases"])
    arms_out = {}
    for arm, keys in arm_keys.items():
        n = len(keys)
        buyers = sum(per[k]["buy"] for k in keys)
        net = sum(per[k]["net"] for k in keys)
        cogs = sum(per[k]["cogs"] for k in keys)
        lo, hi = stats.wilson_interval(buyers, n) if n else (None, None)
        arms_out[arm] = {
            "assigned_customers": n, "converted_customers": buyers,
            "conversion_rate": round(buyers / n, 4) if n else None,
            "conversion_ci95": [round(lo, 4), round(hi, 4)] if n else None,
            "purchases": sum(per[k]["purchases"] for k in keys),
            "gross_sales_paise": sum(per[k]["gross"] for k in keys),
            "discounts_paise": sum(per[k]["disc"] for k in keys),
            "returns_and_refunds_paise": sum(per[k]["ret"] for k in keys),
            "net_revenue_paise": net,
            "cogs_paise": cogs if cogs_complete else None,
            "contribution_paise": net - cogs if cogs_complete else None,
            "units": sum(per[k]["units"] for k in keys),
            "net_revenue_per_customer_paise": round(net / n) if n else None,
        }
    n_t, n_h = len(arm_keys["TREATMENT"]), len(arm_keys["HOLDOUT"])
    enough = n_t >= min_n and n_h >= min_n

    conv = stats.newcombe_diff(arms_out["TREATMENT"]["converted_customers"], n_t,
                               arms_out["HOLDOUT"]["converted_customers"], n_h) if n_t and n_h else None
    rev = stats.welch_mean_diff([per[k]["net"] for k in arm_keys["TREATMENT"]], [per[k]["net"] for k in arm_keys["HOLDOUT"]])
    units = stats.welch_mean_diff([per[k]["units"] for k in arm_keys["TREATMENT"]],
                                  [per[k]["units"] for k in arm_keys["HOLDOUT"]])
    contrib = stats.welch_mean_diff([per[k]["net"] - per[k]["cogs"] for k in arm_keys["TREATMENT"]],
                                    [per[k]["net"] - per[k]["cogs"] for k in arm_keys["HOLDOUT"]]) if cogs_complete else None
    exp_cost = db.scalar(select(func.coalesce(func.sum(CampaignExposure.cost_paise), 0)).where(
        CampaignExposure.campaign_id == c.campaign_id)) or 0
    campaign_cost = int(exp_cost) + c.fixed_cost_paise

    incremental = {
        "conversion_pp": conv.as_dict(scale=100, digits=2) if conv else None,
        "revenue_paise": _ci_scaled(rev, n_t),
        "units": {k: (round(v, 1) if isinstance(v, float) else v) for k, v in _ci_scaled(units, n_t).items()}
                 if not math.isnan(units.estimate) else None,
        "contribution_paise": _ci_scaled(contrib, n_t) if contrib else None,
    }
    if contrib and incremental["contribution_paise"]["estimate"] is not None:
        ic = incremental["contribution_paise"]
        net_c = {"estimate": ic["estimate"] - campaign_cost, "ci95_low": ic["ci95_low"] - campaign_cost,
                 "ci95_high": ic["ci95_high"] - campaign_cost}
        roi = round(net_c["estimate"] / campaign_cost, 3) if campaign_cost > 0 else None
    else:
        net_c, roi = None, None

    achieved_mde = None
    if n_t and n_h:
        p_h = arms_out["HOLDOUT"]["conversion_rate"] or 0
        achieved_mde = stats.mde_two_proportions(p_h, n_t, n_h)

    # Cohort view (segment frozen as of the day before start).
    tz = merchant_tz(db, c.merchant_id)
    feats = p1_features(db, settings.p1_project_dir, c.merchant_id, (c.start_at - timedelta(days=1)).astimezone(tz).date())
    seg_of = dict(zip(feats["customer_id"], feats["segment_key"])) if not feats.empty else {}
    cohorts: dict[str, dict] = defaultdict(lambda: {a: {"assigned": 0, "converted": 0, "net_revenue_paise": 0}
                                                     for a in ("TREATMENT", "HOLDOUT")})
    for k, a in asg.items():
        label = SEGMENT_TO_REPORT.get(seg_of.get(k, ""), "OTHER")
        cell = cohorts[label][a.arm]
        cell["assigned"] += 1
        cell["converted"] += per[k]["buy"]
        cell["net_revenue_paise"] += per[k]["net"]
    cohort_out = {}
    for label, cell in cohorts.items():
        for a in cell.values():
            a["conversion_rate"] = round(a["converted"] / a["assigned"], 4) if a["assigned"] else None
        t, hh = cell["TREATMENT"], cell["HOLDOUT"]
        diff = (round((t["conversion_rate"] - hh["conversion_rate"]) * 100, 2)
                if t["conversion_rate"] is not None and hh["conversion_rate"] is not None else None)
        cohort_out[label] = {**cell, "difference_pp": diff,
                             "evidence": "HOLDOUT_COMPARISON" if t["assigned"] >= min_n and hh["assigned"] >= min_n
                             else "TOO_FEW_FOR_COMPARISON"}

    products = _product_view(db, c, arm_keys, per, n_t, n_h, min_n, cogs_complete)
    decision = decide(c, integ, enough, cogs_complete, conv, incremental, net_c, achieved_mde)
    return {
        "campaign_id": c.campaign_id, "evaluated_at": now.isoformat(), "data_mode": c.data_mode,
        "window": {"start": c.start_at.isoformat(), "end": end.isoformat(), "complete": now >= c.end_at,
                   "measurement_days": round(measurement_days(c), 2)},
        "arms": arms_out, "min_customers_per_arm": min_n,
        "incremental": incremental,
        "campaign_cost_paise": campaign_cost,
        "campaign_cost_note": "Non-discount costs (messages + fixed). Discounts are already deducted inside net revenue.",
        "net_campaign_contribution_paise": net_c,
        "roi": roi,
        "contribution_available": cogs_complete,
        "contribution_note": None if cogs_complete else "Contribution unavailable — cost data missing",
        "achieved_mde_pp": round(achieved_mde * 100, 2) if achieved_mde else None,
        "cohorts": cohort_out,
        "unmatched": {**unmatched, "note": "Verified purchases with no customer identity. Excluded from customer-level causal claims."},
        "non_participants": {**unassigned_known, "note": "Known customers outside the experiment. Not part of the comparison."},
        "products": products,
        "integrity": integ,
        "decision": decision,
        "formulas": {
            "net_revenue": "gross sales (ex-tax) - discounts - max(line returns, refunds)",
            "contribution": "net revenue - COGS (only if COGS is known for every counted line)",
            "incremental_X": "(mean X per treatment customer - mean X per holdout customer) x treatment customers",
            "net_campaign_contribution": "incremental contribution - campaign cost (non-discount)",
            "roi": "net campaign contribution / campaign cost (only when campaign cost > 0)",
        },
    }


def _product_view(db, c, arm_keys, per, n_t, n_h, min_n, cogs_complete) -> list[dict]:
    skus = list(c.product_skus or [])
    if not skus:
        seen = set()
        for r in per.values():
            seen.update(r["sku_units"].keys())
        skus = sorted(seen)
    out = []
    base_start = c.start_at - timedelta(days=c.baseline_days)
    for sku in skus:
        tu = [per[k]["sku_units"].get(sku, 0) for k in arm_keys["TREATMENT"]]
        hu = [per[k]["sku_units"].get(sku, 0) for k in arm_keys["HOLDOUT"]]
        tc = [per[k]["sku_contrib"].get(sku, 0) for k in arm_keys["TREATMENT"]]
        hc = [per[k]["sku_contrib"].get(sku, 0) for k in arm_keys["HOLDOUT"]]
        du = stats.welch_mean_diff(tu, hu)
        dc = stats.welch_mean_diff(tc, hc)
        econ = product_unit_economics(db, c.merchant_id, sku)
        normal = sku_daily_units(db, c.merchant_id, sku, base_start, c.start_at)
        normal_rate = sum(normal.values()) / max(len(normal), 1)
        camp = sku_daily_units(db, c.merchant_id, sku, c.start_at, c.end_at, exclude_campaign=False)
        camp_rate = sum(camp.values()) / max(len(camp), 1)
        stock = latest_stock(db, c.merchant_id, sku)
        cover = round(stock / max(camp_rate, normal_rate), 1) if stock is not None and max(camp_rate, normal_rate) > 0 else None
        has_cogs = econ["unit_cogs_paise"] is not None and cogs_complete
        flags = []
        if cover is not None and cover < 7:
            flags.append("RESTOCK")
        if n_t < min_n or n_h < min_n or (sum(tu) + sum(hu)) == 0:
            rec = "INSUFFICIENT_DATA"
        elif not has_cogs:
            rec = "INSUFFICIENT_DATA"
            flags.append("COGS_MISSING")
        elif du.low > 0 and dc.low > 0:
            rec = "KEEP_PROMOTING"
        elif du.low > 0:
            rec = "TEST_DIFFERENT_OFFER"        # more units, but extra contribution not proven positive
            flags.append("UNITS_UP_CONTRIBUTION_UNPROVEN")
        elif du.low <= 0 and normal_rate > 0 and dc.estimate < 0:
            rec = "STOP_CAMPAIGN"
        elif du.low <= 0 and normal_rate > 0:
            rec = "NO_CAMPAIGN_NEEDED"
        else:
            rec = "INSUFFICIENT_DATA"
        out.append({
            "sku": sku, "product_name": econ["name"], "category": econ["category"],
            "normal_units_per_day": round(normal_rate, 3), "campaign_period_units_per_day": round(camp_rate, 3),
            "descriptive_change_percent": round((camp_rate - normal_rate) / normal_rate * 100, 1) if normal_rate else None,
            "descriptive_note": "Before/after movement is descriptive, not causal.",
            "incremental_units": _ci_scaled(du, n_t) if not math.isnan(du.estimate) else None,
            "incremental_contribution_paise": _ci_scaled(dc, n_t) if has_cogs and not math.isnan(dc.estimate) else None,
            "unit_price_paise": econ["unit_price_paise"], "unit_cogs_paise": econ["unit_cogs_paise"],
            "unit_margin_percent": econ["unit_margin_percent"], "stock_units": stock, "stock_cover_days": cover,
            "recommendation": rec, "flags": flags,
            "evidence": "HOLDOUT_COMPARISON" if n_t >= min_n and n_h >= min_n else "DESCRIPTIVE_ONLY"})
    return out


def decide(c: Campaign, integ: dict, enough: bool, cogs_complete: bool, conv: stats.DiffCI | None,
           incremental: dict, net_c: dict | None, achieved_mde: float | None) -> dict:
    """Deterministic verdict. Order matters: integrity and evidence gates come before economics."""
    reasons: list[str] = []
    target = c.min_detectable_effect_pp / 100
    if integ["status"] == "BROKEN":
        reasons = ["DATA_INTEGRITY_FAILURE"] + integ["failing_checks"]
        verdict, action = "INCONCLUSIVE", "Fix the data or experiment problem, then re-run the campaign test."
    elif not enough:
        reasons = ["INSUFFICIENT_SAMPLE"]
        verdict, action = "INCONCLUSIVE", "Run again with a larger audience so both groups meet the minimum size."
    elif not cogs_complete:
        reasons = ["CONTRIBUTION_UNAVAILABLE_COGS_MISSING"]
        if conv and conv.low > 0:
            reasons.append("CONVERSION_LIFT_DETECTED")
        verdict, action = "INCONCLUSIVE", "Add product cost (COGS) to invoices so contribution can be measured."
    else:
        sig = conv is not None and conv.low > 0
        units_sig = incremental.get("units") and (incremental["units"].get("ci95_low") or 0) > 0
        if net_c["ci95_low"] > 0:
            reasons = ["INCREMENTAL_CONTRIBUTION_EXCEEDS_COST"] + (["CONVERSION_LIFT_DETECTED"] if sig else [])
            verdict, action = "KEEP", "Keep the campaign. Re-test periodically with a holdout."
        elif (sig or units_sig) and net_c["estimate"] <= 0:
            reasons = ["LIFT_DETECTED_BUT_UNPROFITABLE", "NET_CONTRIBUTION_NEGATIVE"]
            verdict, action = "CHANGE", "Customers respond, but the offer costs more than it earns. Reduce the discount or cost."
        elif sig or units_sig:
            reasons = ["LIFT_DETECTED", "NET_CONTRIBUTION_UNCERTAIN"]
            verdict, action = "INCONCLUSIVE", "Promising. Repeat with a bigger audience to confirm it pays."
        elif net_c["estimate"] < 0:
            reasons = ["NO_DETECTABLE_LIFT", "NET_CONTRIBUTION_NEGATIVE"]
            verdict, action = "STOP", "Stop: no measurable extra customers and the campaign cost was not recovered."
        else:
            reasons = ["NO_DETECTABLE_LIFT"]
            verdict, action = "INCONCLUSIVE", "No clear effect. Test a different offer or audience."
    if integ["status"] == "BROKEN":
        grade = "F"
    elif not enough or not cogs_complete or (achieved_mde and achieved_mde > 2 * target):
        grade = "C"
    elif integ["status"] == "WARNING" or (achieved_mde and achieved_mde > target):
        grade = "B"
    else:
        grade = "A"
    return {"verdict": verdict, "reason_codes": reasons, "validity_grade": grade, "next_action": action,
            "decided_by": "DETERMINISTIC_RULES", "rule_version": "pulse.assurance.decision.1.0.0"}
