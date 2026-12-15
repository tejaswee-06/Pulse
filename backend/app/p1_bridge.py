"""Bridge to the existing P1 package. P1 logic is reused, never copied.

* Segment rules  -> ``pulse_p1.segmentation.segment_rules.build_rules`` (same REGULAR / OCCASIONAL / LAPSED rules)
* Eligibility    -> ``pulse_p1.segmentation.eligibility.compute_eligibility``
* Config         -> ``config/analytics_config.yaml`` (thresholds stay configurable in ONE place)
"""
from __future__ import annotations

import sys
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

import pandas as pd
import yaml


def ensure_p1_importable(p1_dir: Path) -> None:
    src = str(Path(p1_dir) / "src")
    if src not in sys.path:
        sys.path.insert(0, src)


@lru_cache(maxsize=4)
def load_analytics_config(p1_dir: str) -> dict[str, Any]:
    ensure_p1_importable(Path(p1_dir))
    with open(Path(p1_dir) / "config" / "analytics_config.yaml", "r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def classify_segment(p1_dir: Path, merchant_id: str, purchase_dates: list[date], as_of: date) -> dict[str, Any]:
    """Apply P1's ordered segment rules to one customer's qualifying purchase dates (merchant-local dates)."""
    ensure_p1_importable(p1_dir)
    from pulse_p1.segmentation.segment_rules import SEGMENT_RULE_VERSION, build_rules, segment_id

    cfg = load_analytics_config(str(p1_dir))
    lookback = int(cfg["segments"]["lookback_days"])
    dates = [d for d in purchase_dates if d <= as_of]
    recency = (as_of - max(dates)).days if dates else None
    start = as_of - timedelta(days=lookback - 1)
    freq = sum(1 for d in dates if start <= d <= as_of)
    row = pd.DataFrame({"recency_days": pd.array([recency], dtype="Int64"), "frequency_90d": [freq]})
    for rule in build_rules(cfg["segments"], merchant_id):
        if bool(rule.predicate(row).iloc[0]):
            return {"segment_key": rule.key, "segment_id": segment_id(merchant_id, rule.key),
                    "recency_days": recency, "frequency_90d": freq, "rule_version": SEGMENT_RULE_VERSION}
    raise RuntimeError("no P1 segment rule matched")  # unreachable: NO_PURCHASE_HISTORY/OCCASIONAL are exhaustive


def eligibility_for(p1_dir: Path, *, merchant_id: str, customer_key: str, consent_status: str, opt_out_status: str,
                    customer_status: str, customer_dq_flag: str | None) -> dict[str, str]:
    ensure_p1_importable(p1_dir)
    from pulse_p1.segmentation.eligibility import compute_eligibility

    df = pd.DataFrame([{"customer_id": customer_key, "merchant_id": merchant_id, "consent_status": consent_status,
                        "opt_out_status": opt_out_status, "customer_status": customer_status,
                        "customer_dq_flag": customer_dq_flag or "OK"}])
    r = compute_eligibility(df).iloc[0]
    return {"eligibility_status": r["eligibility_status"], "eligibility_reason_codes": r["eligibility_reason_codes"]}


def p1_feature_pack(p1_dir: Path, merchant_id: str, ledger_rows: list[dict], customer_rows: list[dict],
                    as_of: date) -> pd.DataFrame:
    """Run P1's OWN feature, segment and eligibility code over a merchant's ledger as of ``as_of``.

    ``ledger_rows``: customer_id, purchase_date (merchant-local date), gross_paise, refunded_paise,
    reversed_paise, is_qualifying.   ``customer_rows``: customer_id, consent/opt-out/status/dq fields.
    Purchases after ``as_of`` are dropped here so no future information leaks into a feature row.
    Returns one row per customer with P1 features + segment_key + eligibility_status.
    """
    ensure_p1_importable(p1_dir)
    from datetime import datetime, timezone
    from pulse_p1.analytics.customer_features import compute_customer_features
    from pulse_p1.segmentation.eligibility import compute_eligibility
    from pulse_p1.segmentation.segment_customers import assign_segments

    cfg = load_analytics_config(str(p1_dir))
    customers = pd.DataFrame(customer_rows, columns=["customer_id", "customer_created_at", "consent_status",
                                                     "opt_out_status", "customer_status", "customer_dq_flag"])
    customers["merchant_id"] = merchant_id
    customers["customer_dq_flag"] = customers["customer_dq_flag"].fillna("OK")
    customers["customer_created_at"] = pd.to_datetime(customers["customer_created_at"], utc=True)
    ledger = pd.DataFrame(ledger_rows, columns=["customer_id", "purchase_date", "gross_paise", "refunded_paise",
                                                "reversed_paise", "is_qualifying"])
    ledger = ledger[ledger["purchase_date"] <= as_of].copy()
    ledger["merchant_id"] = merchant_id
    ledger["net_paise"] = (ledger["gross_paise"] - ledger["refunded_paise"] - ledger["reversed_paise"]).clip(lower=0)
    ledger["is_qualifying"] = ledger["is_qualifying"].astype(bool)
    clean_txn = pd.DataFrame(columns=["raw_row_number", "customer_id", "transaction_type", "transaction_status"])
    issues = pd.DataFrame(columns=["entity", "severity", "raw_row_number"])
    if customers.empty:
        return pd.DataFrame()
    feats = compute_customer_features(ledger, clean_txn, customers, issues, as_of, cfg,
                                      datetime.now(timezone.utc))
    seg = assign_segments(feats, cfg["segments"])[["customer_id", "segment_key", "segment_id"]]
    elig = compute_eligibility(customers)[["customer_id", "eligibility_status", "eligibility_reason_codes"]]
    return feats.merge(seg, on="customer_id", how="left").merge(elig, on="customer_id", how="left")
