# PULSE AI Merchant dataset — installation, quality and usage

## Source and scope

The active data source is the user-supplied `PULSE_AI_MERCHANT_DATASET` v1.0.0. All generated values are synthetic demonstration records. It contains 12 merchant profiles, 24,000 cleaned customers, one year of transaction history (2025-11-30 through 2026-11-29), 234,071 order items, customer behavioural snapshots, SKU sales and inventory, support tickets, merchant knowledge-base examples, campaign assignment/exposure/outcome simulations, and GenAI evaluation/safety cases. It is not live Paytm data, not a Paytm integration, and not evidence of real merchant uplift.

The dataset's original duplicate-customer input remains quarantined by its P1 preparation process: 24 duplicate raw customer rows are excluded from the 24,000 clean-customer set. The package manifest records validation status and file counts.

## Installation state

The dataset was installed into the current working project using its supplied `scripts/install_dataset_in_pulse.py`. The previous P1 data directory was retained as a dated backup inside `PULSE-P1-DATA-ENGINEERING/data_backup_before_ai_merchant_20261129_065758/`. The active expanded tables are under `backend/data/pulse_ai_merchant_expanded/`.

The package ZIP was checksum-validated before installation. The original dataset archive remains unchanged outside the project; project-side tables are the installed working copy.

## Data-quality repair performed

The supplied v1 `daily_sku_sales.csv` contained 65,700 rows but all numeric sales aggregates were zero, despite 234,071 order-item rows containing 342,469 units and ₹107,355,820.00 of line sales. The cause was a date-key type mismatch in the supplied builder: `purchase_date` remained a string in the order-item frame while the generated date index used date objects. The merge therefore did not match any daily SKU rows.

The working project preserves the original invalid daily and inventory tables in `backend/data/pulse_ai_merchant_expanded/_source_backup/`. It then rebuilt daily SKU totals from the supplied `order_items.csv` using normalized date keys, and rebuilt weekly inventory snapshots from the repaired sales history plus the original inventory baseline and a deterministic replenishment rule. The project contains `backend/scripts/repair_expanded_product_tables.py` for a repeatable repair and a corrected copy of `backend/scripts/build_expanded_tables.py` that normalizes `purchase_date` before the aggregation join.

Post-repair reconciliations (all exact):

| Control | Order-item source | Daily SKU aggregate |
|---|---:|---:|
| Units | 342,469 | 342,469 |
| Gross line sales | ₹107,355,820.00 | ₹107,355,820.00 |
| Net sales | ₹105,298,993.23 | ₹105,298,993.23 |
| Gross profit (synthetic cost estimate) | ₹32,594,977.80 | ₹32,594,977.80 |

The repaired daily table has 65,700 rows, including 58,765 non-zero sales rows. The weekly inventory table has 9,540 merchant/SKU snapshots; 9,523 snapshots have non-zero preceding-week sales. Inventory and inbound values remain synthetic simulation estimates, not authorised stock-system records.

## ML protocol and current decision

Run from `backend/`:

```bash
python -m app.cli evaluate-ml
```

The evaluator uses explicit `TRAIN`, `VALIDATION`, and `TEST` time splits and the eight `TRAIN_MERCHANT` merchants for temporal model fitting. Four `HELD_OUT_MERCHANT` merchants form a separate generalisation diagnostic. Every `target_...` column is excluded from the propensity input features. Campaign outcomes and `campaign_feedback_demo_only.csv` are excluded from propensity training and the campaign feedback-learning table.

Current propensity result: XGBoost selected on validation. On the untouched temporal test it achieved ROC-AUC 0.8702, PR-AUC 0.6769, Accuracy@0.5 0.8255, Precision@20% 0.6496, Recall@20% 0.5533 and ECE 0.0104. PULSE's deterministic baseline ROC-AUC on the same test was 0.8535. AUC improvement is 0.0167, below the existing 0.0200 minimum; calibration passes the 0.0500 ECE ceiling. The combined gate therefore fails. **The customer-propensity model is not promoted; PULSE keeps its deterministic production ranking.** The four unseen-merchant diagnostic is reported separately and does not replace the temporal test.

SKU-demand forecasting selects LightGBM using the validation period. On the later untouched 28-day test, model MAE was 2.4833 units per SKU-day and WAPE 0.4716, versus seasonal-naive MAE 3.3379 and WAPE 0.6339. A versioned inference artifact is saved after the evaluation fit, using all observed history through 2026-11-29; the reported metrics remain from the prior untouched temporal test. The model is available to synthetic demo merchants for directional seven-day estimates only; it is never production eligible.

The future-spend model is only slightly better than a median baseline and its test R² is negative. The time-to-next-purchase estimate is conditional on customers who buy within 28 days and does not estimate purchase probability. The 60-day churn target is populated only for the TRAIN cutoff; there are no VALIDATION or TEST labels, so churn is explicitly **not evaluable for promotion** with the supplied data. These are limitations, not gaps to fill with fabricated labels.

## Dataset-backed copilot boundary

The expanded copilot tools are read-only. They require an authenticated merchant record marked synthetic and an exact `merchant_id` match in the expanded dataset. They return aggregates only: recent sales, customer snapshot counts, top/low-performing products, inventory and forecast summaries, support-ticket counts/intents, trusted synthetic merchant knowledge, and simulated campaign-arm summaries. They do not pass customer IDs, ticket IDs or raw support messages to the model. An unknown merchant ID returns no data. Real merchants do not receive any expanded synthetic dataset evidence.

Campaign assignment and outcome tables contain 19,615 matched randomized synthetic assignments/outcomes across 48 campaigns. They are used only to demonstrate integrity/analysis logic. They are not real campaign execution, real causal lift, or observed merchant profit, and are never copied into PULSE's eligible campaign feedback-learning table.

## Recovery and repeat commands

```bash
# From repository root: rebuild daily SKU and inventory if source aggregates are invalid
python backend/scripts/repair_expanded_product_tables.py --force

# From backend/: run dataset-native training, reports and model-card generation
python -m app.cli evaluate-ml
```

Do not rerun the complete expanded-table builder over the installed directory unless intentionally rebuilding the entire synthetic dataset; it uses cached output files. The repair command preserves the pre-repair table snapshots in `_source_backup/` and refuses to run without the source order-item records.

## Operational boundary

No model trained on this synthetic dataset is eligible for production. A real pilot requires authorised merchant data, explicit permissions, data-contract/privacy review, independent temporal and merchant-level validation, monitoring, and product/legal approval. Campaign verdicts remain owned by the existing deterministic assurance engine, preflight, integrity checks, holdout design, economic calculation and merchant approval flow.
