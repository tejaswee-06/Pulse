"""Explainable repeat-purchase analytics with traceable evidence.

Definitions (see docs/metric_definitions.md)
-------------------------------------------
Qualifying purchase  : valid PURCHASE with status SUCCESS, not reversed, net value > 0 after refunds.
Window W             : L consecutive merchant-local days, inclusive.
Base window B        : the L days immediately before W.
Denominator          : distinct customers with >=1 qualifying purchase in B (the base cohort).
Numerator            : base-cohort customers with >=1 qualifying purchase in W (repeat customers).
Repeat-purchase rate : numerator / denominator.
Previous-period rate : same calculation one window earlier (W-1 with base W-2).
Change               : current - previous in percentage points; relative change = change / previous.

Secondary (descriptive) metric — within-window repeat rate: among customers active in W, share with
>=2 qualifying purchases in W.

Insufficient data: if B starts before the history (INCOMPLETE_WINDOW) or the denominator is below
``min_denominator_for_rate`` (INSUFFICIENT_DATA), the rate is null — never reported as 0.
"""
from __future__ import annotations

from datetime import date
from typing import Any

import pandas as pd

from ..utils import rate, stable_id
from .time_windows import Window, preceding, rolling_periods, trailing_window

METRIC = "repeat_purchase_rate"


def _status(complete: bool, denom: int, min_den: int) -> str:
    if not complete:
        return "INCOMPLETE_WINDOW"
    if denom < min_den:
        return "INSUFFICIENT_DATA"
    return "OK"


def measure_window(q: pd.DataFrame, w: Window, merchant_id: str, history_start: date, history_end: date,
                   eligible: set[str], new_customers: set[str], first_purchase: pd.Series, min_den: int,
                   rule_version: str, snapshot: str) -> tuple[dict[str, Any], pd.DataFrame]:
    """``q`` = qualifying purchases of one merchant (purchase_date as datetime.date)."""
    b = preceding(w)
    in_b, in_w = q[b.contains(q["purchase_date"])], q[w.contains(q["purchase_date"])]
    b_ids = in_b.groupby("customer_id")["transaction_id"].agg(lambda s: ";".join(s))
    w_ids = in_w.groupby("customer_id")["transaction_id"].agg(lambda s: ";".join(s))
    b_cnt, w_cnt = in_b.groupby("customer_id").size(), in_w.groupby("customer_id").size()
    base = set(b_cnt.index)
    active = set(w_cnt.index)
    repeat = base & active
    complete = b.start >= history_start and w.end <= history_end
    w_complete = w.start >= history_start and w.end <= history_end
    den, num = len(base), len(repeat)
    st = _status(complete, den, min_den)
    multi = int((w_cnt >= 2).sum())
    ww_st = _status(w_complete, len(active), min_den)

    new_measurable = w.start >= history_start
    new_cnt = None
    if new_measurable:
        fp = first_purchase.reindex(list(active))
        new_cnt = int(sum(1 for c, d in fp.items() if c in new_customers and d is not None and w.start <= d <= w.end))

    eid = stable_id("EVD", merchant_id, METRIC, w.start, w.end, rule_version, snapshot[:16])
    record = {
        "window_label": w.label, "days": w.days,
        "base_start_date": b.start, "base_end_date": b.end, "start_date": w.start, "end_date": w.end,
        "is_complete": complete,
        "numerator": num, "denominator": den,
        "rate": rate(num, den) if st == "OK" else None, "status": st,
        "non_repeat_count": den - num,
        "active_customers_in_window": len(active),
        "one_time_customers_in_window": int((w_cnt == 1).sum()),
        "multi_purchase_customers_in_window": multi,
        "within_window_repeat_rate": rate(multi, len(active)) if ww_st == "OK" else None,
        "within_window_status": ww_st,
        "new_customer_count": new_cnt, "new_customer_measurable": new_measurable,
        "campaign_eligible_in_denominator": len(base & eligible),
        "evidence_id": eid,
    }
    people = sorted(base | active)
    ev = pd.DataFrame({
        "evidence_id": eid, "merchant_id": merchant_id, "metric": METRIC, "window_label": w.label,
        "base_start_date": b.start, "base_end_date": b.end, "window_start_date": w.start, "window_end_date": w.end,
        "customer_id": people,
        "in_denominator": [c in base for c in people],
        "in_numerator": [c in repeat for c in people],
        "base_purchase_count": [int(b_cnt.get(c, 0)) for c in people],
        "window_purchase_count": [int(w_cnt.get(c, 0)) for c in people],
        "base_purchase_ids": [b_ids.get(c, "") for c in people],
        "window_purchase_ids": [w_ids.get(c, "") for c in people],
        "campaign_eligible": [c in eligible for c in people],
    })
    return record, ev


