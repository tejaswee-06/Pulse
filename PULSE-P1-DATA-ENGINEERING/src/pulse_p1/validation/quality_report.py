"""Structured DataQualityReport (overall, per entity, per merchant, per rule, analytics impact)."""
from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd

from .data_quality import ValidationResult
from .validation_rules import RULE_VERSION, RULES


def _entity_summary(df: pd.DataFrame) -> dict[str, int]:
    vc = df["dq_status"].value_counts()
    return {
        "records_processed": int(len(df)),
        "valid": int(vc.get("VALID", 0)),
        "valid_with_warning": int(vc.get("VALID_WITH_WARNING", 0)),
        "excluded": int(vc.get("EXCLUDED", 0)),
        "invalid_error_records": int((df["dq_error_rules"] != "").sum()),
        "warning_records": int((df["dq_warning_rules"] != "").sum()),
    }


def merchant_dq_status(error_share: float, cfg: dict) -> str:
    if error_share <= cfg["pass_max_error_share"]:
        return "PASS"
    if error_share <= cfg["warn_max_error_share"]:
        return "PASS_WITH_WARNINGS"
    return "FAIL"


def build_quality_report(vr: ValidationResult, processed: dict[str, pd.DataFrame], analytics_cfg: dict,
                         dataset_id: str, schema_version: str, files: dict[str, str]) -> dict[str, Any]:
    t, c, issues = vr.transactions, vr.customers, vr.issues
    status_cfg = analytics_cfg["data_quality_status"]

    by_entity = {
        "merchant": _entity_summary(vr.merchants),
        "customer": _entity_summary(c),
        "consent_event": _entity_summary(vr.consent_events),
        "transaction": _entity_summary(t),
    }
    sev = issues["severity"].value_counts()
    totals = {
        "records_processed": sum(v["records_processed"] for v in by_entity.values()),
        "valid_records": sum(v["valid"] + v["valid_with_warning"] for v in by_entity.values()),
        "invalid_records": sum(v["invalid_error_records"] for v in by_entity.values()),
        "excluded_records": sum(v["excluded"] for v in by_entity.values()),
        "issue_count": int(len(issues)),
        "error_issue_count": int(sev.get("ERROR", 0)),
        "warning_issue_count": int(sev.get("WARNING", 0)),
        "info_issue_count": int(sev.get("INFO", 0)),
        "failed_validation_count": int(sev.get("ERROR", 0)),
        "rules_evaluated": len(RULES),
        "rules_triggered": int(issues["rule_id"].nunique()),
    }

    by_rule = []
    for rid, r in RULES.items():
        sub = issues[issues["rule_id"] == rid]
        by_rule.append({**r.to_dict(), "count": int(len(sub)),
                        "by_merchant": {str(k): int(v) for k, v in sub["merchant_id"].fillna("<missing>")
                                        .value_counts().sort_index().items()}})

    # per merchant -----------------------------------------------------------
    by_merchant: dict[str, Any] = {}
    excl = t[t["dq_status"] == "EXCLUDED"]
    for mid in vr.merchants["merchant_id"]:
        mt = t[t["merchant_id"] == mid]
        mi = issues[issues["merchant_id"] == mid]
        n_err_rows = int((mt["dq_error_rules"] != "").sum())
        share = n_err_rows / len(mt) if len(mt) else 0.0
        mc = c[c["merchant_id"] == mid]
        msev = mi["severity"].value_counts()
        excl_purch = excl[(excl["merchant_id"] == mid) & (excl["transaction_type_clean"] == "PURCHASE")
                          & (excl["transaction_status_clean"] == "SUCCESS")]
        by_merchant[mid] = {
            "dq_status": merchant_dq_status(share, status_cfg),
            "transactions": _entity_summary(mt) if len(mt) else {},
            "customers": _entity_summary(mc) if len(mc) else {},
            "error_record_share": round(share, 5),
            "issue_counts": {"ERROR": int(msev.get("ERROR", 0)), "WARNING": int(msev.get("WARNING", 0)),
                             "INFO": int(msev.get("INFO", 0))},
            "rules_triggered": {k: int(v) for k, v in mi["rule_id"].value_counts().sort_index().items()},
            "excluded_successful_purchase_rows": int(len(excl_purch)),
            "excluded_successful_purchase_value_paise_if_parseable": int(excl_purch["amount_int"].fillna(0).clip(lower=0).sum()),
            "late_arriving_records": int(mt["is_late_arrival"].sum()),
        }
    unattributed = issues[issues["merchant_id"].isna() | ~issues["merchant_id"].isin(vr.merchants["merchant_id"])]

    analytics_impact = {
        "note": "ERROR records are excluded from every metric. WARNING records are included after normalisation. "
                "INFO records are included (failed payments are attempts, never purchases).",
        "transactions_used_in_analytics": int(len(processed["transactions_clean"])),
        "successful_purchases_in_ledger": int(len(processed["purchase_ledger"])),
        "qualifying_purchases": int(processed["purchase_ledger"]["is_qualifying"].sum()),
        "transactions_excluded": int(len(processed["quarantine_transactions"])),
        "excluded_share_of_transaction_rows": round(len(processed["quarantine_transactions"]) / max(len(t), 1), 5),
        "customers_flagged_dq_error": int((processed["customers_clean"]["customer_dq_flag"] == "ERROR").sum()),
        "issues_without_valid_merchant": int(len(unattributed)),
        "merchant_status_thresholds": status_cfg,
    }

    return {
        "report_type": "DataQualityReport",
        "schema_version": schema_version,
        "rule_version": RULE_VERSION,
        "dataset_id": dataset_id,
        "generated_at": datetime.now(ZoneInfo("Asia/Kolkata")).isoformat(timespec="seconds"),
        "as_of_timestamp": vr.as_of.isoformat(),
        "totals": totals,
        "by_entity": by_entity,
        "by_merchant": by_merchant,
        "by_rule": by_rule,
        "analytics_impact": analytics_impact,
        "files": files,
    }
