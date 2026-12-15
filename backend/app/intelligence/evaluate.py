"""Offline evaluation of P2 intelligence on P1's own data, with strict chronological separation.

Run:  python -m app.cli evaluate-ml        (writes docs/ML_EVALUATION.md and docs/ml_evaluation.json)

1. Purchase-propensity ranking ("who buys in the next 28 days without any campaign?").
   Features are computed by P1's code AS OF each cutoff, using only purchases on or before the cutoff.
   Labels come strictly after the cutoff. Train cutoffs precede the test cutoff; no row leaks across.
2. Daily demand forecasting (P1 merchant daily qualifying purchases), rolling-origin backtest.

SHIP RULE (fixed before looking at results): a trained model replaces the deterministic score only if
test AUC improves by >= 0.02 AND expected calibration error <= 0.05. Otherwise the deterministic engine ships.
"""
from __future__ import annotations

import json
import math
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from ..p1_bridge import p1_feature_pack
from . import forecast as fc
from .scoring import propensity_rank_score

HORIZON = 28
SHIP_AUC_GAIN = 0.02
SHIP_MAX_ECE = 0.05
FEATURES = ["recency_filled", "never_bought", "frequency_90d", "purchases_last_30d", "purchases_current_28d",
            "purchases_previous_28d", "log_monetary_90d", "qualifying_purchase_count", "tenure_filled",
            "trend_DECLINING", "trend_INCREASING", "trend_STABLE", "trend_NEW_ACTIVITY"]


def _load(p1_dir: Path):
    proc = p1_dir / "data" / "processed"
    ledger = pd.read_csv(proc / "purchase_ledger.csv")
    ledger["purchase_date"] = pd.to_datetime(ledger["purchase_date"]).dt.date
    customers = pd.read_csv(proc / "customers_clean.csv")
    analysis = date.fromisoformat(json.loads((p1_dir / "data" / "segments" / "segment_summaries.json")
                                             .read_text())["analysis_date"])
    return ledger, customers, analysis


def _frame(p1_dir: Path, ledger: pd.DataFrame, customers: pd.DataFrame, cutoff: date) -> pd.DataFrame:
    parts = []
    for mid, cust in customers.groupby("merchant_id"):
        led = ledger[ledger["merchant_id"] == mid]
        rows = led[["customer_id", "purchase_date", "gross_paise", "refunded_paise", "reversed_paise",
                    "is_qualifying"]].to_dict("records")
        crow = cust.rename(columns={"customer_created_at": "customer_created_at"})[
            ["customer_id", "customer_created_at", "consent_status", "opt_out_status", "customer_status",
             "customer_dq_flag"]].to_dict("records")
        f = p1_feature_pack(p1_dir, mid, rows, crow, cutoff)
        future = led[(led["purchase_date"] > cutoff) & (led["purchase_date"] <= cutoff + timedelta(days=HORIZON))
                     & (led["is_qualifying"])]
        f["label"] = f["customer_id"].isin(set(future["customer_id"])).astype(int)
        f["merchant_id"] = mid
        parts.append(f)
    df = pd.concat(parts, ignore_index=True)
    rec = pd.to_numeric(df["recency_days"], errors="coerce")
    df["never_bought"] = rec.isna().astype(int)
    df["recency_filled"] = rec.fillna(365)
    df["tenure_filled"] = pd.to_numeric(df["tenure_days"], errors="coerce").fillna(0)
    df["log_monetary_90d"] = np.log1p(pd.to_numeric(df["monetary_net_90d_paise"], errors="coerce").fillna(0))
    for t in ("DECLINING", "INCREASING", "STABLE", "NEW_ACTIVITY"):
        df[f"trend_{t}"] = (df["activity_trend"] == t).astype(int)
    for col in ("frequency_90d", "purchases_last_30d", "purchases_current_28d", "purchases_previous_28d",
                "qualifying_purchase_count"):
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)
    df["cutoff"] = cutoff.isoformat()
    return df


def _topk(y: np.ndarray, s: np.ndarray, frac: float = 0.2) -> dict:
    k = max(1, int(round(len(s) * frac)))
    order = np.argsort(-s, kind="stable")[:k]
    tp = int(y[order].sum())
    precision = tp / k
    recall = tp / max(int(y.sum()), 1)
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"k": k, "precision": round(precision, 4), "recall": round(recall, 4), "f1": round(f1, 4)}


