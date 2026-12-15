# PULSE — current implementation progress

**Current working state:** `PULSE_CHECKPOINT_04_USER_DATASET_COMPLETE.zip` (this deliverable); Checkpoint 03 remains a separate immutable recovery point.
**Date:** 29 November 2026
**Active data source:** user-supplied `PULSE_AI_MERCHANT_DATASET` v1.0.0, installed in `backend/data/pulse_ai_merchant_expanded/` and the corresponding P1 source directory.

## Current status

| Phase | State | Notes |
|---|---|---|
| 1. Repository audit / protection | COMPLETE | Built on Checkpoint 03; original archive remains protected by Checkpoint 00 and 03. No broad rewrites. |
| 2. User-dataset ML evaluation | COMPLETE | Six propensity model families, temporal/merchant-held-out evaluation, calibration, future-spend and conditional time-to-purchase diagnostics, SKU forecasting, versioned artifacts. Customer propensity did not clear the fixed ship gate; deterministic ranking remains active. |
| 2a. Dataset quality | COMPLETE WITH DOCUMENTED REPAIR | Exact source-to-SKU reconciliation passed after fixing the supplied date-key mismatch. Originals preserved under `_source_backup/`. |
| 3. Grounded GenAI backend | IMPLEMENTED | Existing PULSE aggregate tools plus new exact-merchant-scoped expanded-dataset tools for sales, customers, products, stock/forecast, support, profile/knowledge and campaign simulation. Optional server-side provider with deterministic fallback. |
| 4. Conversational campaign planning | IMPLEMENTED | Natural-language objective suggestion and campaign DRAFT creation through existing recommendation/lifecycle services. No preflight/approval/launch bypass. |
| 5. Multilingual text | IMPLEMENTED; browser verification pending | English, Hindi and Hinglish in one conversation; language can change without resetting history. |
| 6. Voice | IMPLEMENTED; browser verification pending | Browser speech recognition interim transcript, same copilot chat path, speech synthesis, auto-speak, replay, mute/unmute, pause/resume, stop/interruption and text fallback. Depends on browser speech services. |
| 7. Closed-loop assurance | EXISTING ENGINE PRESERVED | Real campaign assurance and qualified feedback loop unchanged. Synthetic campaign outcomes are diagnostics only and are not added to feedback learning. |
| 8. UI integration | CODE PRESENT; SOURCE PARSE PASS, BUILD UNVERIFIED | Existing `/app/copilot` now renders grounded aggregate evidence cards and responsive voice controls. npm install failed on registry DNS; Vite/Vitest/Oxlint executables unavailable in this environment. |
| 9. Final verification | PARTIAL, TESTS REPORTED EXACTLY | 59 focused backend tests passed across separate suites; 648/648 synthetic utterances route to expected tools. Frontend source parse passed; full bundle/test/lint was blocked by npm registry DNS and Node engine mismatch. Provider credentials and real-browser voice still require external verification. |

## Active ML results (synthetic demonstration data only)

### Organic 28-day purchase propensity

- Dataset: 24,000 customers, 12 merchants, 67,297 snapshots, 137,201 purchase-ledger rows.
- Temporal fit/validation/test: 14,465 / 14,990 / 15,494 rows on the eight training merchants; separate unseen-merchant test: 7,720 rows across four merchants.
- Features are as-of-cutoff behavioural values only; every future `target_...` field is excluded.
- XGBoost selected on validation. Untouched temporal test: ROC-AUC **0.8702**, PR-AUC **0.6769**, Accuracy@0.5 **0.8255**, Precision@20% **0.6496**, Recall@20% **0.5533**, ECE **0.0104**.
- Deterministic PULSE baseline on the same temporal test: ROC-AUC **0.8535**, PR-AUC **0.6144**. AUC gain **0.0167**, below the locked **0.0200** minimum; ECE is under the **0.0500** ceiling. Combined ship gate fails.
- Decision: `KEEP_DETERMINISTIC_RANKING`. The XGBoost artifact is stored for offline analysis, not loaded by runtime customer ranking and not production eligible.
- Separate four-merchant held-out diagnostic: ROC-AUC **0.8816**, PR-AUC **0.6899**, ECE **0.0204**; it does not replace the untouched temporal result.

### Product demand and other predictive tasks

- Daily SKU forecast: validation-selected LightGBM, temporal-test MAE **2.4833 units/SKU/day**, RMSE **3.2664**, WAPE **0.4716**; seasonal-naive MAE **3.3379**, WAPE **0.6339**. A versioned model is available to synthetic-demo copilot inventory/product questions with a seven-day forecast, and remains non-production.
- Future 28-day spend: Random Forest test MAE ₹306.45 vs median baseline ₹317.87; test R² **-0.0442**. This is weak and not used for business decisions.
- Days to next purchase: test MAE **6.765 days** vs median baseline **6.828**, conditional only on customers who make a purchase in the 28-day horizon.
- Churn: `target_churn_next_60d` has no VALIDATION or TEST labels. It is not evaluable for promotion; no labels were invented.
- Campaign data: 48 simulated campaigns, 19,615 randomized assignments and 19,615 one-to-one outcome rows. This is simulation evidence only, never real causal uplift or feedback training.

## Dataset-backed copilot boundary

