# PULSE — current delivery status

**Snapshot:** 29 November 2026 — Checkpoint 04 working release  
**Active expanded dataset:** user-provided PULSE AI Merchant Expanded Dataset v1.0.0. All data values are synthetic demonstration records.

## Current product state

| Area | State | Verified scope |
|---|---|---|
| Existing PULSE application | Preserved | Builds on the provided project and Checkpoint 03; payment, tenant, campaign assurance and original UI modules retained. |
| Data installation and QA | PASS WITH DOCUMENTED REPAIR | Dataset package hashes checked; daily SKU sales rebuilt from order items due a supplied date-key type mismatch; unit/gross/net/gross-profit totals reconcile exactly. Source bad tables preserved. |
| Customer propensity ML | EVALUATED; NOT PROMOTED | Six model families; temporal validation/test, calibration and separate four-merchant holdout. AUC 0.8702 vs deterministic baseline 0.8535; gain 0.0167 misses 0.0200 ship gate. Deterministic ranking remains active. |
| SKU demand ML | DEMO INFERENCE AVAILABLE | LightGBM temporal MAE 2.4833 vs seasonal-naive 3.3379 units/SKU/day. Seven-day forecasts exposed to synthetic-demo product/inventory copilot queries only. |
| Spend / purchase timing / churn | EVALUATED WITH LIMITATIONS | Spend test R² -0.0442 (not deployed); next-purchase days is conditional only; 60-day churn is not evaluable because validation/test labels are absent. |
| Grounded GenAI | IMPLEMENTED; ROUTING EVALUATED | PULSE tools plus exact-merchant scoped aggregates; exact-date and language-matched knowledge lookup; evidence cards; deterministic fallback; server-enforced synthetic labels. Supplied routing set: 648/648 expected tools selected (not LLM answer accuracy). |
| Campaign planning | IMPLEMENTED | AI suggestions and DRAFT creation reuse existing recommendation/lifecycle code. Preflight, approval, holdout, monitoring, execution, measurement and verdict remain authoritative. |
| English / Hindi / Hinglish | IMPLEMENTED; browser checks pending | Language selection keeps conversation history. |
| Voice | IMPLEMENTED; browser checks pending | Browser recognition/interim transcript, same chat context, speech synthesis, mute, pause/resume, replay, stop/interruption and text fallback. |
| Frontend build / tests | NOT VERIFIED; SOURCE PARSE PASS | All frontend JS/JSX parsed with TypeScript compiler parser and `api.js` passed `node --check`. npm ci failed because registry DNS failed (EAI_AGAIN); Node v22.16.0 also falls below jsdom@31 minimum v22.22.2. Vite/Vitest/Oxlint build/test/lint unavailable. |
| Real provider / Paytm integrations | NOT VERIFIED / NOT CLAIMED | Provider credential not configured; no formal Paytm/Pi/in-app API access claimed. |

## Verified tests (run separately)

| Suite | Result |
|---|---:|
| `pytest -q tests/test_copilot.py` | **22 passed** |
| `pytest -q tests/test_assurance.py` | **30 passed** |
| `pytest -q tests/test_ml_evaluation.py` | **2 passed** |
| `pytest -q tests/test_ml_temporal_splits.py` | **3 passed** |
| `pytest -q tests/test_cli.py` | **1 passed** |
| `pytest -q tests/test_user_dataset_builder.py` | **1 passed** |
| **Total focused backend tests** | **59 passed** |

Each listed suite passed when run separately. One later combined shell invocation hit its time limit, so a full unfiltered backend run is not claimed. The 648-row GenAI route test is included within the 22 copilot tests. P1 Parquet tests requiring pyarrow, browser speech testing and the frontend bundle/test/lint remain unverified. See `PULSE_TEST_REPORT.md`.

## Key deliverables

- `docs/ML_EVALUATION.md` — active dataset-native ML results and promotion decision.
- `docs/GENAI_EVALUATION.md` — supplied 648-question multilingual tool-routing report and eight safety scenarios.
- `docs/DATASET_INSTALLATION_AND_QA.md` — data provenance, repair, reconciliation and run commands.
- `backend/models/dataset_propensity/` — versioned offline XGBoost propensity candidate; not deployed.
- `backend/models/sku_demand_forecast/` — versioned LightGBM SKU forecast model; synthetic-demo only.
- `backend/app/intelligence/dataset_tools.py` — merchant-scoped data-backed copilot tools.
- `PULSE_PROGRESS.md`, `PULSE_CHANGELOG.md`, `PULSE_TEST_REPORT.md` — current recovery and verification records.

## Run commands

```bash
# From repository root, only if daily SKU aggregates are invalid:
python backend/scripts/repair_expanded_product_tables.py --force

# Install backend + optional ML packages:
pip install -r backend/requirements.txt -r PULSE-P1-DATA-ENGINEERING/requirements.txt
pip install -r backend/requirements-ml-extras.txt

# From backend/:
python -m app.cli evaluate-ml
pytest -q tests/test_copilot.py
pytest -q tests/test_assurance.py
pytest -q tests/test_ml_evaluation.py tests/test_ml_temporal_splits.py
pytest -q tests/test_cli.py
```

Frontend setup requires Node >=22.22.2 for the locked jsdom version, a working npm registry connection, then `cd frontend && npm ci && npm test && npm run build && npm run lint`.