def _ece(y: np.ndarray, p: np.ndarray, bins: int = 10) -> tuple[float, list[dict]]:
    edges = np.linspace(0, 1, bins + 1)
    rows, ece = [], 0.0
    for i in range(bins):
        m = (p >= edges[i]) & (p < edges[i + 1] if i < bins - 1 else p <= edges[i + 1])
        if m.sum() == 0:
            continue
        conf, acc = float(p[m].mean()), float(y[m].mean())
        ece += m.sum() / len(p) * abs(conf - acc)
        rows.append({"bin": f"{edges[i]:.1f}-{edges[i+1]:.1f}", "n": int(m.sum()), "mean_predicted": round(conf, 4),
                     "observed_rate": round(acc, 4)})
    return float(round(float(ece), 4)), rows


def _candidate_models(seed: int = 42) -> dict[str, object]:
    """Return comparable model families. XGBoost/LightGBM are optional extras."""
    from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingClassifier, RandomForestClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    models: dict[str, object] = {
        "logistic_regression": make_pipeline(StandardScaler(), LogisticRegression(max_iter=1500, class_weight="balanced")),
        "random_forest": RandomForestClassifier(
            n_estimators=220, max_depth=9, min_samples_leaf=12, max_features="sqrt",
            class_weight="balanced_subsample", n_jobs=1, random_state=seed,
        ),
        "extra_trees": ExtraTreesClassifier(
            n_estimators=220, max_depth=10, min_samples_leaf=10, max_features="sqrt",
            class_weight="balanced", n_jobs=1, random_state=seed,
        ),
        "hist_gradient_boosting": HistGradientBoostingClassifier(
            max_iter=220, learning_rate=0.04, max_leaf_nodes=15, l2_regularization=4.0,
            min_samples_leaf=30, random_state=seed,
        ),
    }
    try:
        from xgboost import XGBClassifier
        models["xgboost"] = XGBClassifier(
            n_estimators=320, max_depth=3, learning_rate=0.035, subsample=0.85,
            colsample_bytree=0.85, min_child_weight=12, reg_lambda=5.0,
            objective="binary:logistic", eval_metric="logloss", n_jobs=1,
            random_state=seed, verbosity=0,
        )
    except Exception:
        pass
    try:
        from lightgbm import LGBMClassifier
        models["lightgbm"] = LGBMClassifier(
            n_estimators=320, max_depth=4, num_leaves=15, learning_rate=0.035,
            min_child_samples=30, subsample=0.85, colsample_bytree=0.85,
            reg_lambda=5.0, class_weight="balanced", n_jobs=2,
            random_state=seed, verbosity=-1,
        )
    except Exception:
        pass
    return models


def _binary_metrics(y: np.ndarray, score: np.ndarray) -> dict:
    from sklearn.metrics import accuracy_score, average_precision_score, roc_auc_score
    return {
        "auc": round(float(roc_auc_score(y, score)), 4),
        "average_precision": round(float(average_precision_score(y, score)), 4),
        "accuracy_at_0_5": round(float(accuracy_score(y, score >= 0.5)), 4),
        "top20": _topk(y, score),
    }


def _temporal_calibration_splits(train: pd.DataFrame) -> list[tuple[np.ndarray, np.ndarray]]:
    """Build forward-only calibration folds from the ordered 28-day snapshots."""
    groups = list(train.groupby("cutoff", sort=True).indices.values())
    if len(groups) < 2:
        return []
    offsets: list[np.ndarray] = []
    cursor = 0
    # groupby.indices returns positional indices relative to the original frame.
    for indices in groups:
        offsets.append(np.asarray(indices, dtype=int))
    folds = []
    for i in range(1, len(offsets)):
        fit_idx = np.concatenate(offsets[:i])
        cal_idx = offsets[i]
        if len(fit_idx) and len(cal_idx):
            folds.append((fit_idx, cal_idx))
    return folds