- Expanded data is available only to authenticated PULSE merchants where `is_synthetic=True` and the exact `merchant_id` exists in the dataset's merchant profiles.
- Tools return merchant aggregates only: exact/relative-day sales lookup, last-seven-day daily series and 28-day comparison; snapshot customer health, repeat-customer and top-quartile high-value counts; top/low products and category trends; inventory and SKU demand forecast; ticket aggregates; merchant profile and all currently valid language-matched demo knowledge; simulated campaign-arm summaries.
- Customer IDs, ticket IDs and raw support messages are not provided to the model. Unknown merchant IDs return no expanded evidence. Real merchants never receive the synthetic dataset.
- Server-enforced disclosure labels LLM output as synthetic when expanded dataset facts were used. Campaign simulation is never described as actual causal impact.

## Changed / added files in this dataset phase

- `backend/app/intelligence/dataset_evaluate.py` — active dataset-native ML training/evaluation, versioned propensity and SKU forecast artifacts, reports.
- `backend/app/intelligence/dataset_tools.py` — exact-tenant read-only aggregates and seven-day SKU forecast inference.
- `backend/app/api/copilot.py`, `backend/app/intelligence/copilot.py` — synthetic-data copilot routing, server-enforced synthetic disclosure, exact-date handling and Hindi/Hinglish/English fallback content.
- `backend/scripts/evaluate_genai_dataset.py`, `docs/GENAI_EVALUATION.md`, `backend/models/genai_tool_routing_report.json` — 648-case English/Hindi/Hinglish tool-routing evaluation (648/648 routes; not LLM answer accuracy).
- `frontend/src/app/pages/CopilotPage.jsx`, `frontend/src/styles/app.css` — aggregate evidence cards for sales, customers, products, inventory, forecast, support and simulated campaigns.
- `backend/app/cli.py` — default `evaluate-ml` selects installed expanded dataset; `--legacy-p1` retains old evaluator path.
- `backend/scripts/repair_expanded_product_tables.py` — repeatable SKU/inventory repair with preserved source copies.
- `backend/scripts/build_expanded_tables.py` — supplied dataset builder copied into project with normalized purchase-date join.
- `backend/models/dataset_propensity/`, `backend/models/sku_demand_forecast/` — versioned model artifacts/cards.
- `backend/data/pulse_ai_merchant_expanded/` — installed dataset and source backups.
- `docs/ML_EVALUATION.md`, `docs/ml_evaluation.json`, `docs/ML_EVALUATION_USER_DATASET.md`, `docs/ml_evaluation_user_dataset.json`, `docs/DATASET_INSTALLATION_AND_QA.md`, `docs/GENAI_EVALUATION.md`.
- Tests updated to validate the new dataset and seed counts: `backend/tests/test_copilot.py`, `backend/tests/test_cli.py`, `backend/tests/test_ml_evaluation.py`, `backend/tests/test_ml_temporal_splits.py`.

The isolated SQLite toy sandbox and its artifacts from Checkpoint 03 have been removed from the active workspace; Checkpoint 03 remains an immutable recovery point. The supplied user dataset is now the single active expanded ML dataset.

## Exact local commands

```bash
# From repository root, run only if daily_sku_sales is invalid/all zero:
python backend/scripts/repair_expanded_product_tables.py --force

# Install backend and optional ML extras:
pip install -r backend/requirements.txt -r PULSE-P1-DATA-ENGINEERING/requirements.txt
pip install -r backend/requirements-ml-extras.txt

# From backend/:
python -m app.cli evaluate-ml
pytest -q tests/test_copilot.py
pytest -q tests/test_assurance.py
pytest -q tests/test_ml_evaluation.py tests/test_ml_temporal_splits.py
pytest -q tests/test_cli.py

# Frontend, after using a Node release supported by package engines:
cd frontend && npm ci && npm test && npm run build && npm run lint
```

## Remaining external verification / blockers

1. Use a compatible Node release (current environment Node v22.16.0; `jsdom@31.0.1` requires Node >=22.22.2) and complete npm install. The latest `npm ci` failed because the environment could not resolve `registry.npmjs.org` (EAI_AGAIN) and npm aborted with an exit-handler error; the package engine is also newer than the installed Node.
2. Execute Vitest, Vite build, Oxlint, and Chrome browser tests once dependencies are available.
3. Test microphone permission, live interim transcription, voice output language quality, pause/resume and interruption in Chrome. Browser speech services are not reliably available in a headless environment.
4. Configure an authorized LLM-provider key if live LLM responses are required; no secret is included in the project.
5. Full backend suite and P1 suite were not completed. The legacy `test_ml_evaluation` version that ran the prior evaluator timed out; the current active-dataset test replaced that expensive default-path check and passes separately. `pyarrow`-dependent Parquet tests remain an environment dependency.
6. The supplied eight GenAI safety scenarios are documented. Automated regression covers tenant scope, private-data omission, exact-date no-data handling, synthetic-result labels and draft-only campaign lifecycle, but not every safety case has a live provider adversarial evaluation.
7. No real Paytm API, Pi or in-app-offer integration is claimed; connectors remain simulator/proposal-only pending authorization.

## Recovery

Checkpoint 00 (untouched source), Checkpoint 02 (copilot integration) and Checkpoint 03 (pre-user-dataset ML/voice) are retained outside this working tree. Checkpoint 04 includes the fully updated code, active dataset, model artifacts, QA report, progress/changelog/test reports and setup instructions.
