"""Evidence references: every number handed to P3 points to a file, a row filter and a snapshot hash."""
from __future__ import annotations

from datetime import date
from typing import Any

from ..utils import stable_id

REPEAT_EVIDENCE_FILE = "evidence/repeat_purchase_evidence.csv"
LEDGER_FILE = "processed/purchase_ledger.csv"
CLEAN_TXN_FILE = "processed/transactions_clean.csv"
ELIGIBILITY_FILE = "segments/customer_eligibility.csv"
SEGMENTS_FILE = "segments/customer_segments.csv"


def repeat_window_ref(merchant_id: str, w: dict[str, Any], rule_version: str, metric_version: str,
                      snapshot: str) -> dict[str, Any]:
    return {
        "evidence_id": w["evidence_id"], "merchant_id": merchant_id, "metric": "repeat_purchase_rate",
        "window_start": w["start_date"], "window_end": w["end_date"], "rule_version": rule_version,
        "metric_version": metric_version, "numerator": w["numerator"], "denominator": w["denominator"],
        "value": w["rate"], "source_file": REPEAT_EVIDENCE_FILE,
        "source_filter": f"evidence_id == '{w['evidence_id']}' (denominator: in_denominator == True; "
                         f"numerator: in_numerator == True)",
        "source_snapshot_sha256": snapshot,
        "description": f"{w['window_label']}: base {w['base_start_date']}..{w['base_end_date']} -> "
                       f"window {w['start_date']}..{w['end_date']} (status {w['status']}). Purchase ids per "
                       f"customer are listed in base_purchase_ids / window_purchase_ids.",
    }


def simple_ref(merchant_id: str, metric: str, start: date, end: date, value: float | int | None, source_file: str,
               source_filter: str, rule_version: str, metric_version: str, snapshot: str,
               description: str) -> dict[str, Any]:
    return {
        "evidence_id": stable_id("EVD", merchant_id, metric, start, end, rule_version, snapshot[:16]),
        "merchant_id": merchant_id, "metric": metric, "window_start": start, "window_end": end,
        "rule_version": rule_version, "metric_version": metric_version, "numerator": None, "denominator": None,
        "value": value, "source_file": source_file, "source_filter": source_filter,
        "source_snapshot_sha256": snapshot, "description": description,
    }
