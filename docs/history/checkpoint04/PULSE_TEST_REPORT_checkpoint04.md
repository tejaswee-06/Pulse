# PULSE — current test and verification report

**Snapshot:** 29 November 2026  
**Active dataset:** PULSE AI Merchant Expanded Dataset v1.0.0 (synthetic)  
**Working checkpoint:** Checkpoint 04 (created after final verification)

## Passed checks

| Area | Command / method | Result |
|---|---|---|
| Dataset archive | ZIP CRC test and package SHA256 manifest | PASS; all listed files validated before installation |
| Daily SKU source reconciliation | Order-item ledger versus repaired daily SKU aggregates | PASS; units, gross, net and synthetic gross-profit totals reconcile exactly |
| Campaign source integrity | Assignment/outcome one-to-one inner join; randomized flag; uniqueness | PASS; 19,615 assignments, 19,615 outcomes, 48 simulated campaigns |
| ML evaluation CLI | `cd backend && OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 python -m app.cli evaluate-ml` | PASS; wrote current `docs/ML_EVALUATION.md`; XGBoost AUC 0.8702, gain 0.0167, ECE 0.0104; promotion rejected as required |
| SKU forecast inference | Direct call to `forecast_merchant_sku_demand(..., "MERCHANT_001")` | PASS; 7-day forecast returned for exact merchant scope; artifact through 2026-11-29 |
| Expanded tool smoke test | Direct `build_dataset_evidence` for all 12 supplied merchant IDs, all core tool families and seven-day forecast | PASS; all 12 exact merchant scopes returned products, inventory, forecasts and language-matched KB without scope mismatch |
| Copilot | `pytest -q tests/test_copilot.py` | **22 passed**; includes exact merchant scoping, no record-level IDs, no synthetic data for real tenants, server-enforced synthetic label, 648/648 multilingual expected tool routes, exact-date no-data behaviour and draft lifecycle tests |
| Campaign assurance | `pytest -q tests/test_assurance.py` | **30 passed** |
| Dataset ML evaluation | `pytest -q tests/test_ml_evaluation.py` | **2 passed**; current dataset-native temporal evaluation and no-promotion gate |
| ML split/model cards | `pytest -q tests/test_ml_temporal_splits.py` | **3 passed**; chronological calibration folds, propensity rejected status, SKU demo-only model card |
| CLI seed/reconcile | `pytest -q tests/test_cli.py` | **1 passed**; expected counts updated to the active 24,000 customers and 137,201 ledger rows |
| Python compilation | `python -m compileall -q app scripts tests` | PASS after final backend changes |
| Supplied GenAI routing set | `python scripts/evaluate_genai_dataset.py` | **648/648 (100%)** expected tool routes over 648 synthetic English/Hindi/Hinglish utterances; intent routing only, not answer correctness |
| Frontend JS/JSX parse | TypeScript parser across all `src/**/*.js(x)` files; `node --check src/app/api.js` | PASS; parser-only check, not a Vite build or runtime test |

The focused test suites above were run separately. Their passing counts total **59**. One combined multi-suite shell invocation hit its time limit, so this is not reported as a complete unfiltered backend-suite pass.

## ML result summary

- Propensity selected family: XGBoost. Temporal test ROC-AUC 0.8702, PR-AUC 0.6769, accuracy@0.5 0.8255, Precision@20% 0.6496, Recall@20% 0.5533, ECE 0.0104.
- Deterministic baseline ROC-AUC 0.8535. Gain 0.0167 < 0.0200 promotion requirement. ECE passed, combined gate failed. Deterministic runtime ranking remains active.
- Held-out merchant diagnostic (4 merchants): ROC-AUC 0.8816, PR-AUC 0.6899, ECE 0.0204; separate from temporal test.
- SKU forecast: MAE 2.4833 / WAPE 0.4716 versus seasonal naive MAE 3.3379 / WAPE 0.6339. This is synthetic-demo-only.
- Future spend: test MAE ₹306.45 versus median baseline ₹317.87; R² -0.0442 (weak). No production use.
- Days to next purchase: conditional purchaser test MAE 6.765 days versus median baseline 6.828; not a purchase-probability model.
- 60-day churn: no validation/test labels; not evaluated, no promotion.
- All supplied records are synthetic; no result is a real merchant performance claim.

## Known failures / not verified

| Check | Result | Reason |
|---|---|---|
| Legacy P1 ML evaluation unit test | NOT COMPLETED; timed out at 300 seconds in the earlier legacy test implementation | The active CLI now defaults to the dataset-native evaluator. The active dataset-native `test_ml_evaluation.py` replaces the expensive default evaluator test and passes. Legacy evaluator remains explicitly selectable with `--legacy-p1`. |
| Full backend pytest suite | NOT COMPLETED | Combined suite timed out; only separately listed focused suites are claimed. |
| P1 full test suite / Parquet tests | NOT RUN | `pyarrow` is not available in this environment; full P1 pipeline was not reverified. |
| Frontend dependency installation | BLOCKED | The latest `npm ci` failed with DNS lookup errors (`EAI_AGAIN` for `registry.npmjs.org`) and npm's exit-handler error. Node v22.16.0 is also below jsdom@31.0.1's required v22.22.2. `vite`, `vitest`, `oxlint` executables are unavailable. |
| Frontend Vitest/build/lint | NOT RUN | Required executables unavailable after npm installation failure. |
| Browser voice runtime | NOT VERIFIED | Requires Chrome/browser speech service, actual microphone permission and device audio. |
| GenAI answer / adversarial safety evaluation | PARTIAL | Supplied 648-case dataset was used for deterministic tool-routing coverage, not provider answer scoring. Eight safety cases reviewed; no configured provider means no live adversarial LLM run. |
| Live LLM provider | NOT VERIFIED | No provider API key is included; deterministic fallback and mocked provider route are tested. |
| Real Paytm/Pi/in-app offer APIs | NOT AVAILABLE / NOT CLAIMED | No formal authorization or credentials; simulator/proposal boundary retained. |

## Reproduction

```bash
# Backend dependencies
pip install -r backend/requirements.txt -r PULSE-P1-DATA-ENGINEERING/requirements.txt
pip install -r backend/requirements-ml-extras.txt

# From backend/
python -m app.cli evaluate-ml
pytest -q tests/test_copilot.py
pytest -q tests/test_assurance.py
pytest -q tests/test_ml_evaluation.py tests/test_ml_temporal_splits.py
pytest -q tests/test_cli.py

# Frontend after installing a Node version satisfying the package engine requirements
cd frontend && npm ci && npm test && npm run build && npm run lint
```