def evaluate_propensity(p1_dir: Path) -> dict:
    """Compare ML families on a locked temporal test plus merchant-held-out diagnostics.

    Model-family selection uses the final training snapshot as validation. The latest
    snapshot is untouched until final reporting. Calibration folds are forward-only.
    """
    from sklearn.calibration import CalibratedClassifierCV
    from sklearn.metrics import brier_score_loss

    ledger, customers, analysis = _load(p1_dir)
    test_cut = analysis - timedelta(days=HORIZON)
    # Chronological order is important for the forward-only validation/calibration folds.
    train_cuts = sorted(test_cut - timedelta(days=HORIZON * k) for k in (1, 2, 3))
    test = _frame(p1_dir, ledger, customers, test_cut)
    train = pd.concat([_frame(p1_dir, ledger, customers, c) for c in train_cuts], ignore_index=True)
    train = train.sort_values(["cutoff", "merchant_id", "customer_id"]).reset_index(drop=True)
    y_tr, y_te = train["label"].to_numpy(dtype=int), test["label"].to_numpy(dtype=int)
    x_tr, x_te = train[FEATURES], test[FEATURES]

    # Validation: fit only on the first two historical snapshots, score the third.
    validation_cut = train_cuts[-1].isoformat()
    val_train = train[train["cutoff"] < validation_cut]
    val = train[train["cutoff"] == validation_cut]
    model_templates = _candidate_models()
    validation_results: dict[str, dict] = {}
    selected_name: str | None = None
    selected_key = (-1.0, -1.0)
    for name, template in model_templates.items():
        try:
            estimator = __import__("sklearn.base", fromlist=["clone"]).clone(template)
            estimator.fit(val_train[FEATURES], val_train["label"].to_numpy(dtype=int))
            vp = estimator.predict_proba(val[FEATURES])[:, 1]
            metrics = _binary_metrics(val["label"].to_numpy(dtype=int), vp)
            validation_results[name] = metrics
            key = (metrics["auc"], metrics["average_precision"])
            if key > selected_key:
                selected_key, selected_name = key, name
        except Exception as exc:
            validation_results[name] = {"status": "FAILED", "error": f"{type(exc).__name__}: {exc}"}

    if selected_name is None:
        raise RuntimeError("No propensity model could be trained on the historical validation split")

    models: dict[str, dict] = {
        "recency_baseline": {"score": -test["recency_filled"].to_numpy(), "prob": None},
        "pulse_deterministic": {"score": propensity_rank_score(test).to_numpy(), "prob": None},
    }
    results: dict[str, dict] = {}
    calibration_folds = _temporal_calibration_splits(train)
    for name, template in model_templates.items():
        try:
            estimator = __import__("sklearn.base", fromlist=["clone"]).clone(template)
            estimator.fit(x_tr, y_tr)
            raw = estimator.predict_proba(x_te)[:, 1]
            calibrated = None
            calibrator = None
            calibration_status = "RAW_UNCALIBRATED"
            if calibration_folds:
                try:
                    cal = CalibratedClassifierCV(
                        estimator=__import__("sklearn.base", fromlist=["clone"]).clone(template),
                        method="sigmoid", cv=calibration_folds, ensemble=True,
                    )
                    cal.fit(x_tr, y_tr)
                    calibrator = cal
                    calibrated = cal.predict_proba(x_te)[:, 1]
                    calibration_status = "FORWARD_TEMPORAL_SIGMOID"
                except Exception as cal_exc:
                    calibration_status = f"CALIBRATION_FAILED: {type(cal_exc).__name__}: {cal_exc}"
            prob = calibrated if calibrated is not None else raw
            ece, table = _ece(y_te, prob)
            r = _binary_metrics(y_te, raw)
            r.update({
                "auc_calibrated": round(float(__import__("sklearn.metrics", fromlist=["roc_auc_score"]).roc_auc_score(y_te, prob)), 4),
                "brier": round(float(brier_score_loss(y_te, prob)), 4),
                "ece": ece,
                "calibration_method": calibration_status,
                "calibration": table,
                "validation": validation_results.get(name),
            })
            results[name] = r
            models[name] = {"score": raw, "prob": prob, "estimator": estimator,
                            "calibrator": calibrator}
        except Exception as exc:
            results[name] = {"status": "FAILED", "error": f"{type(exc).__name__}: {exc}",
                             "validation": validation_results.get(name)}

    # Baselines are scored with the exact same untouched temporal test rows.
    from sklearn.metrics import average_precision_score, roc_auc_score
    lapsed = (test["segment_key"] == "LAPSED").to_numpy()
    for name in ("recency_baseline", "pulse_deterministic"):
        s = models[name]["score"]
        results[name] = {
            **_binary_metrics(y_te, s),
            "lapsed_only_auc": round(float(roc_auc_score(y_te[lapsed], s[lapsed])), 4)
            if lapsed.any() and 0 < y_te[lapsed].sum() < lapsed.sum() else None,
            "brier": None, "ece": None, "calibration_method": "NOT_APPLICABLE_RANKING_SCORE",
        }

    # Lapsed-only AUC and merchant-held-out robustness are diagnostics, not tuning targets.
    for name in list(results):
        if name in ("recency_baseline", "pulse_deterministic") or results[name].get("status") == "FAILED":
            continue
        score = models[name]["score"]
        results[name]["lapsed_only_auc"] = round(float(roc_auc_score(y_te[lapsed], score[lapsed])), 4) \
            if lapsed.any() and 0 < y_te[lapsed].sum() < lapsed.sum() else None

    # Error analysis for the deterministic engine at the merchant's top-20% targeting budget.
    base = results["pulse_deterministic"]
    base_score = models["pulse_deterministic"]["score"]
    k = base["top20"]["k"]
    flagged = np.zeros(len(base_score), dtype=bool)
    flagged[np.argsort(-base_score, kind="stable")[:k]] = True
    fp = test[flagged & (y_te == 0)]["segment_key"].value_counts().to_dict()
    fn = test[~flagged & (y_te == 1)]["segment_key"].value_counts().to_dict()

    # Leave-one-merchant-out temporal check for the validation-selected family.
    from sklearn.base import clone
    heldout: dict[str, dict] = {}
    for mid in sorted(test["merchant_id"].unique()):
        mtrain = train[train["merchant_id"] != mid]
        mtest = test[test["merchant_id"] == mid]
        if mtrain.empty or mtest.empty or mtest["label"].nunique() < 2:
            heldout[mid] = {"status": "INSUFFICIENT_CLASS_VARIATION"}
            continue
        try:
            est = clone(model_templates[selected_name])
            est.fit(mtrain[FEATURES], mtrain["label"].to_numpy(dtype=int))
            mp = est.predict_proba(mtest[FEATURES])[:, 1]
            heldout[mid] = {"rows": int(len(mtest)), **_binary_metrics(mtest["label"].to_numpy(dtype=int), mp)}
        except Exception as exc:
            heldout[mid] = {"status": "FAILED", "error": f"{type(exc).__name__}: {exc}"}

    # Selection is based on validation, never on the final test set.
    selected = results.get(selected_name, {})
    ship = bool(selected.get("status") != "FAILED" and selected.get("auc", 0) - base["auc"] >= SHIP_AUC_GAIN
                 and selected.get("ece", 1) is not None and selected.get("ece", 1) <= SHIP_MAX_ECE)
    # Persist the P1-trained candidate and its model card, even when it is rejected.
    # This is an auditable experiment artifact, not a production model registry entry.
    from pathlib import Path
    import joblib
    candidate_dir = Path(p1_dir).parent / "backend" / "models" / "candidates"
    candidate_dir.mkdir(parents=True, exist_ok=True)
    candidate_name = f"pulse_organic_propensity_{selected_name}_candidate_v0_1_0.joblib"
    candidate_path = candidate_dir / candidate_name
    candidate_object = models[selected_name].get("calibrator") or models[selected_name]["estimator"]
    joblib.dump(candidate_object, candidate_path)
    candidate_card = {
        "model_name": "PULSE organic purchase propensity candidate",
        "model_version": "candidate-0.1.0",
        "selected_model_family": selected_name,
        "features": FEATURES,
        "target": "at least one qualifying purchase in the next 28 days without a campaign",
        "training_data": "P1 processed synthetic purchase ledger + customer records",
        "training_rows": int(len(train)), "train_cutoffs": [c.isoformat() for c in train_cuts],
        "validation_cutoff": validation_cut, "test_cutoff": test_cut.isoformat(),
        "test_metrics": selected,
        "ship_gate": {"minimum_auc_gain": SHIP_AUC_GAIN, "maximum_ece": SHIP_MAX_ECE,
                      "passed": ship},
        "production_eligible": ship,
        "production_decision": "PROMOTABLE_PENDING_INTEGRATION_REVIEW" if ship else "REJECTED_KEEP_DETERMINISTIC_BASELINE",
        "note": "P1 data are synthetic. No real-merchant performance claim is possible. This artifact is never auto-loaded by production APIs.",
    }
    (candidate_dir / "model_card.json").write_text(json.dumps(candidate_card, indent=2, default=float), encoding="utf-8")
    return {
        "task": "Purchase in the next 28 days without a campaign (organic propensity)",
        "label_definition": "1 if the customer has >=1 qualifying purchase in (cutoff, cutoff+28d]",
        "dataset": {"source": "P1 processed purchase_ledger.csv + customers_clean.csv (synthetic)",
                    "merchants": int(customers["merchant_id"].nunique()),
                    "train_cutoffs": [c.isoformat() for c in train_cuts], "validation_cutoff": validation_cut,
                    "test_cutoff": test_cut.isoformat(), "train_rows": int(len(train)),
                    "validation_rows": int(len(val)), "test_rows": int(len(test)),
                    "train_positive_rate": round(float(y_tr.mean()), 4),
                    "validation_positive_rate": round(float(val["label"].mean()), 4),
                    "test_positive_rate": round(float(y_te.mean()), 4)},
        "methodology": "P1 features are computed as of each cutoff. Model-family selection uses only earlier snapshots and the final training snapshot is reserved for validation. The latest 28-day window is a temporal test. Forward-only sigmoid calibration and leave-one-merchant-out diagnostics are included.",
        "validation_results": validation_results,
        "results": results,
        "merchant_heldout": {"selected_model": selected_name, "folds": heldout},
        "candidate_artifact": str(candidate_path.relative_to(Path(p1_dir).parent)),
        "error_analysis": {"pulse_top20_false_positives_by_segment": fp,
                           "pulse_missed_buyers_by_segment": fn},
        "decision": {"best_trained_model": selected_name,
                     "validation_auc": selected_key[0], "validation_average_precision": selected_key[1],
                     "auc_gain_vs_deterministic": round(selected.get("auc", 0) - base["auc"], 4),
                     "best_trained_ece": selected.get("ece"), "ship_trained_model": ship,
                     "rule": f"ship only if temporal-test AUC gain >= {SHIP_AUC_GAIN} and ECE <= {SHIP_MAX_ECE}; validation selects the model family"},
    }


