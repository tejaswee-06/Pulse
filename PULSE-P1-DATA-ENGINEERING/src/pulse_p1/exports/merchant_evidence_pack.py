"""MerchantEvidencePack (P1 -> P3): one validated JSON per merchant + an index."""
from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Any

from ..schemas.evidence import MerchantEvidencePack
from ..utils import to_jsonable, write_json

METRIC_DEFINITIONS = {
    "qualifying_purchase": "Validated PURCHASE with status SUCCESS that is not reversed and has net value > 0 after refunds.",
    "repeat_purchase_rate": "Of customers with >=1 qualifying purchase in the base window B (the L days before W), "
                            "the share with >=1 qualifying purchase in window W. rate = numerator / denominator.",
    "previous_vs_current": "current = (B = previous L days, W = last L days); previous = same, shifted one window back.",
    "absolute_change_pp": "(current rate - previous rate) x 100, percentage points.",
    "relative_change_pct": "(current - previous) / previous x 100.",
    "within_window_repeat_rate": "Secondary: share of customers active in W with >=2 qualifying purchases in W.",
    "gross_transaction_value_paise": "Sum of valid successful purchase amounts, incl. later refunded/reversed ones.",
    "refund_value_paise": "Sum of valid refunds, attributed to the original purchase date.",
    "net_transaction_value_paise": "gross - refunds - reversals.",
    "average_transaction_value_paise": "gross / successful purchases, integer paise rounded half-up.",
    "eligible_customers": "Customers with no EXCL_* eligibility reason (consent GRANTED, not opted out, active, DQ ok).",
    "status_values": "OK | INSUFFICIENT_DATA (denominator below minimum) | INCOMPLETE_WINDOW (window starts before "
                     "history). Rates are null unless OK.",
}

LIMITATIONS = [
    "All data are synthetic (fixed-seed generator); no figure is a real merchant result.",
    "Repeat-purchase rate is descriptive; it does not establish why customers returned or lapsed.",
    "With ~500-600 customers per denominator, sampling noise on a rate is roughly +/-4 pp (95%); a change near the "
    "-5 pp threshold should be read with that in mind.",
    "Refunds are attributed to the original purchase date, so late refunds can restate earlier periods.",
    "No festival/seasonal effects are modelled by default.",
    "Payment records carry no product margin, SKU or verified identity.",
]


def build_merchant_pack(mid: str, alias: str, analysis_date: date, as_of, calc_ts: datetime, dataset_id: str,
                        history: dict[str, Any], core: dict[str, Any], rp: dict[str, Any], signal: dict[str, Any],
                        freshness: dict[str, Any], seg_summaries: list[dict], dq: dict[str, Any],
                        evidence_refs: list[dict], cfg: dict) -> dict[str, Any]:
    v = cfg["versions"]
    prim = rp["primary"]
    cur, prev = prim["current"], prim["previous"]
    dq_flags = [{"rule_id": rid, "severity": next((r["severity"] for r in dq["rules"] if r["rule_id"] == rid), "INFO"),
                 "count": n, "analytics_affected": next((r["analytics_affected"] for r in dq["rules"] if r["rule_id"] == rid), False),
                 "description": next((r["description"] for r in dq["rules"] if r["rule_id"] == rid), "")}
                for rid, n in dq["merchant"]["rules_triggered"].items()]
    pack = {
        "pack_type": "MerchantEvidencePack",
        "schema_version": v["schema_version"], "export_version": v["export_version"],
        "metric_version": v["metric_version"], "rule_version": v["rule_version"],
        "dataset_id": dataset_id, "is_synthetic": True,
        "merchant_id": mid, "merchant_alias": alias, "analysis_date": analysis_date, "as_of_timestamp": as_of,
        "calculation_timestamp": calc_ts,
        "analysis_period": {**history, "primary_window_days": rp["primary_window_days"],
                            "current_window": {"start": cur["start_date"], "end": cur["end_date"],
                                               "base_start": cur["base_start_date"], "base_end": cur["base_end_date"]},
                            "previous_window": {"start": prev["start_date"], "end": prev["end_date"],
                                                "base_start": prev["base_start_date"], "base_end": prev["base_end_date"]}},
        "headline": {
            "metric": "repeat_purchase_rate",
            "previous_repeat_purchase_rate": prev["rate"], "current_repeat_purchase_rate": cur["rate"],
            "previous_numerator": prev["numerator"], "previous_denominator": prev["denominator"],
            "current_numerator": cur["numerator"], "current_denominator": cur["denominator"],
            "absolute_change_pp": prim["absolute_change_pp"], "relative_change_pct": prim["relative_change_pct"],
            "comparison_status": prim["comparison_status"],
            "eligible_customer_count": core["customer_counts"]["eligible_customers"],
            "eligible_in_current_denominator": cur["campaign_eligible_in_denominator"],
            "total_customer_count": core["customer_counts"]["total_registered_customers"],
            "evidence_ids": [prev["evidence_id"], cur["evidence_id"]],
        },
        "data_freshness": freshness,
        "customer_counts": core["customer_counts"],
        "transaction_metrics": core["transaction_metrics"],
        "repeat_purchase": {"comparisons": rp["comparisons"], "monthly_trend": rp["monthly_trend"],
                            "retention_indicators": core["retention_indicators"],
                            "eligibility_exclusions": core["eligibility_exclusions"]},
        "signal_evidence": signal,
        "segment_summaries": [s for s in seg_summaries if s["merchant_id"] == mid],
        "data_quality": {"status": dq["merchant"]["dq_status"], "error_record_share": dq["merchant"]["error_record_share"],
                         "issue_counts": dq["merchant"]["issue_counts"], "flags": dq_flags,
                         "report": "reports/data_quality_report.json"},
        "evidence_refs": evidence_refs,
        "metric_definitions": METRIC_DEFINITIONS,
        "limitations": LIMITATIONS,
    }
    MerchantEvidencePack.model_validate(pack)
    return pack


def export_merchant_packs(packs: list[dict[str, Any]], out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for p in packs:
        paths.append(write_json(to_jsonable(p), out_dir / f"merchant_evidence_pack_{p['merchant_id']}.json"))
    index = [{"merchant_id": p["merchant_id"], "file": f"merchant_evidence_pack_{p['merchant_id']}.json",
              "current_repeat_purchase_rate": p["headline"]["current_repeat_purchase_rate"],
              "previous_repeat_purchase_rate": p["headline"]["previous_repeat_purchase_rate"],
              "absolute_change_pp": p["headline"]["absolute_change_pp"],
              "signal_all_criteria_met": p["signal_evidence"]["all_criteria_met"],
              "dq_status": p["data_quality"]["status"]} for p in packs]
    write_json(to_jsonable({"pack_type": "MerchantEvidencePackIndex", "packs": index}), out_dir / "index.json")
    return paths
