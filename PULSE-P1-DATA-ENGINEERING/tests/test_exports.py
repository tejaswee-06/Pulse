import json

import pandas as pd

from pulse_p1.exports.customer_feature_pack import FORBIDDEN_COLUMNS, PACK_COLUMNS, validate_records
from pulse_p1.schemas.evidence import CustomerFeaturePackManifest, DataQualityReport, MerchantEvidencePack


def test_customer_feature_pack_schema(pipeline):
    d = pipeline.exports_dir / "customer_feature_pack"
    df = pd.read_parquet(d / "customer_features.parquet")
    assert list(df.columns) == PACK_COLUMNS and not (FORBIDDEN_COLUMNS & set(df.columns))
    for col in ("first_purchase_date", "last_purchase_date", "analysis_date"):
        df[col] = pd.to_datetime(df[col]).dt.date.where(df[col].notna(), None)
    assert validate_records(df) == 4200
    assert df.customer_id.is_unique
    m = json.loads((d / "manifest.json").read_text())
    CustomerFeaturePackManifest.model_validate(m)
    assert m["record_count"] == 4200
    assert {"segment_summaries.json", "sample_records.json"} <= {p.name for p in d.iterdir()}


def test_merchant_evidence_pack_schema(pipeline):
    for p in (pipeline.exports_dir / "merchant_evidence_pack").glob("merchant_evidence_pack_*.json"):
        pack = json.loads(p.read_text())
        MerchantEvidencePack.model_validate(pack)
        h = pack["headline"]
        for k in ("previous_repeat_purchase_rate", "current_repeat_purchase_rate", "current_numerator",
                  "current_denominator", "eligible_customer_count", "total_customer_count"):
            assert k in h
        tm = pack["transaction_metrics"]
        assert tm["net_transaction_value_paise"] == (tm["gross_transaction_value_paise"] - tm["refund_value_paise"]
                                                     - tm["reversal_value_paise"])
        assert pack["metric_definitions"] and pack["evidence_refs"]


def test_data_quality_report_generated(pipeline):
    r = json.loads((pipeline.exports_dir / "data_quality_report" / "data_quality_report.json").read_text())
    DataQualityReport.model_validate(r)
    assert r["totals"]["records_processed"] > 0 and r["generated_at"]
    assert (pipeline.reports_dir / "dq_issues.csv").exists()


def test_version_consistency(pipeline):
    v = pipeline.analytics["versions"]
    m = json.loads((pipeline.exports_dir / "customer_feature_pack" / "manifest.json").read_text())
    f = pd.read_parquet(pipeline.exports_dir / "customer_feature_pack" / "customer_features.parquet")
    assert m["schema_version"] == v["schema_version"] and m["feature_version"] == v["feature_version"]
    assert set(f.feature_version) == {v["feature_version"]}
    assert m["segment_rule_version"] == v["segment_rule_version"]
    assert m["eligibility_rule_version"] == v["eligibility_rule_version"]
    ids = set()
    for p in (pipeline.exports_dir / "merchant_evidence_pack").glob("merchant_evidence_pack_*.json"):
        pack = json.loads(p.read_text())
        assert pack["schema_version"] == v["schema_version"] and pack["rule_version"] == v["rule_version"]
        assert pack["metric_version"] == v["metric_version"]
        ids.add(pack["dataset_id"])
    assert ids == {m["dataset_id"]}


def test_no_downstream_verdicts_in_exports(pipeline):
    blob = "".join(p.read_text() for p in pipeline.exports_dir.rglob("*.json")).upper()
    for word in ('"KEEP"', '"STOP"', '"CHANGE"', '"INCONCLUSIVE"', "CAMPAIGN_CANDIDATE", "OPPORTUNITY_SCORE"):
        assert word not in blob
