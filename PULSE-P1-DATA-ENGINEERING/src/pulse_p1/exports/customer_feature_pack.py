"""CustomerFeaturePack (P1 -> P2).

Files under data/exports/customer_feature_pack/:
  customer_features.parquet / .csv   one validated row per customer (schema: CustomerFeatureRecord)
  segment_summaries.json             merchant-level segment counts + definitions
  sample_records.json                first 3 rows per merchant (for reviewers)
  manifest.json                      versions, windows, field list, eligibility semantics, file list
Scenario-truth columns are never included (enforced by ``FORBIDDEN_COLUMNS``).
"""
from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from ..schemas.evidence import CustomerFeaturePackManifest, SegmentSummary
from ..schemas.feature import FEATURE_SPECS, FEATURE_VERSION, CustomerFeatureRecord
from ..segmentation.eligibility import ELIGIBILITY_RULE_VERSION, REASONS
from ..segmentation.segment_rules import SEGMENT_RULE_VERSION
from ..utils import none_if_nan, to_jsonable, write_json, write_table

FORBIDDEN_COLUMNS = {"archetype", "lapse_shock_affected", "base_rate_per_30d", "churn_day", "scenario_id",
                     "pre_existing", "churned_within_history", "created_day"}
PACK_COLUMNS = list(CustomerFeatureRecord.model_fields)


def assemble_feature_table(features: pd.DataFrame, segments: pd.DataFrame, eligibility: pd.DataFrame) -> pd.DataFrame:
    df = features.merge(segments[["customer_id", "segment_id", "segment_name"]], on="customer_id", how="left",
                        validate="one_to_one")
    df = df.merge(eligibility[["customer_id", "eligibility_status", "eligibility_reason_codes"]], on="customer_id",
                  how="left", validate="one_to_one")
    leaked = FORBIDDEN_COLUMNS & set(df.columns)
    if leaked:
        raise RuntimeError(f"Scenario-truth columns leaked into feature pack: {leaked}")
    return df[PACK_COLUMNS].sort_values(["merchant_id", "customer_id"], kind="stable").reset_index(drop=True)


def _record(row: dict[str, Any]) -> dict[str, Any]:
    return {k: none_if_nan(v) for k, v in row.items()}


def validate_records(df: pd.DataFrame) -> int:
    for row in df.to_dict("records"):
        CustomerFeatureRecord.model_validate(_record(row))
    return len(df)


def export_customer_feature_pack(features: pd.DataFrame, segments: pd.DataFrame, eligibility: pd.DataFrame,
                                 seg_summaries: list[dict], out_dir: Path, dataset_id: str, analysis_date: date,
                                 cfg: dict, calc_ts: datetime, dq_report: dict) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    table = assemble_feature_table(features, segments, eligibility)
    n = validate_records(table)
    write_table(table, out_dir / "customer_features")
    summaries = [SegmentSummary.model_validate(s).model_dump(mode="json") for s in seg_summaries]
    write_json({"segment_rule_version": SEGMENT_RULE_VERSION, "analysis_date": analysis_date,
                "segments": summaries}, out_dir / "segment_summaries.json")
    sample = [_record(r) for _, g in table.groupby("merchant_id") for r in g.head(3).to_dict("records")]
    write_json(to_jsonable(sample), out_dir / "sample_records.json")

    v, w = cfg["versions"], cfg["windows"]
    manifest = {
        "pack_type": "CustomerFeaturePack",
        "schema_version": v["schema_version"], "export_version": v["export_version"],
        "feature_version": FEATURE_VERSION, "segment_rule_version": SEGMENT_RULE_VERSION,
        "eligibility_rule_version": ELIGIBILITY_RULE_VERSION, "dataset_id": dataset_id, "is_synthetic": True,
        "analysis_date": analysis_date,
        "analysis_windows": {"history": "history_start..analysis_date", "rfm_lookback_days": w["rfm_lookback_days"],
                             "activity_trend_window_days": cfg["activity_trend"]["window_days"],
                             "segment_lookback_days": cfg["segments"]["lookback_days"]},
        "calculation_timestamp": calc_ts,
        "merchants": [{"merchant_id": mid, "customer_rows": int(len(g)),
                       "eligible": int((g["eligibility_status"] == "ELIGIBLE").sum()),
                       "dq_status": dq_report["by_merchant"].get(mid, {}).get("dq_status")}
                      for mid, g in table.groupby("merchant_id")],
        "record_count": n,
        "files": {"customer_features": "customer_features.parquet (also .csv)",
                  "segment_summaries": "segment_summaries.json", "sample_records": "sample_records.json"},
        "fields": [s.to_dict() for s in FEATURE_SPECS],
        "eligibility_semantics": {**REASONS, "_rule": "ELIGIBLE only when no EXCL_* code applies. Eligibility is "
                                  "contact permission supplied by P1; it is not campaign approval."},
        "data_quality_indicators": {"per_row": ["customer_dq_flag", "dq_warning_txn_count", "dq_excluded_txn_count"],
                                    "dataset": dq_report["totals"]},
        "excluded_from_pack": sorted(FORBIDDEN_COLUMNS) + ["any scenario-truth / injected-fault metadata"],
    }
    CustomerFeaturePackManifest.model_validate(manifest)
    write_json(to_jsonable(manifest), out_dir / "manifest.json")
    return manifest
