# ML integration report — Checkpoint 04 into the primary codebase

## What came from Checkpoint 04 and how it was merged

| Item | Merged as | Notes |
|---|---|---|
| User-supplied `PULSE_AI_MERCHANT_DATASET` v1.0.0 (12 synthetic shops, 24,000 customers, 137,201 ledger rows) | `backend/data/pulse_ai_merchant_expanded/` (+ `_source_backup/`) | unchanged, including the documented SKU/inventory repair |
| Same dataset in P1 "processed" layout | `backend/data/pulse_ai_merchant_p1_format/` | **optional** seed source: `python -m app.cli seed --expanded-dataset`. Checkpoint 04 had replaced P1's own data with it, which left the P1 suite unverified; the primary code keeps P1's generator output so P1's 84 tests and the 4,200 / 15,910 seed counts still hold |
| `dataset_evaluate.py` (six model families, temporal + merchant-held-out evaluation, calibration, SKU forecasting) | `backend/app/intelligence/` | one fix: an evaluation written anywhere other than `docs/` now writes artifacts to its own `models/` folder. Before this, running the test suite silently re-trained and replaced the shipped artifacts |
| Model artifacts + model cards | `backend/models/dataset_propensity/`, `backend/models/sku_demand_forecast/` | byte-identical to Checkpoint 04 |
| Improved legacy evaluator (`evaluate.py`), dataset tools, copilot | merged | `evaluate-ml` CLI defaults to the installed dataset; `--legacy-p1` keeps the P1 evaluator |
| P1 `customer_features.py` NaT guard | applied | no change to P1 outputs (P1 data still byte-identical) |
| Reports | `docs/ML_EVALUATION.md` (dataset), `docs/ML_EVALUATION_USER_DATASET.md`, `docs/ML_EVALUATION_P1_LEGACY.md` (primary's previous report kept) | |

## Evaluation gates — preserved, not relaxed

| Model | Result (untouched temporal test, synthetic data) | Gate | Decision in this build |
|---|---|---|---|
| Organic 28-day purchase propensity (XGBoost selected) | ROC-AUC 0.8702, PR-AUC 0.6769, ECE 0.0104; deterministic baseline ROC-AUC 0.8535 → gain 0.0167 | gain ≥ 0.0200 **and** ECE ≤ 0.05 | **Fails** → `KEEP_DETERMINISTIC_RANKING`. Artifact is stored, **not loaded** by runtime ranking |
| SKU daily demand (LightGBM) | MAE 2.4833 vs seasonal-naive 3.3379 (WAPE 0.4716 vs 0.6339) | beats naive | **Demo-runtime eligible only**, never production. Used only for dataset shops whose name matches the dataset profile |
| Future 28-day spend (Random Forest) | R² −0.0442 | — | **Not used**. The CLV feature says so and uses a transparent arithmetic estimate instead |
| Days to next purchase | MAE 6.765 vs 6.828 baseline (conditional on buying) | — | Not used for decisions |
| Churn | no VALIDATION/TEST labels | not evaluable | **No churn model is claimed.** "Customers who may not return" is a rule (past value + overdue vs usual gap), labelled as such |
| Campaign simulations (48 campaigns) | simulation only | — | never used as causal evidence or as feedback training data |

## Where model outputs appear in the app

| Output | Page | How it is labelled |
|---|---|---|
| Deterministic organic-propensity ranking (the shipped baseline) | Campaigns → "Would buy anyway" | "a ranking, not proof"; measured holdout results shown separately |
| Opportunity scoring (deterministic, P2) | Campaigns → ideas | "a ranking, not a guarantee" (unchanged) |
| Evaluated statistical forecaster (per-SKU method chosen by backtest) | Products → Demand & stock | "Better than / no better than 'same as last week'" |
| LightGBM SKU forecast | Products (dataset shops only) + assistant inventory answers | "synthetic demo dataset, not production" |
| Customer value (D10) | Customers | "simple estimate … spend, not profit"; limitation lists the failed spend model |

## Boundaries kept

Organic propensity ≠ campaign uplift · future spend ≠ profit · synthetic evaluation ≠ production validation ·
simulated campaigns ≠ merchant results. Real uplift learning still comes only from `campaign_outcome_feedback` rows
with validity grade A/B (unchanged V6 feedback loop); the what-if simulator uses such a measured result as its
"likely" case when one exists and says so.

## Re-running

```
cd backend
python -m app.cli evaluate-ml                 # dataset evaluation → docs/ and backend/models/ (deliberate refresh)
python -m app.cli evaluate-ml --legacy-p1     # P1 evaluator
pip install -r requirements-ml-extras.txt     # XGBoost / LightGBM (optional families)
```
