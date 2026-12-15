import json

import pandas as pd
import pytest

from pulse_p1.generator import generate_dataset
from pulse_p1.settings import load_settings
from pulse_p1.utils import sha256_file


def _gen(tmp_path, name, **kw):
    s = load_settings(data_dir=tmp_path / name, **kw)
    return s, generate_dataset(s)


def test_fixed_seed_reproducible(tmp_path):
    _, m1 = _gen(tmp_path, "a", customers=300)
    _, m2 = _gen(tmp_path, "b", customers=300)
    assert {k: v["sha256"] for k, v in m1["raw_files"].items()} == {k: v["sha256"] for k, v in m2["raw_files"].items()}
    assert m1["dataset_id"] == m2["dataset_id"]


def test_different_seed_differs(tmp_path):
    _, m1 = _gen(tmp_path, "a", customers=300)
    _, m2 = _gen(tmp_path, "b", customers=300, seed=7)
    assert m1["raw_files"]["transactions"]["sha256"] != m2["raw_files"]["transactions"]["sha256"]
    assert m1["dataset_id"] != m2["dataset_id"]


def test_single_scenario_reproduces_same_rows(tmp_path):
    """Per-scenario RNG streams: generating only C yields the same C customers as the full run."""
    s1, _ = _gen(tmp_path, "all", customers=200, faults_enabled=False)
    s2, _ = _gen(tmp_path, "c", customers=200, scenarios=["C"], faults_enabled=False)
    a = pd.read_csv(s1.raw_dir / "customers.csv"); b = pd.read_csv(s2.raw_dir / "customers.csv")
    pd.testing.assert_frame_equal(a[a.merchant_id == "MERCHANT_003"].reset_index(drop=True), b.reset_index(drop=True))


def test_configurable_start_date(tmp_path):
    s, m = _gen(tmp_path, "x", customers=100, start_date="2026-01-01", history_days=90)
    assert m["history_start_date"] == "2026-01-01" and m["history_end_date"] == "2026-03-31"
    t = pd.read_csv(s.raw_dir / "transactions.csv", dtype=str)
    ts = pd.to_datetime(t["transaction_timestamp"], format="ISO8601", utc=True, errors="coerce").dropna()
    assert ts.min() >= pd.Timestamp("2025-12-31T18:30:00Z")


def test_three_merchants_and_population(pipeline):
    meta = json.loads((pipeline.metadata_dir / "generator_metadata.json").read_text())
    m = pd.read_csv(pipeline.raw_dir / "merchants.csv")
    assert sorted(m.merchant_id) == ["MERCHANT_001", "MERCHANT_002", "MERCHANT_003"]
    assert sorted(m.scenario_id) == ["A", "B", "C"]
    c = pd.read_csv(pipeline.processed_dir / "customers_clean.csv")
    assert c.groupby("merchant_id").size().to_dict() == {"MERCHANT_001": 1400, "MERCHANT_002": 1400, "MERCHANT_003": 1400}
    assert meta["record_counts"]["transactions"] == len(pd.read_csv(pipeline.raw_dir / "transactions.csv"))
    assert meta["record_counts"]["transactions"] > 10_000


def test_six_month_coverage(pipeline):
    t = pd.read_parquet(pipeline.processed_dir / "transactions_clean.parquet")
    for mid, g in t.groupby("merchant_id"):
        dates = pd.to_datetime(g["transaction_date"])
        assert dates.min() == pd.Timestamp("2026-06-01") and dates.max() == pd.Timestamp("2026-11-27"), mid
        assert dates.dt.date.nunique() >= 175  # activity on essentially every day
    meta = json.loads((pipeline.metadata_dir / "generator_metadata.json").read_text())
    assert meta["history_days"] == 180


def test_event_types_present(pipeline):
    t = pd.read_parquet(pipeline.processed_dir / "transactions_clean.parquet")
    combos = set(zip(t.transaction_type, t.transaction_status))
    assert {("PURCHASE", "SUCCESS"), ("PURCHASE", "FAILED"), ("REFUND", "REFUNDED"), ("REVERSAL", "REVERSED")} <= combos
    assert t.is_late_arrival.sum() > 0
    ev = pd.read_csv(pipeline.raw_dir / "consent_events.csv")
    assert {"CONSENT_GRANTED", "CONSENT_DENIED", "OPT_OUT"} <= set(ev.event_type)


def test_scenario_differentiation(pipeline):
    mm = json.loads((pipeline.features_dir / "merchant_metrics.json").read_text())["merchants"]
    atv = {k: v["transaction_metrics"]["average_transaction_value_paise"] for k, v in mm.items()}
    assert len(set(atv.values())) == 3 and atv["MERCHANT_003"] > atv["MERCHANT_001"] > atv["MERCHANT_002"]
    rp = json.loads((pipeline.evidence_dir / "repeat_purchase_metrics.json").read_text())["merchants"]
    change = {k: v["primary"]["absolute_change_pp"] for k, v in rp.items()}
    # masterplan: A and B show a lapse signal, C shows no meaningful decline
    assert change["MERCHANT_001"] <= -5 and change["MERCHANT_002"] <= -5
    assert change["MERCHANT_003"] > -5


def test_generator_matches_scenario_truth(pipeline):
    truth = json.loads((pipeline.truth_dir / "scenario_truth.json").read_text())
    assert truth["merchants"]["MERCHANT_001"]["lapse_shock_affected_customers"] > 0
    assert truth["merchants"]["MERCHANT_003"]["lapse_shock_affected_customers"] == 0
    labels = pd.read_csv(pipeline.truth_dir / "customer_labels.csv")
    f = pd.read_parquet(pipeline.features_dir / "customer_features_base.parquet")
    j = f.merge(labels, on=["customer_id", "merchant_id"])
    # behaviour recovered from transactions lines up with the hidden archetypes
    means = j.groupby("archetype")["qualifying_purchase_count"].mean()
    assert means["regular"] > means["occasional"] > means["rare"]
    assert (j.loc[j.archetype == "registered_only", "qualifying_purchase_count"] == 0).all()
    # lapse-shocked customers buy less in the current window than comparable unshocked ones
    reg = j[j.archetype.isin(["regular", "occasional"]) & (j.merchant_id == "MERCHANT_001")]
    assert reg[reg.lapse_shock_affected].purchases_current_28d.mean() < reg[~reg.lapse_shock_affected].purchases_current_28d.mean()


def test_scenario_truth_isolated(pipeline):
    truth_cols = {"archetype", "lapse_shock_affected", "base_rate_per_30d", "churn_day"}
    for p in list(pipeline.raw_dir.glob("*.csv")) + list(pipeline.processed_dir.glob("*.csv")) \
            + list(pipeline.features_dir.glob("*.csv")) + list(pipeline.exports_dir.rglob("*.csv")):
        cols = set(pd.read_csv(p, nrows=1).columns)
        assert not (cols & truth_cols), p
    assert (pipeline.truth_dir / "scenario_truth.json").exists()
    assert pipeline.truth_dir.parent == pipeline.metadata_dir


def test_no_pii_like_values(pipeline):
    c = pd.read_csv(pipeline.raw_dir / "customers.csv", dtype=str)
    assert c.customer_id.str.match(r"^CUSTOMER_\d{6}$").all()
    blob = pd.read_csv(pipeline.raw_dir / "transactions.csv", dtype=str).to_csv()
    assert "@" not in blob
    assert not any(col in c.columns for col in ("name", "phone", "email"))


@pytest.mark.parametrize("bad", [{"A": None}])
def test_unknown_scenario_rejected(bad):
    with pytest.raises(ValueError):
        load_settings(scenarios=["Z"])
