"""Dataset-native ML evaluation for the supplied PULSE AI Merchant dataset.

Uses the package's explicit temporal_split / merchant_split columns. All source records
are synthetic and remain demo/development evidence; this module never marks a model
production-ready or imports campaign demo feedback into learning tables.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

DATA_DIR_NAME = "pulse_ai_merchant_expanded"
SEED = 20261129
NUMERIC_FEATURES = [
    "orders_28d", "spend_28d_paise", "orders_previous_28d", "orders_90d",
    "spend_90d_paise", "net_spend_90d_paise", "days_since_last_purchase",
    "median_purchase_gap_days", "recency_vs_usual_gap", "average_order_value_90d_paise",
    "frequency_change_28d", "frequency_change_pct", "spend_change_28d_paise",
    "purchase_velocity_30d", "account_age_days", "preferred_category_share_90d",
    "unique_categories_90d", "refund_ratio_90d", "failed_payment_attempts_30d",
    "weekend_purchase_share_90d",
]
CATEGORICAL_FEATURES = ["preferred_category_90d", "acquisition_channel", "customer_status"]
FEATURES = NUMERIC_FEATURES + CATEGORICAL_FEATURES
LABEL = "target_organic_purchase_next_28d"
SHIP_AUC_GAIN = 0.02
SHIP_MAX_ECE = 0.05


def _metrics(y: np.ndarray, score: np.ndarray, *, probabilities: bool = True) -> dict[str, Any]:
    from sklearn.metrics import (accuracy_score, average_precision_score, brier_score_loss,
                                 f1_score, precision_score, recall_score, roc_auc_score)
    y = np.asarray(y, dtype=int)
    score = np.asarray(score, dtype=float)
    k = max(1, int(round(len(y) * 0.20)))
    top = np.argsort(-score, kind="stable")[:k]
    top_y = y[top]
    p20 = float(top_y.mean())
    r20 = float(top_y.sum() / max(int(y.sum()), 1))
    out = {
        "rows": int(len(y)),
        "positive_rate": round(float(y.mean()), 4),
        "roc_auc": round(float(roc_auc_score(y, score)), 4),
        "pr_auc": round(float(average_precision_score(y, score)), 4),
        "precision_at_20pct": round(p20, 4),
        "recall_at_20pct": round(r20, 4),
        "f1_at_20pct": round(float(2 * p20 * r20 / (p20 + r20)) if p20 + r20 else 0.0, 4),
    }
    if probabilities:
        pred = np.clip(score, 0.0, 1.0)
        out.update({
            "accuracy_at_0_5": round(float(accuracy_score(y, pred >= 0.5)), 4),
            "precision_at_0_5": round(float(precision_score(y, pred >= 0.5, zero_division=0)), 4),
            "recall_at_0_5": round(float(recall_score(y, pred >= 0.5, zero_division=0)), 4),
            "f1_at_0_5": round(float(f1_score(y, pred >= 0.5, zero_division=0)), 4),
            "brier": round(float(brier_score_loss(y, pred)), 4),
        })
    return out


def _ece(y: np.ndarray, p: np.ndarray, bins: int = 10) -> tuple[float, list[dict[str, Any]]]:
    y = np.asarray(y, dtype=int)
    p = np.clip(np.asarray(p, dtype=float), 0, 1)
    edges = np.linspace(0, 1, bins + 1)
    rows: list[dict[str, Any]] = []
    value = 0.0
    for i in range(bins):
        mask = (p >= edges[i]) & (p < edges[i + 1] if i < bins - 1 else p <= edges[i + 1])
        if not mask.any():
            continue
        conf, observed = float(p[mask].mean()), float(y[mask].mean())
        value += float(mask.mean()) * abs(conf - observed)
        rows.append({"bin": f"{edges[i]:.1f}-{edges[i + 1]:.1f}", "n": int(mask.sum()),
                     "mean_predicted": round(conf, 4), "observed_rate": round(observed, 4)})
    return round(value, 4), rows


def _make_models():
    from sklearn.compose import ColumnTransformer
    from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingClassifier, RandomForestClassifier
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import OneHotEncoder, StandardScaler

    numeric = Pipeline([("imputer", SimpleImputer(strategy="median", add_indicator=True))])
    categorical = Pipeline([("imputer", SimpleImputer(strategy="most_frequent")),
                            ("onehot", OneHotEncoder(handle_unknown="ignore", sparse_output=False))])
    preprocessor = ColumnTransformer([("numeric", numeric, NUMERIC_FEATURES),
                                      ("categorical", categorical, CATEGORICAL_FEATURES)], sparse_threshold=0.0)
    models: dict[str, Any] = {
        "logistic_regression": Pipeline([("prep", preprocessor), ("scale", StandardScaler()),
                                         ("model", LogisticRegression(max_iter=1200, class_weight="balanced"))]),
        "random_forest": Pipeline([("prep", preprocessor), ("model", RandomForestClassifier(
            n_estimators=140, max_depth=10, min_samples_leaf=15, max_features="sqrt",
            class_weight="balanced_subsample", n_jobs=1, random_state=SEED))]),
        "extra_trees": Pipeline([("prep", preprocessor), ("model", ExtraTreesClassifier(
            n_estimators=160, max_depth=10, min_samples_leaf=15, max_features="sqrt",
            class_weight="balanced", n_jobs=1, random_state=SEED))]),
        "hist_gradient_boosting": Pipeline([("prep", preprocessor), ("model", HistGradientBoostingClassifier(
            max_iter=150, learning_rate=0.05, max_leaf_nodes=15, l2_regularization=3.0,
            min_samples_leaf=40, random_state=SEED))]),
    }
    try:
        from xgboost import XGBClassifier
        models["xgboost"] = Pipeline([("prep", preprocessor), ("model", XGBClassifier(
            n_estimators=180, max_depth=3, learning_rate=0.04, subsample=0.85, colsample_bytree=0.85,
            min_child_weight=8, reg_lambda=5.0, objective="binary:logistic", eval_metric="logloss",
            n_jobs=1, random_state=SEED, verbosity=0))])
    except Exception:
        pass
    try:
        from lightgbm import LGBMClassifier
        models["lightgbm"] = Pipeline([("prep", preprocessor), ("model", LGBMClassifier(
            n_estimators=180, max_depth=4, num_leaves=15, learning_rate=0.04, min_child_samples=30,
            subsample=0.85, colsample_bytree=0.85, reg_lambda=5.0, class_weight="balanced",
            n_jobs=1, random_state=SEED, verbosity=-1))])
    except Exception:
        pass
    return models


def _deterministic_score(frame: pd.DataFrame) -> np.ndarray:
    recency = pd.to_numeric(frame["days_since_last_purchase"], errors="coerce").fillna(365).to_numpy(float)
    frequency = pd.to_numeric(frame["orders_90d"], errors="coerce").fillna(0).to_numpy(float)
    recent = np.exp(-np.clip(recency, 0, 3650) / 30.0)
    freq = frequency / (frequency + 3.0)
    return 0.6 * recent + 0.4 * freq


def _propensity(data_dir: Path, model_dir: Path) -> dict[str, Any]:
    from sklearn.base import clone
    from sklearn.linear_model import LogisticRegression
    import joblib

    path = data_dir / "customer_behavior_snapshots.csv"
    df = pd.read_csv(path)
    required = set(FEATURES + [LABEL, "temporal_split", "merchant_split", "customer_id", "merchant_id"])
    missing = sorted(required - set(df.columns))
    if missing:
        raise ValueError(f"Customer behaviour snapshots missing columns: {missing}")
    if set(df["temporal_split"].dropna().unique()) != {"TRAIN", "VALIDATION", "TEST"}:
        raise ValueError("Expected explicit TRAIN / VALIDATION / TEST temporal splits")
    if not bool(df.get("is_synthetic", pd.Series([False])).fillna(False).all()):
        raise ValueError("Unexpected non-synthetic rows in this synthetic benchmark directory")

    train = df[(df.temporal_split == "TRAIN") & (df.merchant_split == "TRAIN_MERCHANT")].copy()
    valid = df[(df.temporal_split == "VALIDATION") & (df.merchant_split == "TRAIN_MERCHANT")].copy()
    test = df[(df.temporal_split == "TEST") & (df.merchant_split == "TRAIN_MERCHANT")].copy()
    heldout_test = df[(df.temporal_split == "TEST") & (df.merchant_split == "HELD_OUT_MERCHANT")].copy()
    if min(len(train), len(valid), len(test), len(heldout_test)) == 0:
        raise ValueError("The temporal or merchant-held-out split is empty")

    x_train, y_train = train[FEATURES], train[LABEL].astype(int).to_numpy()
    x_valid, y_valid = valid[FEATURES], valid[LABEL].astype(int).to_numpy()
    x_test, y_test = test[FEATURES], test[LABEL].astype(int).to_numpy()
    results: dict[str, Any] = {}
    models: dict[str, Any] = {}
    for name, template in _make_models().items():
        try:
            estimator = clone(template)
            estimator.fit(x_train, y_train)
            p_valid = estimator.predict_proba(x_valid)[:, 1]
            p_test = estimator.predict_proba(x_test)[:, 1]
            results[name] = {"validation": _metrics(y_valid, p_valid), "temporal_test_raw": _metrics(y_test, p_test)}
            models[name] = estimator
        except Exception as exc:
            results[name] = {"status": "FAILED", "error": f"{type(exc).__name__}: {exc}"}

    eligible_models = [n for n, row in results.items() if row.get("status") != "FAILED"]
    if not eligible_models:
        raise RuntimeError("No model family completed training")
    selected = max(eligible_models, key=lambda n: (results[n]["validation"]["roc_auc"],
                                                    results[n]["validation"]["pr_auc"]))
    selected_model = models[selected]
    p_valid = selected_model.predict_proba(x_valid)[:, 1]
    p_test = selected_model.predict_proba(x_test)[:, 1]

    # Fit a one-dimensional Platt sigmoid on the validation probabilities; TEST stays untouched.
    eps = 1e-6
    v_logit = np.log(np.clip(p_valid, eps, 1 - eps) / (1 - np.clip(p_valid, eps, 1 - eps))).reshape(-1, 1)
    t_logit = np.log(np.clip(p_test, eps, 1 - eps) / (1 - np.clip(p_test, eps, 1 - eps))).reshape(-1, 1)
    calibrator = LogisticRegression(C=1e6, max_iter=1000).fit(v_logit, y_valid)
    p_cal = calibrator.predict_proba(t_logit)[:, 1]
    ece, calibration = _ece(y_test, p_cal)

    deterministic = _deterministic_score(test)
    recency = -pd.to_numeric(test.days_since_last_purchase, errors="coerce").fillna(365).to_numpy(float)
    baseline = {"pulse_deterministic": _metrics(y_test, deterministic, probabilities=False),
                "recency_only": _metrics(y_test, recency, probabilities=False)}
    selected_test = _metrics(y_test, p_cal)
    selected_test.update({"raw": results[selected]["temporal_test_raw"], "ece": ece,
                          "calibration": calibration, "calibration_method": "PLATT_SIGMOID_FIT_ON_VALIDATION"})
    gain = round(selected_test["roc_auc"] - baseline["pulse_deterministic"]["roc_auc"], 4)
    gate_auc = gain >= SHIP_AUC_GAIN
    gate_cal = ece <= SHIP_MAX_ECE
    gate = bool(gate_auc and gate_cal)

    # Separate generalisation test: merchants 9-12 are excluded from all fitting/selection/calibration.
    p_heldout = selected_model.predict_proba(heldout_test[FEATURES])[:, 1]
    h_logit = np.log(np.clip(p_heldout, eps, 1 - eps) / (1 - np.clip(p_heldout, eps, 1 - eps))).reshape(-1, 1)
    p_heldout_cal = calibrator.predict_proba(h_logit)[:, 1]
    heldout_metric = _metrics(heldout_test[LABEL].astype(int).to_numpy(), p_heldout_cal)
    heldout_metric["ece"] = _ece(heldout_test[LABEL].astype(int).to_numpy(), p_heldout_cal)[0]
    heldout_baseline = _metrics(heldout_test[LABEL].astype(int).to_numpy(), _deterministic_score(heldout_test), probabilities=False)

    # Persist the exact training pipeline and calibration map for reproducible offline inference.
    model_dir.mkdir(parents=True, exist_ok=True)
    artifact_path = model_dir / "pulse_customer_propensity_user_dataset_v1.joblib"
    model_card_path = model_dir / "model_card.json"
    joblib.dump({"estimator": selected_model, "calibrator": calibrator, "features": FEATURES,
                 "model_name": selected, "label": LABEL, "dataset_split": "TRAIN_MERCHANT temporal TRAIN/VALIDATION",
                 "test_cutoff": sorted(test.cutoff_date.unique())[-1]}, artifact_path)
    file_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    model_card = {
        "model_name": "PULSE organic 28-day purchase propensity",
        "model_version": "user-dataset-1.0.0",
        "selected_family": selected,
        "artifact": artifact_path.name,
        "artifact_sha256": hashlib.sha256(artifact_path.read_bytes()).hexdigest(),
        "dataset_file": path.name,
        "dataset_sha256": file_hash,
        "dataset_synthetic": True,
        "feature_columns": FEATURES,
        "target": "At least one organic qualifying purchase in the next 28 days; not campaign uplift.",
        "split_policy": "TRAIN_MERCHANT + TRAIN for fitting; TRAIN_MERCHANT + VALIDATION for family selection and calibration; TRAIN_MERCHANT + TEST untouched for temporal reporting; HELD_OUT_MERCHANT + TEST for a separate merchant generalisation check.",
        "temporal_metrics": selected_test,
        "deterministic_baseline": baseline["pulse_deterministic"],
        "ship_gate": {"minimum_auc_gain": SHIP_AUC_GAIN, "maximum_ece": SHIP_MAX_ECE,
                      "auc_gain": gain, "auc_pass": gate_auc, "calibration_pass": gate_cal, "passed": gate},
        "demo_runtime_eligible": gate,
        "production_eligible": False,
        "decision": "DEMO_RANKING_AID_ONLY" if gate else "REJECTED_KEEP_DETERMINISTIC_RANKING",
        "note": "This dataset is explicitly synthetic. This artifact is never production eligible, never evidence of real merchant performance, and never used for causal campaign uplift.",
    }
    model_card_path.write_text(json.dumps(model_card, indent=2, default=float), encoding="utf-8")

    return {
        "task": "Organic customer purchase propensity in the next 28 days",
        "label": LABEL,
        "dataset": {"source": str(path.relative_to(data_dir.parent)), "synthetic": True,
                    "rows": int(len(df)), "customers": int(df.customer_id.nunique()),
                    "merchants": int(df.merchant_id.nunique()),
                    "train_cutoff": sorted(train.cutoff_date.unique()),
                    "validation_cutoff": sorted(valid.cutoff_date.unique()),
                    "test_cutoff": sorted(test.cutoff_date.unique()),
                    "train_rows": int(len(train)), "validation_rows": int(len(valid)),
                    "test_rows": int(len(test)), "heldout_merchant_test_rows": int(len(heldout_test)),
                    "train_positive_rate": round(float(y_train.mean()), 4),
                    "validation_positive_rate": round(float(y_valid.mean()), 4),
                    "test_positive_rate": round(float(y_test.mean()), 4),
                    "train_merchants": sorted(train.merchant_id.unique()),
                    "heldout_merchants": sorted(heldout_test.merchant_id.unique())},
        "features": FEATURES,
        "validation_results": {n: r.get("validation", r) for n, r in results.items()},
        "temporal_test_results": {n: r.get("temporal_test_raw", r) for n, r in results.items()},
        "deterministic_baselines": baseline,
        "selected_model": selected,
        "selected_temporal_test": selected_test,
        "merchant_heldout_test": {"selected_model": selected, "trained_merchants_only": True,
                                  "model": heldout_metric, "deterministic_baseline": heldout_baseline},
        "promotion_decision": {"gate": {"minimum_auc_gain": SHIP_AUC_GAIN, "maximum_ece": SHIP_MAX_ECE,
                                           "actual_auc_gain": gain, "actual_ece": ece},
                               "passed": gate, "demo_runtime_eligible": gate,
                               "production_eligible": False,
                               "decision": "DEMO_RANKING_AID_ONLY" if gate else "KEEP_DETERMINISTIC_RANKING"},
        "artifact": str(artifact_path.relative_to(model_dir.parents[1])),
    }


def _spend_regression(data_dir: Path) -> dict[str, Any]:
    from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
    from sklearn.impute import SimpleImputer
    from sklearn.compose import ColumnTransformer
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import OneHotEncoder
    from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
    from sklearn.base import clone

    df = pd.read_csv(data_dir / "customer_behavior_snapshots.csv")
    train = df[(df.temporal_split == "TRAIN") & (df.merchant_split == "TRAIN_MERCHANT")]
    valid = df[(df.temporal_split == "VALIDATION") & (df.merchant_split == "TRAIN_MERCHANT")]
    test = df[(df.temporal_split == "TEST") & (df.merchant_split == "TRAIN_MERCHANT")]
    numeric = Pipeline([("imputer", SimpleImputer(strategy="median", add_indicator=True))])
    cat = Pipeline([("imputer", SimpleImputer(strategy="most_frequent")),
                    ("ohe", OneHotEncoder(handle_unknown="ignore", sparse_output=False))])
    prep = ColumnTransformer([("num", numeric, NUMERIC_FEATURES), ("cat", cat, CATEGORICAL_FEATURES)], sparse_threshold=0.0)
    models = {
        "hist_gradient_boosting": Pipeline([("prep", prep), ("model", HistGradientBoostingRegressor(
            max_iter=140, learning_rate=0.05, max_leaf_nodes=15, l2_regularization=4.0,
            min_samples_leaf=40, random_state=SEED))]),
        "random_forest": Pipeline([("prep", prep), ("model", RandomForestRegressor(
            n_estimators=100, max_depth=10, min_samples_leaf=20, max_features=0.8,
            n_jobs=1, random_state=SEED))]),
    }
    ytr = np.log1p(train.target_spend_next_28d_paise.clip(lower=0).to_numpy(float))
    yv = valid.target_spend_next_28d_paise.clip(lower=0).to_numpy(float)
    yt = test.target_spend_next_28d_paise.clip(lower=0).to_numpy(float)
    reports = {}
    fitted = {}
    for name, template in models.items():
        try:
            model = clone(template).fit(train[FEATURES], ytr)
            pred = np.expm1(np.maximum(model.predict(valid[FEATURES]), 0))
            reports[name] = {"validation_mae_paise": round(float(mean_absolute_error(yv, pred)), 2)}
            fitted[name] = model
        except Exception as exc:
            reports[name] = {"status": "FAILED", "error": f"{type(exc).__name__}: {exc}"}
    candidates = [n for n, r in reports.items() if r.get("status") != "FAILED"]
    if not candidates:
        return {"status": "NOT_EVALUATED", "reason": "No regression model completed"}
    best = min(candidates, key=lambda n: reports[n]["validation_mae_paise"])
    pred = np.expm1(np.maximum(fitted[best].predict(test[FEATURES]), 0))
    median_pred = np.full_like(yt, float(np.median(train.target_spend_next_28d_paise)))
    mean_pred = np.full_like(yt, float(np.mean(train.target_spend_next_28d_paise)))
    def score(y, p):
        return {"mae_paise": round(float(mean_absolute_error(y, p)), 2),
                "rmse_paise": round(float(np.sqrt(mean_squared_error(y, p))), 2),
                "r2": round(float(r2_score(y, p)), 4)}
    return {"task": "Customer spend in next 28 days (conditional amount forecast; not campaign uplift)",
            "selected_by_validation": best, "validation_results": reports,
            "temporal_test": {"model": score(yt, pred), "median_baseline": score(yt, median_pred),
                              "mean_baseline": score(yt, mean_pred)},
            "training_rows": int(len(train)), "validation_rows": int(len(valid)), "test_rows": int(len(test)),
            "limitations": "Synthetic merchant dataset. Long-tailed spend; inspect MAE/RMSE and merchant segments before using monetary recommendations."}


def _days_to_purchase(data_dir: Path) -> dict[str, Any]:
    from sklearn.ensemble import HistGradientBoostingRegressor
    from sklearn.impute import SimpleImputer
    from sklearn.compose import ColumnTransformer
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import OneHotEncoder
    from sklearn.metrics import mean_absolute_error, mean_squared_error

    df = pd.read_csv(data_dir / "customer_behavior_snapshots.csv")
    df = df[df.target_days_to_next_purchase_28d.notna()].copy()
    train = df[(df.temporal_split == "TRAIN") & (df.merchant_split == "TRAIN_MERCHANT")]
    valid = df[(df.temporal_split == "VALIDATION") & (df.merchant_split == "TRAIN_MERCHANT")]
    test = df[(df.temporal_split == "TEST") & (df.merchant_split == "TRAIN_MERCHANT")]
    if min(len(train), len(valid), len(test)) < 100:
        return {"status": "NOT_EVALUATED", "reason": "Insufficient purchaser labels in a time split"}
    num = Pipeline([("imputer", SimpleImputer(strategy="median", add_indicator=True))])
    cat = Pipeline([("imputer", SimpleImputer(strategy="most_frequent")), ("ohe", OneHotEncoder(handle_unknown="ignore", sparse_output=False))])
    prep = ColumnTransformer([("num", num, NUMERIC_FEATURES), ("cat", cat, CATEGORICAL_FEATURES)], sparse_threshold=0.0)
    model = Pipeline([("prep", prep), ("model", HistGradientBoostingRegressor(max_iter=120, learning_rate=0.05,
        max_leaf_nodes=15, l2_regularization=3.0, min_samples_leaf=35, random_state=SEED))])
    model.fit(train[FEATURES], train.target_days_to_next_purchase_28d.to_numpy(float))
    pred = np.clip(model.predict(test[FEATURES]), 0, 28)
    y = test.target_days_to_next_purchase_28d.to_numpy(float)
    baseline = np.full(len(y), float(train.target_days_to_next_purchase_28d.median()))
    return {"task": "Days to next purchase among customers who purchase in the next 28 days",
            "conditional_sample_only": True, "train_rows": int(len(train)), "validation_rows": int(len(valid)),
            "test_rows": int(len(test)), "test_mae_days": round(float(mean_absolute_error(y, pred)), 3),
            "median_baseline_mae_days": round(float(mean_absolute_error(y, baseline)), 3),
            "test_rmse_days": round(float(np.sqrt(mean_squared_error(y, pred))), 3),
            "note": "Conditional-on-purchase estimate only; it does not estimate the probability of purchase."}


def _sku_demand(data_dir: Path, model_dir: Path | None = None) -> dict[str, Any]:
    from sklearn.metrics import mean_absolute_error, mean_squared_error

    path = data_dir / "daily_sku_sales.csv"
    df = pd.read_csv(path, parse_dates=["sales_date"])
    if df.empty or pd.to_numeric(df["units_sold"], errors="coerce").fillna(0).sum() <= 0:
        return {"status": "DATA_QUALITY_BLOCK", "reason": "daily_sku_sales has no non-zero sales; rebuild from order_items before forecasting"}
    df = df.sort_values(["merchant_id", "sku", "sales_date"]).copy()
    group = df.groupby(["merchant_id", "sku"], sort=False)["units_sold"]
    for lag in (1, 7, 14, 28):
        df[f"lag_{lag}"] = group.shift(lag)
    df["mean_7"] = group.transform(lambda s: s.shift(1).rolling(7, min_periods=3).mean())
    df["mean_28"] = group.transform(lambda s: s.shift(1).rolling(28, min_periods=7).mean())
    df["dow"] = df.sales_date.dt.dayofweek.astype(str)
    promo_path = data_dir / "promotion_calendar.csv"
    df["promo_known"] = 0
    if promo_path.exists():
        promo = pd.read_csv(promo_path, parse_dates=["start_date", "end_date"])
        for r in promo.itertuples(index=False):
            mask = (df.merchant_id == r.merchant_id) & (df.sales_date >= r.start_date) & (df.sales_date <= r.end_date)
            df.loc[mask, "promo_known"] = 1
    df = df.dropna(subset=["lag_1", "lag_7", "lag_14", "lag_28", "mean_7", "mean_28"]).copy()
    dates = sorted(df.sales_date.unique())
    if len(dates) < 90:
        return {"status": "NOT_EVALUATED", "reason": "Insufficient daily history for temporal SKU forecast"}
    test_start = pd.Timestamp(max(dates) - pd.Timedelta(days=28))
    val_start = test_start - pd.Timedelta(days=28)
    train = df[df.sales_date < val_start]
    valid = df[(df.sales_date >= val_start) & (df.sales_date < test_start)]
    test = df[df.sales_date >= test_start]
    ncols = ["lag_1", "lag_7", "lag_14", "lag_28", "mean_7", "mean_28", "promo_known"]
    ccols = ["merchant_id", "sku", "category", "dow"]
    xcols = ncols + ccols
    models: dict[str, Any] = {}
    validation: dict[str, float] = {}
    # LightGBM handles the high-cardinality SKU/merchant/category columns natively.
    try:
        from lightgbm import LGBMRegressor
        xtrain = train[xcols].copy()
        xvalid = valid[xcols].copy()
        xtest = test[xcols].copy()
        for col in ccols:
            xtrain[col] = xtrain[col].astype("category")
            xvalid[col] = pd.Categorical(xvalid[col], categories=xtrain[col].cat.categories)
            xtest[col] = pd.Categorical(xtest[col], categories=xtrain[col].cat.categories)
        model = LGBMRegressor(n_estimators=220, learning_rate=0.035, max_depth=7, num_leaves=31,
                              min_child_samples=80, subsample=0.85, colsample_bytree=0.9,
                              reg_lambda=5.0, n_jobs=2, random_state=SEED, verbosity=-1)
        model.fit(xtrain, train.units_sold.to_numpy(float), categorical_feature=ccols)
        validation["lightgbm"] = float(mean_absolute_error(valid.units_sold, np.maximum(0, model.predict(xvalid))))
        models["lightgbm"] = (model, xtrain, xvalid, xtest)
    except Exception as exc:
        validation["lightgbm"] = float("inf")
        lightgbm_error = f"{type(exc).__name__}: {exc}"
    else:
        lightgbm_error = None

    # Fast fallback for environments without LightGBM; OrdinalEncoder only for tree splits.
    if not models:
        from sklearn.compose import ColumnTransformer
        from sklearn.ensemble import HistGradientBoostingRegressor
        from sklearn.impute import SimpleImputer
        from sklearn.pipeline import Pipeline
        from sklearn.preprocessing import OrdinalEncoder
        num = Pipeline([("imputer", SimpleImputer(strategy="median", add_indicator=True))])
        cat = Pipeline([("imputer", SimpleImputer(strategy="most_frequent")),
                        ("ordinal", OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1))])
        prep = ColumnTransformer([("num", num, ncols), ("cat", cat, ccols)], sparse_threshold=0.0)
        fallback = Pipeline([("prep", prep), ("model", HistGradientBoostingRegressor(
            max_iter=70, learning_rate=0.05, max_leaf_nodes=15, l2_regularization=4.0,
            min_samples_leaf=100, random_state=SEED))])
        fallback.fit(train[xcols], train.units_sold.to_numpy(float))
        validation["hist_gradient_boosting_fallback"] = float(mean_absolute_error(
            valid.units_sold, np.maximum(0, fallback.predict(valid[xcols]))))
        models["hist_gradient_boosting_fallback"] = (fallback, train[xcols], valid[xcols], test[xcols])

    best_name = min(validation, key=validation.get)
    model, xtrain, _, _ = models[best_name]
    pred = np.maximum(0, model.predict(models[best_name][3]))
    forecast_artifact = None
    forecast_card = None
    if model_dir is not None and best_name == "lightgbm":
        # Evaluation above remains strictly train -> validation -> untouched test. After
        # final metrics are recorded, refit an inference artifact on all observed history
        # so a demo forecast is current through the dataset end date.
        from lightgbm import LGBMRegressor
        model_dir.mkdir(parents=True, exist_ok=True)
        forecast_artifact = model_dir / "pulse_sku_demand_user_dataset_v1.joblib"
        forecast_card = model_dir / "model_card.json"
        final_x = df[xcols].copy()
        for col in ccols:
            final_x[col] = final_x[col].astype("category")
        inference_model = LGBMRegressor(n_estimators=220, learning_rate=0.035, max_depth=7, num_leaves=31,
            min_child_samples=80, subsample=0.85, colsample_bytree=0.9, reg_lambda=5.0,
            n_jobs=2, random_state=SEED, verbosity=-1)
        inference_model.fit(final_x, df.units_sold.to_numpy(float), categorical_feature=ccols)
        import joblib
        category_values = {col: [str(v) for v in final_x[col].cat.categories] for col in ccols}
        joblib.dump({"model": inference_model, "model_type": best_name, "numeric_columns": ncols,
                     "categorical_columns": ccols, "feature_columns": xcols,
                     "category_values": category_values, "training_through": str(df.sales_date.max().date()),
                     "training_rows": int(len(df)), "fit_policy": "REFIT_AFTER_UNTOUCHED_TEMPORAL_EVALUATION",
                     "dataset_synthetic": True}, forecast_artifact)
    y = test.units_sold.to_numpy(float)
    seasonal = test.lag_7.to_numpy(float)
    avg = test.mean_7.to_numpy(float)
    def metrics(actual, forecast):
        return {"mae_units_per_sku_day": round(float(mean_absolute_error(actual, forecast)), 4),
                "rmse_units_per_sku_day": round(float(np.sqrt(mean_squared_error(actual, forecast))), 4),
                "wape": round(float(np.abs(actual - forecast).sum() / max(np.abs(actual).sum(), 1.0)), 4)}
    report = {"task": "Daily SKU unit-demand forecasting; lag features use past sales only; promotions are known calendar inputs",
              "selected_by_validation": best_name, "validation_mae": round(validation[best_name], 4),
              "temporal_test_rows": int(len(test)), "temporal_test_dates": [str(test.sales_date.min().date()), str(test.sales_date.max().date())],
              "temporal_test": {"model": metrics(y, pred), "seasonal_naive_7d": metrics(y, seasonal),
                                "moving_average_7d": metrics(y, avg)},
              "training_rows": int(len(train)), "validation_rows": int(len(valid)),
              "units_sold_total": int(df.units_sold.sum()),
              "limitations": "Synthetic SKU data; daily per-SKU errors can be large for intermittent products. Forecasts are directional and must be reconciled with inventory and lead times."}
    if lightgbm_error:
        report["lightgbm_status"] = lightgbm_error
    if forecast_artifact is not None and forecast_card is not None:
        import hashlib
        card = {"model_name": "PULSE SKU daily unit-demand forecast", "model_version": "user-dataset-1.0.0",
                "model_family": best_name, "artifact": forecast_artifact.name,
                "artifact_sha256": hashlib.sha256(forecast_artifact.read_bytes()).hexdigest(),
                "dataset_file": path.name, "dataset_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "dataset_synthetic": True, "features": xcols,
                "split_policy": "Validation-selected on prior chronological period; final later 28-day temporal test was untouched. After evaluation, inference artifact was refit on all observed history.",
                "training_through": str(df.sales_date.max().date()), "training_rows": int(len(df)),
                "fit_policy": "REFIT_AFTER_UNTOUCHED_TEMPORAL_EVALUATION",
                "temporal_test": report["temporal_test"], "seasonal_naive": report["temporal_test"]["seasonal_naive_7d"],
                "demo_runtime_eligible": bool(report["temporal_test"]["model"]["mae_units_per_sku_day"] < report["temporal_test"]["seasonal_naive_7d"]["mae_units_per_sku_day"]),
                "production_eligible": False,
                "note": "Synthetic SKU demand demonstration only. Verify stock, inbound, supplier lead time and promotions before real replenishment decisions."}
        forecast_card.write_text(json.dumps(card, indent=2), encoding="utf-8")
        try:
            report["runtime_artifact"] = str(forecast_artifact.relative_to(data_dir.parents[1]))
        except ValueError:          # evaluation written outside the project (tests / ad-hoc output folder)
            report["runtime_artifact"] = str(forecast_artifact)
        report["runtime_demo_eligible"] = card["demo_runtime_eligible"]
        report["production_eligible"] = False
    return report


def _campaign_diagnostics(data_dir: Path) -> dict[str, Any]:
    assignments = pd.read_csv(data_dir / "campaign_assignments.csv")
    outcomes = pd.read_csv(data_dir / "campaign_customer_outcomes.csv")
    if not assignments.randomized.astype(bool).all():
        raise ValueError("Campaign sample contains non-randomized assignments; simulation diagnostic refused")
    joined = assignments.merge(outcomes, on=["campaign_id", "merchant_id", "customer_id", "arm"], how="inner", validate="one_to_one")
    rows = []
    for (merchant, campaign), g in joined.groupby(["merchant_id", "campaign_id"]):
        t, c = g[g.arm == "TREATMENT"], g[g.arm == "HOLDOUT"]
        if t.empty or c.empty:
            continue
        rows.append({"merchant_id": merchant, "campaign_id": campaign, "treatment_n": int(len(t)),
                     "holdout_n": int(len(c)), "treatment_conversion_rate": round(float(t.converted_within_14d.mean()), 4),
                     "holdout_conversion_rate": round(float(c.converted_within_14d.mean()), 4),
                     "conversion_difference_pp": round(float((t.converted_within_14d.mean() - c.converted_within_14d.mean()) * 100), 3),
                     "treatment_net_contribution_mean_paise": round(float(t.net_contribution_paise.mean()), 2),
                     "holdout_net_contribution_mean_paise": round(float(c.net_contribution_paise.mean()), 2),
                     "net_contribution_difference_paise_per_assigned_customer": round(float(t.net_contribution_paise.mean() - c.net_contribution_paise.mean()), 2),
                     "data_mode": "SYNTHETIC_SIMULATION_ONLY"})
    return {"campaigns_evaluated": len(rows), "assignment_rows": int(len(assignments)),
            "outcome_rows": int(len(outcomes)), "randomized_assignments": bool(assignments.randomized.astype(bool).all()),
            "joined_one_to_one": bool(len(joined) == len(assignments) == len(outcomes)),
            "campaigns": rows,
            "warning": "These are simulated randomized examples, not real campaign impact. Do not load into campaign_outcome_feedback, do not claim realised merchant uplift, and never tune ML propensity on this table."}


def run_dataset(project_root: Path, docs_dir: Path, models_root: Path | None = None) -> dict[str, Any]:
    """Evaluate on the installed dataset. Artifacts go to backend/models only when the report goes to the project's
    own docs/ folder (the CLI path). Any other output folder (tests, ad-hoc runs) gets its own models/ sub-folder,
    so running the evaluation never silently replaces the shipped, documented artifacts."""
    data_dir = project_root / "backend" / "data" / DATA_DIR_NAME
    if models_root is None:
        project_docs = (project_root / "docs").resolve()
        models_root = (project_root / "backend" / "models") if Path(docs_dir).resolve() == project_docs else Path(docs_dir) / "models"
    manifest_path = data_dir / "dataset_manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"No expanded PULSE AI Merchant dataset at {data_dir}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not manifest.get("synthetic", False):
        raise ValueError("Dataset manifest must explicitly mark this dataset synthetic")
    model_dir = models_root / "dataset_propensity"
    report = {
        "dataset": {"name": manifest.get("dataset_name"), "version": manifest.get("version"),
                    "synthetic": True, "merchant_count": manifest.get("merchant_count"),
                    "customer_count": manifest.get("customer_count"),
                    "purchase_ledger_rows": manifest.get("purchase_ledger_rows"),
                    "history_start": manifest.get("history_start"), "history_end": manifest.get("history_end")},
        "propensity": _propensity(data_dir, model_dir),
        "future_spend": _spend_regression(data_dir),
        "time_to_next_purchase": _days_to_purchase(data_dir),
        "sku_demand": _sku_demand(data_dir, models_root / "sku_demand_forecast"),
        "campaign_simulation_diagnostics": _campaign_diagnostics(data_dir),
        "churn": {"status": "NOT_EVALUABLE_FOR_PROMOTION",
                  "reason": "target_churn_next_60d is only populated for the TRAIN cutoff; VALIDATION and TEST have no 60-day labels. A valid held-out churn evaluation cannot be performed with this dataset's available outcome horizon."},
        "guardrails": {"all_target_columns_excluded_from_features": True,
                       "temporal_validation_and_test_untouched": True,
                       "merchant_heldout_test_separate": True,
                       "campaign_simulation_excluded_from_model_training": True,
                       "demo_feedback_table_excluded": True,
                       "dataset_is_synthetic": True},
    }
    docs_dir.mkdir(parents=True, exist_ok=True)
    (docs_dir / "ml_evaluation_user_dataset.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    (docs_dir / "ML_EVALUATION_USER_DATASET.md").write_text(render_markdown(report), encoding="utf-8")
    # Maintain conventional ML report paths so the dashboard/team always sees the active dataset.
    (docs_dir / "ml_evaluation.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    (docs_dir / "ML_EVALUATION.md").write_text(render_markdown(report), encoding="utf-8")
    return report


def render_markdown(r: dict[str, Any]) -> str:
    p = r["propensity"]
    test = p["selected_temporal_test"]
    base = p["deterministic_baselines"]["pulse_deterministic"]
    held = p["merchant_heldout_test"]
    decision = p["promotion_decision"]
    lines = [
        "# PULSE — ML evaluation (user-provided AI Merchant dataset)", "",
        "> All records are synthetic demonstration data. These results are not real merchant performance.", "",
        "## Dataset and protocol", "",
        f"- Dataset: {r['dataset']['name']} v{r['dataset']['version']}; {r['dataset']['customer_count']:,} customers, {r['dataset']['merchant_count']} merchants, one-year purchase history.",
        f"- Snapshot rows: {p['dataset']['rows']:,}; model features are as-of-cutoff behavioural fields only.",
        f"- Temporal fit/validation/test rows: {p['dataset']['train_rows']:,} / {p['dataset']['validation_rows']:,} / {p['dataset']['test_rows']:,}; each temporal split restricted to the eight TRAIN_MERCHANT merchants.",
        f"- Separate unseen-merchant test: {p['dataset']['heldout_merchant_test_rows']:,} rows across {len(p['dataset']['heldout_merchants'])} merchants.",
        "- Future `target_...` fields were excluded from input features. Campaign outcome tables and DEMO feedback are not model inputs.", "",
        "## 1. Customer organic purchase propensity", "",
        "Target: at least one qualifying organic purchase in the 28 days after the snapshot cutoff. This predicts who may buy anyway; it is not campaign uplift.", "",
        "### Validation model comparison", "",
        "| Model | Validation ROC-AUC | Validation PR-AUC |", "|---|---:|---:|"]
    for name, m in p["validation_results"].items():
        if "roc_auc" in m:
            lines.append(f"| {name} | {m['roc_auc']:.4f} | {m['pr_auc']:.4f} |")
        else:
            lines.append(f"| {name} | FAILED | — |")
    lines += ["", f"Validation selected: **{p['selected_model']}**. The final temporal TEST was not used for selection.", "",
              "### Untouched temporal test", "",
              "| Metric | Selected model | Deterministic PULSE baseline |", "|---|---:|---:|"]
    for key, label in [("roc_auc", "ROC-AUC"), ("pr_auc", "PR-AUC"), ("accuracy_at_0_5", "Accuracy @ 0.5"),
                       ("precision_at_20pct", "Precision@20%"), ("recall_at_20pct", "Recall@20%"),
                       ("f1_at_20pct", "F1@20%"), ("brier", "Brier score")]:
        mv = test.get(key)
        bv = base.get(key)
        lines.append(f"| {label} | {mv if mv is not None else '—'} | {bv if bv is not None else 'ranking only'} |")
    lines += ["", f"Calibration ECE: **{test['ece']:.4f}**. AUC gain over deterministic baseline: **{decision['gate']['actual_auc_gain']:.4f}**.",
              f"Promotion gate (AUC gain ≥ {SHIP_AUC_GAIN:.2f} and ECE ≤ {SHIP_MAX_ECE:.2f}): **{'PASS' if decision['passed'] else 'FAIL'}**.",
              f"Decision: **{decision['decision']}**. Synthetic model production eligible: **No**.", "",
              "### Separate merchant-held-out test", "",
              f"- Selected model on four unseen merchants: ROC-AUC {held['model']['roc_auc']:.4f}, PR-AUC {held['model']['pr_auc']:.4f}, ECE {held['model']['ece']:.4f}.",
              f"- Deterministic baseline: ROC-AUC {held['deterministic_baseline']['roc_auc']:.4f}, PR-AUC {held['deterministic_baseline']['pr_auc']:.4f}.",
              "- This is a separate transportability diagnostic, not merged into the temporal test.", "",
              "## 2. Future spend", "",
              f"Validation-selected model: {r['future_spend'].get('selected_by_validation', 'not evaluated')}.",
              f"Test MAE: ₹{r['future_spend'].get('temporal_test', {}).get('model', {}).get('mae_paise', 0)/100:,.2f}; median baseline MAE ₹{r['future_spend'].get('temporal_test', {}).get('median_baseline', {}).get('mae_paise', 0)/100:,.2f}.",
              "This is a noisy, long-tailed customer spend forecast, not a profit estimate.", "",
              "## 3. Time to next purchase", "",
              f"Conditional test MAE: {r['time_to_next_purchase'].get('test_mae_days', 'N/A')} days; median baseline MAE {r['time_to_next_purchase'].get('median_baseline_mae_days', 'N/A')} days.",
              "This is evaluated only among customers who did purchase within the 28-day horizon.", "",
              "## 4. Product demand forecast", "",
              f"Validation-selected SKU model: {r['sku_demand'].get('selected_by_validation', 'not evaluated')}."]
    for n, m in r["sku_demand"].get("temporal_test", {}).items():
        lines.append(f"- {n}: MAE {m['mae_units_per_sku_day']:.4f} units/SKU/day; WAPE {m['wape']:.4f}.")
    lines += ["", "## 5. Churn", "", r["churn"]["reason"], "", "## 6. Campaign simulation diagnostics", "",
              f"{r['campaign_simulation_diagnostics']['campaigns_evaluated']} simulated randomized campaigns and {r['campaign_simulation_diagnostics']['assignment_rows']:,} assignments were checked.",
              r["campaign_simulation_diagnostics"]["warning"], "",
              "## Guardrails", "", "- No target/future fields used as model inputs.",
              "- Temporal and merchant-held-out tests remain separate.",
              "- Organic propensity is not campaign uplift.",
              "- No synthetic campaign result is imported into PULSE's eligible campaign-feedback learning table.",
              "- A model trained on synthetic data is not production eligible; real merchant data and permissioned validation are required.", ""]
    return "\n".join(lines)