def evaluate_forecasting(p1_dir: Path) -> dict:
    daily = pd.read_csv(p1_dir / "data" / "features" / "merchant_daily_summary.csv")
    out = {}
    for mid, g in daily.groupby("merchant_id"):
        g = g[g["is_complete"]].sort_values("period")
        series = g["qualifying_purchases"].astype(float).tolist()
        # Validation picks the method; test reports it. Both are rolling-origin, horizon 7.
        val_series = series[:-28]
        val = {m: fc.rolling_backtest(val_series, m, 28) for m in fc.METHODS}
        chosen = min(val, key=lambda m: (val[m]["mae"], m))
        test = {m: fc.rolling_backtest(series, m, 28) for m in fc.METHODS}
        out[mid] = {"days": len(series), "chosen_on_validation": chosen, "validation": val, "test": test,
                    "chosen_test_mae": test[chosen]["mae"], "naive_test_mae": test["naive"]["mae"],
                    "seasonal_naive_test_mae": test["seasonal_naive_7"]["mae"]}
    return {"task": "Daily qualifying purchases per merchant, 7-day horizon, rolling origin",
            "split": "validation = 28 days before the final 28; test = final 28 days", "merchants": out}


def run(p1_dir: Path, docs_dir: Path) -> dict:
    prop = evaluate_propensity(p1_dir)
    fore = evaluate_forecasting(p1_dir)
    report = {"propensity": prop, "forecasting": fore}
    docs_dir.mkdir(parents=True, exist_ok=True)
    (docs_dir / "ml_evaluation.json").write_text(json.dumps(report, indent=2, default=str))
    (docs_dir / "ML_EVALUATION.md").write_text(render_markdown(report))
    return report


