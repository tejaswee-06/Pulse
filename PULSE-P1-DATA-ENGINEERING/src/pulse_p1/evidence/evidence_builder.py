"""Assemble signal evidence and the evidence index for each merchant.

P1 reports whether the masterplan's prototype alert criteria are met by the data.
It does NOT raise alerts, recommend campaigns or run preflight — those are P3/P2.
"""
from __future__ import annotations

from datetime import date
from typing import Any

import pandas as pd

from .evidence_references import (CLEAN_TXN_FILE, ELIGIBILITY_FILE, LEDGER_FILE, SEGMENTS_FILE, repeat_window_ref,
                                  simple_ref)


def data_freshness(clean: pd.DataFrame, merchant_id: str, as_of: pd.Timestamp, max_hours: float) -> dict[str, Any]:
    t = clean[clean["merchant_id"] == merchant_id]
    ing = t["ingestion_timestamp"].dropna()
    ing = ing[ing <= as_of]
    latest_ing = ing.max() if len(ing) else None
    latest_txn = t["transaction_timestamp"].max() if len(t) else None
    stale = None if latest_ing is None else round((as_of - latest_ing).total_seconds() / 3600, 2)
    return {"as_of_timestamp": as_of, "latest_transaction_timestamp": latest_txn,
            "latest_ingestion_timestamp": latest_ing, "staleness_hours": stale,
            "max_staleness_hours": max_hours, "is_fresh": stale is not None and stale <= max_hours}


def signal_evidence(primary: dict[str, Any], fresh: bool, sig_cfg: dict) -> dict[str, Any]:
    cur = primary["current"]
    thr, min_n = float(sig_cfg["decline_threshold_pp"]), int(sig_cfg["min_customers_in_window"])
    change = primary["absolute_change_pp"]
    meets_decline = None if change is None else bool(change <= thr)
    meets_min = cur["denominator"] >= min_n
    return {
        "signal_type": "REPEAT_RATE_DECLINE", "window_days": primary["window_days"], "change_pp": change,
        "decline_threshold_pp": thr, "min_customers_in_window": min_n, "current_denominator": cur["denominator"],
        "meets_decline_threshold": meets_decline, "meets_min_sample": bool(meets_min), "data_fresh": bool(fresh),
        "all_criteria_met": bool(meets_decline and meets_min and fresh
                                 and primary["comparison_status"] == "COMPARABLE"),
        "criteria_source": "Masterplan v6 §5 'First MVP signal' prototype defaults: decline >= 5 pp vs prior "
                           "comparable four-week period, >= 500 customers, fresh data. Configurable in "
                           "config/analytics_config.yaml (signal_evidence).",
        "note": "Evidence only. P1 does not raise the alert, choose a campaign or run preflight; P3 decides how "
                "to present this and P3 preflight decides readiness.",
    }


def build_evidence_refs(mid: str, rp: dict[str, Any], analysis_date: date, history_start: date,
                        txn_metrics: dict[str, Any], counts: dict[str, int], rule_version: str,
                        metric_version: str, snapshot: str) -> list[dict[str, Any]]:
    refs = []
    seen = set()
    for comp in rp["comparisons"]:
        for side in ("previous", "current"):
            w = comp[side]
            if w["evidence_id"] not in seen:
                refs.append(repeat_window_ref(mid, w, rule_version, metric_version, snapshot)); seen.add(w["evidence_id"])
    for w in rp["monthly_trend"]:
        if w["evidence_id"] not in seen:
            refs.append(repeat_window_ref(mid, w, rule_version, metric_version, snapshot)); seen.add(w["evidence_id"])
    hs, ad = history_start, analysis_date
    refs += [
        simple_ref(mid, "gross_transaction_value_paise", hs, ad, txn_metrics["gross_transaction_value_paise"],
                   LEDGER_FILE, f"merchant_id == '{mid}' -> sum(gross_paise)", rule_version, metric_version, snapshot,
                   "Sum of valid successful purchase amounts (incl. later refunded/reversed)."),
        simple_ref(mid, "refund_value_paise", hs, ad, txn_metrics["refund_value_paise"], LEDGER_FILE,
                   f"merchant_id == '{mid}' -> sum(refunded_paise)", rule_version, metric_version, snapshot,
                   "Valid refunds attributed to their original purchases."),
        simple_ref(mid, "net_transaction_value_paise", hs, ad, txn_metrics["net_transaction_value_paise"],
                   LEDGER_FILE, f"merchant_id == '{mid}' -> sum(net_paise)", rule_version, metric_version, snapshot,
                   "gross - refunds - reversals."),
        simple_ref(mid, "transaction_counts", hs, ad, txn_metrics["total_transaction_records"], CLEAN_TXN_FILE,
                   f"merchant_id == '{mid}' grouped by transaction_type, transaction_status", rule_version,
                   metric_version, snapshot, "Validated transaction records used in analytics."),
        simple_ref(mid, "eligible_customers", ad, ad, counts["eligible_customers"], ELIGIBILITY_FILE,
                   f"merchant_id == '{mid}' and eligibility_status == 'ELIGIBLE'", rule_version, metric_version,
                   snapshot, "Campaign-contact eligible customers (reason codes per row)."),
        simple_ref(mid, "segment_assignment", ad, ad, counts["total_registered_customers"], SEGMENTS_FILE,
                   f"merchant_id == '{mid}'", rule_version, metric_version, snapshot,
                   "Customer-level segment assignment."),
    ]
    return refs
