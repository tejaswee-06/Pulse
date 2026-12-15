from pathlib import Path
import json

import pandas as pd

from app.intelligence.evaluate import _temporal_calibration_splits

ROOT = Path(__file__).resolve().parents[2]


def test_calibration_folds_only_train_on_earlier_cutoffs():
    frame = pd.DataFrame({
        "cutoff": ["2026-08-07"] * 2 + ["2026-09-04"] * 2 + ["2026-10-02"] * 2,
    })
    folds = _temporal_calibration_splits(frame)
    assert len(folds) == 2
    for train_idx, calibration_idx in folds:
        assert frame.iloc[train_idx].cutoff.max() < frame.iloc[calibration_idx].cutoff.min()


def test_user_dataset_propensity_artifact_is_synthetic_and_not_promoted():
    card_path = ROOT / "backend/models/dataset_propensity/model_card.json"
    card = json.loads(card_path.read_text(encoding="utf-8"))
    assert card["dataset_synthetic"] is True
    assert card["production_eligible"] is False
    assert card["ship_gate"]["passed"] is False
    assert card["decision"] == "REJECTED_KEEP_DETERMINISTIC_RANKING"


def test_user_dataset_sku_forecast_artifact_is_demo_only():
    card_path = ROOT / "backend/models/sku_demand_forecast/model_card.json"
    card = json.loads(card_path.read_text(encoding="utf-8"))
    assert card["dataset_synthetic"] is True
    assert card["production_eligible"] is False
    assert card["demo_runtime_eligible"] is True
    assert card["temporal_test"]["model"]["mae_units_per_sku_day"] < card["seasonal_naive"]["mae_units_per_sku_day"]
