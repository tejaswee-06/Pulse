"""DataQualityReport export (JSON + CSV views)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from ..schemas.evidence import DataQualityReport
from ..utils import to_jsonable, write_json


def export_data_quality(report: dict[str, Any], issues: pd.DataFrame, out_dir: Path) -> dict[str, Path]:
    DataQualityReport.model_validate(report)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = {"report": write_json(to_jsonable(report), out_dir / "data_quality_report.json")}
    rules = pd.DataFrame([{k: v for k, v in r.items() if k != "by_merchant"} for r in report["by_rule"]])
    rules.to_csv(out_dir / "data_quality_rules_summary.csv", index=False)
    paths["rules"] = out_dir / "data_quality_rules_summary.csv"
    rows = [{"merchant_id": m, "dq_status": d["dq_status"], "error_record_share": d["error_record_share"],
             **{f"issues_{k}": v for k, v in d["issue_counts"].items()},
             "late_arriving_records": d["late_arriving_records"],
             "excluded_successful_purchase_rows": d["excluded_successful_purchase_rows"]}
            for m, d in report["by_merchant"].items()]
    pd.DataFrame(rows).to_csv(out_dir / "data_quality_by_merchant.csv", index=False)
    paths["by_merchant"] = out_dir / "data_quality_by_merchant.csv"
    issues.to_csv(out_dir / "dq_issues.csv", index=False)
    paths["issues"] = out_dir / "dq_issues.csv"
    return paths
