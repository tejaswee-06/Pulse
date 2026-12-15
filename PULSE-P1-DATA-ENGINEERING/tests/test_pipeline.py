import json

import pandas as pd

from pulse_p1.analytics.merchant_metrics import merchant_core_metrics
from pulse_p1.pipeline.run_pipeline import main
from pulse_p1.utils import sha256_dataframe

EXPECTED = [
    "raw/merchants.csv", "raw/customers.csv", "raw/transactions.csv", "raw/consent_events.csv",
    "metadata/generator_metadata.json", "metadata/scenario_truth/scenario_truth.json",
    "processed/transactions_clean.parquet", "processed/purchase_ledger.parquet", "processed/quarantine_transactions.csv",
    "processed/customers_clean.parquet", "features/customer_features_base.parquet", "features/merchant_metrics.json",
    "features/merchant_daily_summary.csv", "features/merchant_weekly_summary.csv", "features/merchant_monthly_summary.csv",
    "features/merchant_rolling_30d_summary.csv", "features/rfm_summary.json",
    "segments/customer_segments.parquet", "segments/customer_eligibility.parquet", "segments/segment_summaries.json",
    "evidence/repeat_purchase_evidence.parquet", "evidence/repeat_purchase_metrics.json",
    "reports/data_quality_report.json", "reports/dq_issues.csv", "reports/pipeline_run.json",
    "exports/customer_feature_pack/manifest.json", "exports/merchant_evidence_pack/index.json",
    "exports/data_quality_report/data_quality_report.json",
]


def test_end_to_end_outputs(pipeline):
    missing = [p for p in EXPECTED if not (pipeline.data_dir / p).exists()]
    assert not missing


def test_merchant_metric_totals(pipeline):
    mm = json.loads((pipeline.features_dir / "merchant_metrics.json").read_text())["merchants"]
    led = pd.read_parquet(pipeline.processed_dir / "purchase_ledger.parquet")
    f = pd.read_parquet(pipeline.features_dir / "customer_features_base.parquet")
    for mid, m in mm.items():
        tm, cc = m["transaction_metrics"], m["customer_counts"]
        l = led[led.merchant_id == mid]
        assert tm["successful_purchases"] == len(l) and tm["qualifying_purchases"] == l.is_qualifying.sum()
        assert tm["average_transaction_value_paise"] == (2 * l.gross_paise.sum() + len(l)) // (2 * len(l))
        assert cc["total_registered_customers"] == 1400
        assert cc["repeat_customers_history"] + cc["one_time_customers_history"] + \
            cc["customers_without_purchase_history"] == 1400
        assert cc["eligible_customers"] + cc["ineligible_customers"] == 1400
        assert f[f.merchant_id == mid].qualifying_purchase_count.sum() == tm["qualifying_purchases"]
    daily = pd.read_parquet(pipeline.features_dir / "merchant_daily_summary.parquet")
    monthly = pd.read_parquet(pipeline.features_dir / "merchant_monthly_summary.parquet")
    for mid, m in mm.items():   # daily, monthly and headline totals agree
        g = m["transaction_metrics"]["gross_transaction_value_paise"]
        assert daily[daily.merchant_id == mid].gross_paise.sum() == g == monthly[monthly.merchant_id == mid].gross_paise.sum()
    assert monthly.groupby("merchant_id").size().eq(6).all() and (~monthly.is_complete).sum() == 3  # Nov partial


def test_rerun_is_reproducible(pipeline, tmp_path):
    """Regenerate + rerun from scratch with the same seed: identical logical outputs (timestamps aside)."""
    assert main(["all", "--data-dir", str(tmp_path), "--log-level", "WARNING"]) == 0
    for rel in ("processed/transactions_clean.parquet", "features/customer_features_base.parquet",
                "segments/customer_segments.parquet", "evidence/repeat_purchase_evidence.parquet"):
        a = pd.read_parquet(pipeline.data_dir / rel).drop(columns=["calculation_timestamp"], errors="ignore")
        b = pd.read_parquet(tmp_path / rel).drop(columns=["calculation_timestamp"], errors="ignore")
        assert sha256_dataframe(a) == sha256_dataframe(b), rel
    pa = json.loads((pipeline.exports_dir / "merchant_evidence_pack" / "merchant_evidence_pack_MERCHANT_001.json").read_text())
    pb = json.loads((tmp_path / "exports" / "merchant_evidence_pack" / "merchant_evidence_pack_MERCHANT_001.json").read_text())
    for k in ("headline", "transaction_metrics", "repeat_purchase", "signal_evidence", "segment_summaries"):
        assert pa[k] == pb[k], k


def test_individual_stages_cli(pipeline):
    for stage in ("validate", "features", "segment", "merchant-metrics", "evidence", "export"):
        assert main([stage, "--data-dir", str(pipeline.data_dir), "--log-level", "WARNING"]) == 0


def test_small_low_volume_run_flags_insufficient_data(tmp_path):
    assert main(["all", "--data-dir", str(tmp_path), "--customers", "40", "--log-level", "WARNING"]) == 0
    idx = json.loads((tmp_path / "exports" / "merchant_evidence_pack" / "index.json").read_text())["packs"]
    for p in idx:
        assert p["current_repeat_purchase_rate"] is None    # denominator < 30 -> null, not 0
        assert p["signal_all_criteria_met"] is False
