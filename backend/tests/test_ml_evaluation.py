"""Active ML pipeline tests use the currently installed user-provided AI Merchant dataset."""
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from app.intelligence import evaluate as legacy_ev
from app.intelligence.dataset_evaluate import run_dataset

ROOT = Path(__file__).resolve().parents[2]
P1 = ROOT / "PULSE-P1-DATA-ENGINEERING"


def test_features_never_see_the_future_and_labels_come_after_cutoff():
    ledger, customers, analysis = legacy_ev._load(P1)
    cutoff = analysis - timedelta(days=56)
    frame = legacy_ev._frame(P1, ledger, customers, cutoff)
    last = [d for d in frame["last_purchase_date"] if isinstance(d, date)]
    assert last and max(last) <= cutoff
    future_buyers = set(ledger[(ledger["purchase_date"] > cutoff) &
                               (ledger["purchase_date"] <= cutoff + timedelta(days=legacy_ev.HORIZON)) &
                               ledger["is_qualifying"]]["customer_id"])
    assert set(frame.loc[frame["label"] == 1, "customer_id"]) == future_buyers & set(frame["customer_id"])


def test_active_dataset_evaluation_uses_temporal_test_and_fixed_promotion_gate(tmp_path):
    report = run_dataset(ROOT, tmp_path)
    propensity = report["propensity"]
    decision = propensity["promotion_decision"]
    test = propensity["selected_temporal_test"]
    baseline = propensity["deterministic_baselines"]["pulse_deterministic"]
    assert propensity["selected_model"] in propensity["validation_results"]
    assert test["rows"] == 15494
    assert round(test["roc_auc"] - baseline["roc_auc"], 4) == decision["gate"]["actual_auc_gain"]
    assert decision["gate"]["minimum_auc_gain"] == 0.02
    assert decision["gate"]["maximum_ece"] == 0.05
    assert decision["passed"] is False
    assert decision["decision"] == "KEEP_DETERMINISTIC_RANKING"
    assert report["churn"]["status"] == "NOT_EVALUABLE_FOR_PROMOTION"
    assert report["sku_demand"]["temporal_test"]["model"]["mae_units_per_sku_day"] < report["sku_demand"]["temporal_test"]["seasonal_naive_7d"]["mae_units_per_sku_day"]
    assert (tmp_path / "ML_EVALUATION.md").read_text().startswith("# PULSE — ML evaluation")
    assert pd.read_csv(ROOT / "backend/data/pulse_ai_merchant_expanded/customer_behavior_snapshots.csv").shape[0] == 67297
