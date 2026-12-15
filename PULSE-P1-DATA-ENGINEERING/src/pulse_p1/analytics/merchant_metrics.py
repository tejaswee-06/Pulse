"""Merchant-level metrics and daily / weekly / monthly summaries.

Aggregation conventions (consistent everywhere):
* Purchase-based values (gross, refunds, reversals, net) are attributed to the ORIGINAL PURCHASE DATE.
* Failed payments are counted on the attempt date.
* Customer counts are DISTINCT customers with >=1 qualifying purchase in the period.
* Averages are integer paise rounded half-up; nulls where the denominator is 0.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import pandas as pd

from ..utils import rate, round_half_up_div
from .time_windows import calendar_months, rolling_periods


def _avg(n: int, d: int) -> int | None:
    return None if d == 0 else int(round_half_up_div(n, d))


def merchant_core_metrics(mid: str, customers: pd.DataFrame, clean: pd.DataFrame, ledger: pd.DataFrame,
                          features: pd.DataFrame, eligibility: pd.DataFrame, segments: pd.DataFrame,
                          analysis_date: date, cfg: dict) -> dict[str, Any]:
    c = customers[customers["merchant_id"] == mid]
    t = clean[clean["merchant_id"] == mid]
    led = ledger[ledger["merchant_id"] == mid]
    q = led[led["is_qualifying"]]
    f = features[features["merchant_id"] == mid]
    el = eligibility[eligibility["merchant_id"] == mid]
    aw = int(cfg["windows"]["active_window_days"])
    active = q[q["purchase_date"] >= analysis_date - timedelta(days=aw - 1)]["customer_id"].nunique()

    attempts = t[t["transaction_type"] == "PURCHASE"]
    failed = int((attempts["transaction_status"] == "FAILED").sum())
    gross, refunds, reversals = int(led["gross_paise"].sum()), int(led["refunded_paise"].sum()), int(led["reversed_paise"].sum())
    net = gross - refunds - reversals
    n_succ, n_q = len(led), len(q)
    with_q = q["customer_id"].nunique()
    repeat_c = int((f["repeat_status"] == "REPEAT").sum())
    one_time_c = int((f["repeat_status"] == "ONE_TIME").sum())

    customer_counts = {
        "total_registered_customers": int(len(c)),
        "customers_with_successful_purchase": int(led["customer_id"].nunique()),
        "customers_with_qualifying_purchase": int(with_q),
        f"active_customers_last_{aw}d": int(active),
        "repeat_customers_history": repeat_c,
        "one_time_customers_history": one_time_c,
        "customers_without_purchase_history": int((f["repeat_status"] == "NO_PURCHASE").sum()),
        "eligible_customers": int((el["eligibility_status"] == "ELIGIBLE").sum()),
        "ineligible_customers": int((el["eligibility_status"] != "ELIGIBLE").sum()),
    }
    excl = {}
    for codes in el.loc[el["eligibility_status"] != "ELIGIBLE", "eligibility_reason_codes"]:
        for code in codes.split(";"):
            excl[code] = excl.get(code, 0) + 1

    txn_metrics = {
        "total_transaction_records": int(len(t)),
        "payment_attempts": int(len(attempts)),
        "successful_purchases": int(n_succ),
        "qualifying_purchases": int(n_q),
        "failed_payments": failed,
        "refund_records": int((t["transaction_type"] == "REFUND").sum()),
        "reversal_records": int((t["transaction_type"] == "REVERSAL").sum()),
        "gross_transaction_value_paise": gross,
        "refund_value_paise": refunds,
        "reversal_value_paise": reversals,
        "net_transaction_value_paise": net,
        "average_transaction_value_paise": _avg(gross, n_succ),
        "average_net_value_per_qualifying_purchase_paise": _avg(net, n_q),
        "average_purchases_per_customer": None if with_q == 0 else round(n_q / with_q, 3),
        "payment_failure_rate": rate(failed, len(attempts)),
        "refund_value_share_of_gross": rate(refunds, gross),
        "lifetime_repeat_customer_share": rate(repeat_c, with_q),
        "late_arriving_records": int(t["is_late_arrival"].sum()),
    }
    seg = segments[segments["merchant_id"] == mid]["segment_key"].value_counts()
    trend = f["activity_trend"].value_counts()
    retention = {
        "segment_mix": {k: int(v) for k, v in seg.sort_index().items()},
        "lapsed_share_of_purchasers": rate(int(seg.get("LAPSED", 0)), int(with_q)),
        "customer_activity_trend_mix": {k: int(v) for k, v in trend.sort_index().items()},
        "declining_vs_increasing_customers": {"DECLINING": int(trend.get("DECLINING", 0)),
                                              "INCREASING": int(trend.get("INCREASING", 0))},
    }
    return {"customer_counts": customer_counts, "eligibility_exclusions": dict(sorted(excl.items())),
            "transaction_metrics": txn_metrics, "retention_indicators": retention}


def _period_table(clean: pd.DataFrame, ledger: pd.DataFrame, key: pd.Series, key_fail: pd.Series,
                  new_first: pd.Series) -> pd.DataFrame:
    led = ledger.assign(_k=key)
    q = led[led["is_qualifying"]]
    g = led.groupby(["merchant_id", "_k"])
    out = pd.DataFrame({
        "successful_purchases": g.size(),
        "gross_paise": g["gross_paise"].sum(),
        "refund_paise": g["refunded_paise"].sum(),
        "reversal_paise": g["reversed_paise"].sum(),
        "net_paise": g["net_paise"].sum(),
    })
    gq = q.groupby(["merchant_id", "_k"])
    out["qualifying_purchases"] = gq.size()
    out["active_customers"] = gq["customer_id"].nunique()
    fail = clean[(clean["transaction_type"] == "PURCHASE") & (clean["transaction_status"] == "FAILED")].assign(_k=key_fail)
    out["failed_payments"] = fail.groupby(["merchant_id", "_k"]).size()
    out["new_customers_first_purchase"] = new_first
    out = out.fillna(0)
    for col in out.columns:
        out[col] = out[col].astype("int64")
    out["average_transaction_value_paise"] = [
        _avg(gv, n) for gv, n in zip(out["gross_paise"], out["successful_purchases"])]
    return out.reset_index().rename(columns={"_k": "period"})


def period_summaries(clean: pd.DataFrame, ledger: pd.DataFrame, customers: pd.DataFrame, history_start: date,
                     history_days: int, period_days: int) -> dict[str, pd.DataFrame]:
    history_end = history_start + timedelta(days=history_days - 1)
    pdate = pd.to_datetime(ledger["purchase_date"])
    fdate_all = pd.to_datetime(clean["transaction_date"])
    q = ledger[ledger["is_qualifying"]]
    created = pd.to_datetime(customers.set_index("customer_id")["customer_created_at"], utc=True) \
        .dt.tz_convert("Asia/Kolkata").dt.date
    first = q.groupby(["merchant_id", "customer_id"])["purchase_date"].min().reset_index()
    first = first[first["customer_id"].map(created).map(lambda d: isinstance(d, date) and d >= history_start)]
    fdate = pd.to_datetime(first["purchase_date"])

    def new_counts(keys: pd.Series) -> pd.Series:
        return first.assign(_k=keys.to_numpy()).groupby(["merchant_id", "_k"]).size()

    out = {}
    # daily
    dk, dfk = pdate.dt.date, fdate_all.dt.date
    daily = _period_table(clean, ledger, dk, dfk, new_counts(fdate.dt.date))
    daily["is_complete"] = True
    out["daily"] = daily
    # weekly (ISO weeks starting Monday)
    wk = (pdate - pd.to_timedelta(pdate.dt.weekday, unit="D")).dt.date
    wfk = (fdate_all - pd.to_timedelta(fdate_all.dt.weekday, unit="D")).dt.date
    nwk = (fdate - pd.to_timedelta(fdate.dt.weekday, unit="D")).dt.date
    weekly = _period_table(clean, ledger, wk, wfk, new_counts(nwk))
    weekly["is_complete"] = weekly["period"].map(lambda s: s >= history_start and s + timedelta(days=6) <= history_end)
    out["weekly"] = weekly.rename(columns={"period": "week_start"})
    # calendar monthly
    mk, mfk, nmk = pdate.dt.strftime("%Y-%m"), fdate_all.dt.strftime("%Y-%m"), fdate.dt.strftime("%Y-%m")
    monthly = _period_table(clean, ledger, mk, mfk, new_counts(nmk))
    comp = {w.label: (ok, w.start, w.end) for w, ok in calendar_months(history_start, history_end)}
    monthly["is_complete"] = monthly["period"].map(lambda p: comp.get(p, (False,))[0])
    monthly["days_covered"] = monthly["period"].map(lambda p: (comp[p][2] - comp[p][1]).days + 1 if p in comp else 0)
    out["monthly"] = monthly.rename(columns={"period": "month"})
    # rolling 30-day periods (six complete periods cover 180 days)
    periods = rolling_periods(history_start, history_days, period_days)

    def pkey(d: pd.Series) -> pd.Series:
        dd = d.dt.date
        lab = pd.Series(None, index=d.index, dtype=object)
        for w in periods:
            lab[(dd >= w.start) & (dd <= w.end)] = w.label
        return lab
    rolling = _period_table(clean, ledger, pkey(pdate), pkey(fdate_all), new_counts(pkey(fdate)))
    meta = {w.label: w for w in periods}
    rolling["start_date"] = rolling["period"].map(lambda p: meta[p].start)
    rolling["end_date"] = rolling["period"].map(lambda p: meta[p].end)
    rolling["is_complete"] = rolling["period"].map(lambda p: meta[p].days == period_days)
    out["rolling_30d"] = rolling
    return out
