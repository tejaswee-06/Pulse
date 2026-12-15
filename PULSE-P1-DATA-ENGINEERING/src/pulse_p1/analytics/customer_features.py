"""Customer feature engineering (formulas in schemas/feature.py FEATURE_SPECS)."""
from __future__ import annotations

from datetime import date, datetime, timedelta

import pandas as pd

from ..schemas.feature import FEATURE_VERSION
from ..utils import round_half_up_div
from .rfm import compute_rfm


def _count_in(q: pd.DataFrame, start: date, end: date) -> pd.Series:
    w = q[(q["purchase_date"] >= start) & (q["purchase_date"] <= end)]
    return w.groupby("customer_id").size()


def activity_trend(c: pd.Series, p: pd.Series, min_total: int, threshold: float) -> pd.Series:
    out = pd.Series("STABLE", index=c.index, dtype=object)
    total = c + p
    rel = (c - p) / p.where(p > 0)
    out[rel <= -threshold] = "DECLINING"
    out[rel >= threshold] = "INCREASING"
    out[(p == 0) & (c > 0)] = "NEW_ACTIVITY"
    out[total < min_total] = "INSUFFICIENT_DATA"
    out[total == 0] = "INACTIVE"
    return out


def compute_customer_features(ledger: pd.DataFrame, clean_txn: pd.DataFrame, customers: pd.DataFrame,
                              issues: pd.DataFrame, analysis_date: date, cfg: dict,
                              calculation_ts: datetime) -> pd.DataFrame:
    win = cfg["windows"]
    q = ledger[ledger["is_qualifying"]]
    f = compute_rfm(ledger, customers, analysis_date, int(win["rfm_lookback_days"]), int(cfg["rfm"]["quantiles"]))
    cid = f["customer_id"]

    f["first_purchase_date"] = cid.map(q.groupby("customer_id")["purchase_date"].min())
    f["tenure_days"] = f["first_purchase_date"].map(
        lambda d: (analysis_date - d).days if isinstance(d, date) and pd.notna(d) else None).astype("Int64")
    created = customers.set_index("customer_id")["customer_created_at"]
    created_date = pd.to_datetime(created, utc=True).dt.tz_convert("Asia/Kolkata").dt.date
    f["account_age_days"] = cid.map(created_date).map(
        lambda d: (analysis_date - d).days if isinstance(d, date) and pd.notna(d) else None).astype("Int64")

    f["total_successful_txn_count"] = cid.map(ledger.groupby("customer_id").size()).fillna(0).astype("int64")
    f["qualifying_purchase_count"] = cid.map(q.groupby("customer_id").size()).fillna(0).astype("int64")
    f["repeat_purchase_count"] = (f["qualifying_purchase_count"] - 1).clip(lower=0).astype("int64")
    f["repeat_status"] = "NO_PURCHASE"
    f.loc[f["qualifying_purchase_count"] == 1, "repeat_status"] = "ONE_TIME"
    f.loc[f["qualifying_purchase_count"] >= 2, "repeat_status"] = "REPEAT"
    failed = clean_txn[(clean_txn["transaction_type"] == "PURCHASE") & (clean_txn["transaction_status"] == "FAILED")]
    f["failed_payment_count"] = cid.map(failed.groupby("customer_id").size()).fillna(0).astype("int64")

    g = ledger.groupby("customer_id")
    f["total_gross_paise"] = cid.map(g["gross_paise"].sum()).fillna(0).astype("int64")
    f["refund_paise"] = cid.map(g["refunded_paise"].sum()).fillna(0).astype("int64")
    f["reversal_paise"] = cid.map(g["reversed_paise"].sum()).fillna(0).astype("int64")
    f["net_purchase_paise"] = (f["total_gross_paise"] - f["refund_paise"] - f["reversal_paise"]).astype("int64")
    atv = pd.array([pd.NA] * len(f), dtype="Int64")
    has = f["total_successful_txn_count"] > 0
    atv[has.to_numpy()] = round_half_up_div(f.loc[has, "total_gross_paise"], f.loc[has, "total_successful_txn_count"])
    f["avg_transaction_value_paise"] = atv

    a = analysis_date
    f["purchases_last_30d"] = cid.map(_count_in(q, a - timedelta(days=29), a)).fillna(0).astype("int64")
    f["purchases_last_60d"] = cid.map(_count_in(q, a - timedelta(days=59), a)).fillna(0).astype("int64")
    tw = int(cfg["activity_trend"]["window_days"])
    f["purchases_current_28d"] = cid.map(_count_in(q, a - timedelta(days=tw - 1), a)).fillna(0).astype("int64")
    f["purchases_previous_28d"] = cid.map(_count_in(q, a - timedelta(days=2 * tw - 1), a - timedelta(days=tw))) \
        .fillna(0).astype("int64")
    f["purchase_frequency_per_30d"] = (f["frequency_90d"] / 3.0).round(4)
    f["activity_trend"] = activity_trend(f["purchases_current_28d"], f["purchases_previous_28d"],
                                         int(cfg["activity_trend"]["min_purchases_for_trend"]),
                                         float(cfg["activity_trend"]["relative_change_threshold"]))

    # data-quality indicators per customer
    ti = issues[issues["entity"] == "transaction"]
    excl = ti[ti["severity"] == "ERROR"].drop_duplicates(["raw_row_number"])
    warn = ti[ti["severity"] == "WARNING"].drop_duplicates(["raw_row_number"])
    warn = warn[~warn["raw_row_number"].isin(excl["raw_row_number"])]
    # attribute by customer id recorded on the raw row
    raw_cust = clean_txn.set_index("raw_row_number")["customer_id"]
    f["dq_warning_txn_count"] = cid.map(warn["raw_row_number"].map(raw_cust).value_counts()).fillna(0).astype("int64")
    f["dq_excluded_txn_count"] = 0
    cm = customers.set_index("customer_id")
    f["consent_status"] = cid.map(cm["consent_status"])
    f["opt_out_status"] = cid.map(cm["opt_out_status"])
    f["customer_status"] = cid.map(cm["customer_status"])
    f["customer_dq_flag"] = cid.map(cm["customer_dq_flag"])
    f["analysis_date"] = analysis_date
    f["feature_version"] = FEATURE_VERSION
    f["calculation_timestamp"] = calculation_ts
    return f


def attach_excluded_counts(features: pd.DataFrame, quarantine: pd.DataFrame) -> pd.DataFrame:
    """Count quarantined raw rows per (raw) customer_id — only ids that exist in the feature table."""
    cnt = quarantine.groupby("customer_id").size()
    features = features.copy()
    features["dq_excluded_txn_count"] = features["customer_id"].map(cnt).fillna(0).astype("int64")
    return features