def compare(prev: dict[str, Any], cur: dict[str, Any]) -> dict[str, Any]:
    ok = prev["status"] == "OK" and cur["status"] == "OK"
    abs_pp = round((cur["rate"] - prev["rate"]) * 100, 2) if ok else None
    rel = round((cur["rate"] - prev["rate"]) / prev["rate"] * 100, 2) if ok and prev["rate"] else None
    if ok:
        note = "Both windows complete with sufficient denominators."
    else:
        bad = [f"{n}={r['status']}" for n, r in (("previous", prev), ("current", cur)) if r["status"] != "OK"]
        note = "Not comparable: " + ", ".join(bad) + ". Change not reported."
    return {"window_days": cur["days"], "previous": prev, "current": cur, "absolute_change_pp": abs_pp,
            "relative_change_pct": rel, "comparison_status": "COMPARABLE" if ok else "NOT_COMPARABLE",
            "comparison_note": note}


def repeat_purchase_for_merchant(ledger: pd.DataFrame, customers: pd.DataFrame, merchant_id: str,
                                 analysis_date: date, history_start: date, history_days: int, cfg: dict,
                                 eligible: set[str], rule_version: str, snapshot: str) -> tuple[dict, pd.DataFrame]:
    q = ledger[(ledger["merchant_id"] == merchant_id) & ledger["is_qualifying"]]
    history_end = analysis_date
    cm = customers[customers["merchant_id"] == merchant_id]
    created = pd.to_datetime(cm["customer_created_at"], utc=True).dt.tz_convert("Asia/Kolkata").dt.date
    hs = history_start
    new_customers = set(cm.loc[created.map(lambda d: d is not None and not pd.isna(d) and d >= hs), "customer_id"])
    first_purchase = q.groupby("customer_id")["purchase_date"].min()
    min_den = int(cfg["repeat_purchase"]["min_denominator_for_rate"])
    args = dict(merchant_id=merchant_id, history_start=history_start, history_end=history_end, eligible=eligible,
                new_customers=new_customers, first_purchase=first_purchase, min_den=min_den,
                rule_version=rule_version, snapshot=snapshot)
    evid, comps = [], []
    for L in cfg["windows"]["comparison_days"]:
        cur, ev1 = measure_window(q, trailing_window(analysis_date, L, 0, f"current_{L}d"), **args)
        prev, ev2 = measure_window(q, trailing_window(analysis_date, L, 1, f"previous_{L}d"), **args)
        comps.append(compare(prev, cur))
        evid += [ev1, ev2]
    trend = []
    for p in rolling_periods(history_start, history_days, int(cfg["windows"]["monthly_period_days"])):
        rec, ev = measure_window(q, p, **args)
        trend.append(rec)
        evid.append(ev)
    primary_days = int(cfg["windows"]["primary_signal_days"])
    primary = next(c for c in comps if c["window_days"] == primary_days)
    evidence = pd.concat(evid, ignore_index=True).drop_duplicates(["evidence_id", "customer_id"])
    return {"primary_window_days": primary_days, "primary": primary, "comparisons": comps,
            "monthly_trend": trend}, evidence
