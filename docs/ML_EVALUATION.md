# PULSE — ML evaluation (user-provided AI Merchant dataset)

> All records are synthetic demonstration data. These results are not real merchant performance.

## Dataset and protocol

- Dataset: PULSE AI Merchant Expanded Dataset v1.0.0; 24,000 customers, 12 merchants, one-year purchase history.
- Snapshot rows: 67,297; model features are as-of-cutoff behavioural fields only.
- Temporal fit/validation/test rows: 14,465 / 14,990 / 15,494; each temporal split restricted to the eight TRAIN_MERCHANT merchants.
- Separate unseen-merchant test: 7,720 rows across 4 merchants.
- Future `target_...` fields were excluded from input features. Campaign outcome tables and DEMO feedback are not model inputs.

## 1. Customer organic purchase propensity

Target: at least one qualifying organic purchase in the 28 days after the snapshot cutoff. This predicts who may buy anyway; it is not campaign uplift.

### Validation model comparison

| Model | Validation ROC-AUC | Validation PR-AUC |
|---|---:|---:|
| logistic_regression | 0.8595 | 0.6641 |
| random_forest | 0.8576 | 0.6600 |
| extra_trees | 0.8560 | 0.6567 |
| hist_gradient_boosting | 0.8587 | 0.6605 |
| xgboost | 0.8600 | 0.6642 |
| lightgbm | 0.8593 | 0.6628 |

Validation selected: **xgboost**. The final temporal TEST was not used for selection.

### Untouched temporal test

| Metric | Selected model | Deterministic PULSE baseline |
|---|---:|---:|
| ROC-AUC | 0.8702 | 0.8535 |
| PR-AUC | 0.6769 | 0.6144 |
| Accuracy @ 0.5 | 0.8255 | ranking only |
| Precision@20% | 0.6496 | 0.6031 |
| Recall@20% | 0.5533 | 0.5137 |
| F1@20% | 0.5976 | 0.5548 |
| Brier score | 0.1179 | ranking only |

Calibration ECE: **0.0104**. AUC gain over deterministic baseline: **0.0167**.
Promotion gate (AUC gain ≥ 0.02 and ECE ≤ 0.05): **FAIL**.
Decision: **KEEP_DETERMINISTIC_RANKING**. Synthetic model production eligible: **No**.

### Separate merchant-held-out test

- Selected model on four unseen merchants: ROC-AUC 0.8816, PR-AUC 0.6899, ECE 0.0204.
- Deterministic baseline: ROC-AUC 0.8705, PR-AUC 0.6367.
- This is a separate transportability diagnostic, not merged into the temporal test.

## 2. Future spend

Validation-selected model: random_forest.
Test MAE: ₹306.45; median baseline MAE ₹317.87.
This is a noisy, long-tailed customer spend forecast, not a profit estimate.

## 3. Time to next purchase

Conditional test MAE: 6.765 days; median baseline MAE 6.828 days.
This is evaluated only among customers who did purchase within the 28-day horizon.

## 4. Product demand forecast

Validation-selected SKU model: lightgbm.
- model: MAE 2.4833 units/SKU/day; WAPE 0.4716.
- seasonal_naive_7d: MAE 3.3379 units/SKU/day; WAPE 0.6339.
- moving_average_7d: MAE 2.6456 units/SKU/day; WAPE 0.5025.

## 5. Churn

target_churn_next_60d is only populated for the TRAIN cutoff; VALIDATION and TEST have no 60-day labels. A valid held-out churn evaluation cannot be performed with this dataset's available outcome horizon.

## 6. Campaign simulation diagnostics

48 simulated randomized campaigns and 19,615 assignments were checked.
These are simulated randomized examples, not real campaign impact. Do not load into campaign_outcome_feedback, do not claim realised merchant uplift, and never tune ML propensity on this table.

## Guardrails

- No target/future fields used as model inputs.
- Temporal and merchant-held-out tests remain separate.
- Organic propensity is not campaign uplift.
- No synthetic campaign result is imported into PULSE's eligible campaign-feedback learning table.
- A model trained on synthetic data is not production eligible; real merchant data and permissioned validation are required.