def render_markdown(r: dict) -> str:
    p, f = r["propensity"], r["forecasting"]
    d = p["dataset"]
    L = ["# PULSE — ML evaluation", "",
         "Generated by `python -m app.cli evaluate-ml` from P1's own data. Re-run it after P1 regenerates data. "
         "All numbers below come from that run (see `ml_evaluation.json`).", "",
         "## 1. Customer purchase propensity", "",
         f"**Question:** {p['task']}.  ", f"**Label:** {p['label_definition']}.", "",
         f"**Data:** {d['source']}; {d['merchants']} merchants. Train cutoffs {', '.join(d['train_cutoffs'])} "
         f"({d['train_rows']} rows, positive rate {d['train_positive_rate']:.1%}). Test cutoff {d['test_cutoff']} "
         f"({d['test_rows']} rows, positive rate {d['test_positive_rate']:.1%}).", "",
         f"**Method:** {p['methodology']}", "",
         "| Model | AUC | Avg precision | Precision@20% | Recall@20% | F1@20% | Lapsed-only AUC | Brier | ECE |",
         "|---|---|---|---|---|---|---|---|---|"]
    for name, x in p["results"].items():
        L.append(f"| {name} | {x['auc']} | {x['average_precision']} | {x['top20']['precision']} | "
                 f"{x['top20']['recall']} | {x['top20']['f1']} | {x['lapsed_only_auc']} | {x.get('brier', '—')} | "
                 f"{x.get('ece', '—')} |")
    dec = p["decision"]
    L += ["", f"**Ship rule:** {dec['rule']}.  ",
          f"**Validation-selected model:** `{dec['best_trained_model']}` (validation ROC-AUC {dec['validation_auc']}; "
          f"validation PR-AUC {dec['validation_average_precision']}).  ",
          f"**Untouched temporal-test result:** AUC gain vs deterministic = {dec['auc_gain_vs_deterministic']}; "
          f"calibrated ECE = {dec['best_trained_ece']}. "
          f"**{'Trained model ships as a ranking aid.' if dec['ship_trained_model'] else 'Deterministic engine ships; no trained model is used in production.'}**",
          "", "### Forward-only calibration (validation-selected model, test)", "", "| Bin | n | Mean predicted | Observed |", "|---|---|---|---|"]
    for row in p["results"][dec['best_trained_model']].get("calibration", []):
        L.append(f"| {row['bin']} | {row['n']} | {row['mean_predicted']} | {row['observed_rate']} |")
    held = p.get("merchant_heldout", {}).get("folds", {})
    if held:
        L += ["", "### Leave-one-merchant-out diagnostic (validation-selected model)", "",
              "| Held-out merchant | Rows | AUC | PR-AUC | Precision@20% |", "|---|---:|---:|---:|---:|"]
        for mid, row in held.items():
            if row.get("status") == "FAILED" or row.get("status") == "INSUFFICIENT_CLASS_VARIATION":
                L.append(f"| {mid} | — | — | — | — |")
            else:
                L.append(f"| {mid} | {row['rows']} | {row['auc']} | {row['average_precision']} | {row['top20']['precision']} |")
    ea = p["error_analysis"]
    L += ["", "### Error analysis (deterministic engine, top 20%)", "",
          f"- Ranked high but did not buy, by P1 segment: {ea['pulse_top20_false_positives_by_segment']}",
          f"- Bought but ranked outside the top 20%, by P1 segment: {ea['pulse_missed_buyers_by_segment']}", "",
          "### What this model is and is not", "",
          "- It predicts **organic** buying. It is not uplift: a customer who buys anyway is exactly the person a "
          "discount is wasted on. PULSE uses it to *avoid* discounting regulars, never to claim campaign impact.",
          "- True uplift (who buys *because of* an offer) needs randomised campaign outcomes. PULSE records them in "
          "`campaign_outcome_feedback`; only rows with `eligible_for_training = true` (real data, validity grade A/B, "
          "no integrity failure) may ever be used. Demo outcomes are excluded by construction.",
          "- Data is P1 synthetic data. Performance on real merchants is unknown until re-evaluated on their data.",
          "- The opportunity score shown to merchants is a deterministic 0–100 ranking with reason codes, not a probability.", "",
          "## 2. Demand forecasting", "", f"**Task:** {f['task']}. **Split:** {f['split']}.", "",
          "| Merchant | Days | Chosen on validation | Test MAE (chosen) | Test MAE naive | Test MAE seasonal naive |",
          "|---|---|---|---|---|---|"]
    for mid, x in f["merchants"].items():
        L.append(f"| {mid} | {x['days']} | {x['chosen_on_validation']} | {x['chosen_test_mae']} | {x['naive_test_mae']} | "
                 f"{x['seasonal_naive_test_mae']} |")
    wins = sum(1 for x in f["merchants"].values() if x["chosen_test_mae"] < x["naive_test_mae"])
    L += ["", f"The validation-chosen method beat the naive baseline on the test window for **{wins} of "
          f"{len(f['merchants'])}** merchants. Where it did not, method selection on a short window did not transfer; "
          "this is why the runtime forecaster always reports `beats_naive` and the UI labels forecasts as estimates.", "",
          "Full per-method MAE / RMSE / MASE for validation and test is in `ml_evaluation.json`.", "",
          "At runtime (`app/intelligence/forecast.py`) each SKU's method is re-selected on its own last 14 days, the "
          "result reports whether it beat naive, and **no forecast is produced with fewer than 28 days of history**. "
          "Prophet was not used: with 180 days of daily data and no holiday calendar it is not justified over these baselines.", ""]
    return "\n".join(L)
