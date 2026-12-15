"""RFM (recency, frequency, monetary) at customer level and merchant summaries.

Customer level (one row per customer, as of analysis_date):
  recency_days      = analysis_date - last qualifying purchase date (null if none)
  frequency_90d     = qualifying purchases in (analysis_date-90, analysis_date]
  monetary_gross/net= sum of gross / net paise over the same 90 days
Scores are within-merchant quintiles (1..5) over customers with >=1 qualifying purchase.
Customers with no qualifying purchase get null scores (not 1) so they are never mistaken for
low-value buyers.
"""
from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd


def _quintile(values: pd.Series, q: int, higher_is_better: bool = True) -> pd.Series:
    """Deterministic quantile score 1..q. Ties share an average rank."""
    if values.empty:
        return pd.Series(dtype="Int64")
    v = values if higher_is_better else -values
    pct = v.rank(method="average", pct=True)
    return np.ceil(pct * q).clip(1, q).astype("Int64")


def compute_rfm(ledger: pd.DataFrame, customers: pd.DataFrame, analysis_date: date, lookback_days: int,
                quantiles: int = 5) -> pd.DataFrame:
    q = ledger[ledger["is_qualifying"]]
    start = analysis_date - timedelta(days=lookback_days - 1)
    win = q[(q["purchase_date"] >= start) & (q["purchase_date"] <= analysis_date)]
    succ_win = ledger[(ledger["purchase_date"] >= start) & (ledger["purchase_date"] <= analysis_date)]
    last = q.groupby("customer_id")["purchase_date"].max()
    base = customers[["customer_id", "merchant_id"]].copy()
    base["last_purchase_date"] = base["customer_id"].map(last)
    base["recency_days"] = base["last_purchase_date"].map(
        lambda d: (analysis_date - d).days if isinstance(d, date) else None).astype("Int64")
    base["frequency_90d"] = base["customer_id"].map(win.groupby("customer_id").size()).fillna(0).astype("int64")
    base["monetary_gross_90d_paise"] = base["customer_id"].map(succ_win.groupby("customer_id")["gross_paise"].sum()) \
        .fillna(0).astype("int64")
    base["monetary_net_90d_paise"] = base["customer_id"].map(succ_win.groupby("customer_id")["net_paise"].sum()) \
        .fillna(0).clip(lower=0).astype("int64")
    for col in ("r_score", "f_score", "m_score"):
        base[col] = pd.array([pd.NA] * len(base), dtype="Int64")
    has = base["recency_days"].notna()
    for mid, idx in base[has].groupby("merchant_id").groups.items():
        sub = base.loc[idx]
        base.loc[idx, "r_score"] = _quintile(sub["recency_days"].astype(float), quantiles, higher_is_better=False)
        base.loc[idx, "f_score"] = _quintile(sub["frequency_90d"].astype(float), quantiles)
        base.loc[idx, "m_score"] = _quintile(sub["monetary_net_90d_paise"].astype(float), quantiles)
    base["rfm_code"] = [None if pd.isna(r) else f"{int(r)}{int(f)}{int(m)}"
                        for r, f, m in zip(base["r_score"], base["f_score"], base["m_score"])]
    return base


def rfm_merchant_summary(rfm: pd.DataFrame) -> dict[str, dict]:
    out = {}
    for mid, g in rfm.groupby("merchant_id"):
        s = g[g["recency_days"].notna()]
        out[mid] = {
            "customers_scored": int(len(s)),
            "customers_without_purchase_history": int(len(g) - len(s)),
            "median_recency_days": None if s.empty else float(s["recency_days"].astype(float).median()),
            "mean_frequency_90d": None if s.empty else round(float(s["frequency_90d"].mean()), 3),
            "mean_monetary_net_90d_paise": None if s.empty else int(round(s["monetary_net_90d_paise"].mean())),
            "r_score_distribution": {int(k): int(v) for k, v in s["r_score"].value_counts().sort_index().items()},
            "f_score_distribution": {int(k): int(v) for k, v in s["f_score"].value_counts().sort_index().items()},
            "m_score_distribution": {int(k): int(v) for k, v in s["m_score"].value_counts().sort_index().items()},
        }
    return out
