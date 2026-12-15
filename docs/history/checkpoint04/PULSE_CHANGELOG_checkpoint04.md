# PULSE Changelog

## 2026-11-29 — Phase 1 audit checkpoint
- Added `PULSE_PROGRESS.md`, `PULSE_CHANGELOG.md`, and `PULSE_TEST_REPORT.md`.
- Audited the provided source archive, repository docs and architecture, backend API/model/service modules, frontend routes/client, existing ML evaluation, P1 assets, masterplan v6.0, and pitch deck.
- No source code modified in this phase.
- Created untouched `PULSE_CHECKPOINT_00_ORIGINAL.zip` before any implementation changes.

## 2026-11-29 — Phase 2 ML review
- Confirmed the existing chronological evaluation design and metrics in `backend/app/intelligence/evaluate.py` and `docs/ML_EVALUATION.md`.
- Existing propensity models are evaluated against deterministic ranking; no trained model promoted because the predefined AUC-gain and calibration gate was not met.
- Runtime re-evaluation/retraining was not completed: the environment lacks `pyarrow`, and backend test execution is slow/hangs at the seed-idempotency test in the current environment.
- No ML source files changed; no fabricated model metrics added.

## 2026-11-29 — Phase 3: Grounded Copilot backend
- Added merchant-authenticated `/api/v1/copilot/chat` with aggregate, tenant-scoped data tools for business snapshot, insights, customer cohort aggregates, recommendations, and stored campaign outcomes.
- Added optional OpenAI-compatible server-side provider (`PULSE_COPILOT_*`) with timeout and conservative numeric guard; deterministic English/Hindi/Hinglish fallback works without a key.
- Added per-merchant in-process copilot request limiter (20/minute).
- Copilot tool failures return partial context and a safe fallback instead of leaking server errors.
- Added `backend/app/intelligence/copilot.py`, `backend/app/api/copilot.py`; registered router and config; added backend env examples.

## 2026-11-29 — Phase 4: Conversational campaign planning
- Natural-language campaign requests can return a draft suggestion based on the existing recommendation engine.
- Added `/api/v1/copilot/drafts`; it creates a campaign in `DRAFT` only when PULSE already has an eligible recommendation for the objective. It does not run preflight, approve, launch, or execute.
- Frontend provides “Create this draft” from a chat recommendation and a direct objective selector. Drafts remain reviewable in the existing campaign detail flow.

## 2026-11-29 — Phases 5–6: Multilingual text + voice UI
- Added English, Hindi and Hinglish selection without resetting chat context.
- Added browser speech recognition, interim transcript, final transcript sent to the same copilot endpoint, speech synthesis, auto-speak toggle, replay latest, stop/interruption, and text fallback.
- Browser voice availability and speech quality are not universal; these features were not runtime-tested because frontend dependencies could not be installed in this environment.

## 2026-11-29 — Phase 7: Closed-loop review
- Reused the existing campaign feedback/validity and recommendation learning loop; the copilot consumes current recommendations and stored campaign outcomes.
- No synthetic/demo outcome was added to model-training data; no uplift model or campaign-verdict logic was changed.

## 2026-11-29 — Phase 8: focused verification
- Fixed a narrow P1 feature-engineering edge case surfaced by copilot integration: missing customer-created dates represented as `NaT` could raise a type error during age calculation. Both tenure/account-age date maps now guard `NaT`.
- Focused backend verification: 44 tests passed across copilot, campaign assurance, and ML evaluation suites.
- Full backend suite remains unverified due execution timeout during large P1 seed integration tests; frontend tests/build remain unverified due incomplete `npm ci`.

- Created and ZIP-verified `PULSE_CHECKPOINT_02_AI_COPILOT.zip` as the current recovery checkpoint.

## 2026-11-29 — Phase 2 ML expansion and training artifacts
- Expanded the P1 purchase-propensity benchmark to Logistic Regression, Random Forest, Extra Trees, Histogram Gradient Boosting, XGBoost and LightGBM (tree-boosting packages are optional).
- Added model-family selection on a historical validation window, untouched later temporal test, forward-only sigmoid calibration and leave-one-merchant-out diagnostics.
- Re-evaluated P1 data: Logistic Regression selected by validation; test AUC 0.6672, gain 0.0181 over deterministic 0.6491, calibrated ECE 0.0671. Fixed promotion gate failed; the deterministic engine remains the only production ranking.
- Persisted the rejected, calibrated P1 candidate and model card under `backend/models/candidates/` for reproducibility; it is not loaded by runtime scoring.
- Generated isolated fixed-seed SQLite development database (8,000 customers, 8 simulated merchants, 32,000 snapshots, 38,423 transactions) with 90-day history / 28-day future labels and controlled behaviour patterns.
- Compared the same model families on the synthetic sandbox, selected Logistic Regression on validation, trained a forward-calibrated development artifact and recorded merchant-held-out metrics. Sandbox model is explicitly marked NOT production eligible.
- Added `docs/SYNTHETIC_ML_BENCHMARK.md` / `.json`, `backend/scripts/generate_synthetic_ml_database.py`, `backend/scripts/evaluate_synthetic_ml_database.py`, `backend/app/intelligence/synthetic_benchmark_features.py`, and `backend/requirements-ml-extras.txt`.
- Added `scikit-learn>=1.4` to backend requirements because the existing offline ML evaluator imports it.

## 2026-11-29 — Voice controls and responsive copilot UI
- Added speech output mute/unmute and pause/resume alongside existing microphone start/stop, replay and interruption controls.
- Improved wrapping of voice controls on narrow layouts and keyboard-visible focus states.
- No API route or contract changes in this continuation. Browser speech runtime remains unverified because frontend dependencies could not be installed.

## 2026-11-29 — Phase 8 regression verification
- `compileall` passed.
- ML tests: 4 passed; copilot tests: 12 passed; assurance tests: 30 passed (run separately; 46 focused tests total).
- `node --check frontend/src/app/api.js` passed.
- Frontend `npm ci` timed out after 120 seconds; frontend unit/build/lint tests remain unverified.
- Confirmed all 340 original archive files are still present in the modified project.


## 2026-11-29 — Checkpoint 03 release verification
- Rechecked all 340 original files remain present.
- Compared 14 API-path files against Checkpoint 02: byte-for-byte unchanged.
- Frontend JSX/TSX parser check: 49 files, zero syntax errors. Attempted `npm run test`; blocked because the incomplete install has no `vitest` executable. Build/lint remain unverified.
- Recorded exact limitations in `PULSE_TEST_REPORT.md`; no frontend build or browser runtime success is claimed.
- Packaged the complete project with generated synthetic SQLite database, P1 candidate artifact, synthetic-development model artifact, model cards, code, and reproducibility reports in `PULSE_CHECKPOINT_03_ML_VOICE_COMPLETE.zip`.

## 2026-11-29 — Checkpoint 04: user-provided AI Merchant dataset integration
- Replaced the prior isolated toy SQLite sandbox as the active ML development source with the supplied PULSE AI Merchant Expanded Dataset v1.0.0 (24k customers, 12 merchants, 67,297 snapshots, one-year ledger).
- Validated package checksums and dataset row/assignment consistency. Found that the supplied daily SKU sales aggregate was all-zero despite 234,071 non-zero order-item rows. Repaired it from the supplied order-item source, preserved the original invalid daily/inventory tables under `_source_backup/`, rebuilt weekly inventory and reconciled unit/gross/net/gross-profit sums exactly.
- Copied and corrected the expanded dataset builder date-key normalization so regeneration will not recreate the all-zero join defect.
- Implemented dataset-native propensity evaluation: six model families, validation-based selection, later untouched test, calibration, separate four-merchant holdout diagnostic and fixed promotion gate. XGBoost AUC 0.8702 vs deterministic AUC 0.8535 (gain 0.0167), ECE 0.0104; gate failed on AUC gain, so deterministic PULSE ranking remains active.
- Added a versioned LightGBM SKU-demand forecast. Temporal test MAE 2.4833 vs seasonal-naive 3.3379 units/SKU/day. Inference artifact is refit on all observed history only after temporal evaluation and is synthetic-demo-only.
- Evaluated future spend and conditional next-purchase timing. Documented the future spend model's negative test R² and the absence of VALIDATION/TEST labels for 60-day churn; no labels were fabricated.
- Connected expanded aggregate tools to the copilot for sales, customer health, products, inventory plus seven-day SKU forecast, support, profile/knowledge and campaign simulation. Tools require synthetic merchant status plus exact merchant ID; customer/ticket IDs and raw support messages are excluded. Real merchants do not receive the synthetic data.
- Enforced server-side synthetic-data disclosure for provider responses. Campaign simulation remains diagnostic only; it is excluded from model training and campaign outcome feedback.
- Updated CLI so default `evaluate-ml` trains/evaluates the installed user dataset; `--legacy-p1` explicitly selects the slower older evaluator. Updated ML reports, README, Copilot documentation, progress and test reports.
- Removed the old isolated SQLite sandbox, its artifacts and scripts from the active workspace. Checkpoint 03 remains intact as a recovery snapshot.
- Test suites passed separately: copilot 17, assurance 30, dataset ML evaluation 2, ML split/model-card checks 3, CLI seed/reconcile 1. The older expensive P1 evaluation test timed out before being replaced by the dataset-native active-pipeline test. Frontend npm install timed out at 180 seconds; Vitest/build/lint/browser runtime remain unverified.


## 2026-11-29 — Checkpoint 04 finalization: GenAI evaluation, date truth and evidence UI
- Expanded tool routing against the supplied `genai_eval_questions.csv` in English, Hindi and Hinglish; fixed previously uncovered “sell yesterday” and Hinglish opening-hours wording. The deterministic router now selects the mapped tool for 648/648 utterances. This is routing coverage only, not LLM answer accuracy.
- Added `backend/scripts/evaluate_genai_dataset.py`, `docs/GENAI_EVALUATION.md` and `backend/models/genai_tool_routing_report.json`; included the 648-route check in the copilot tests.
- Added exact-date sales lookup: “yesterday” resolves relative to the installed dataset's own history end; explicit dates are matched exactly; missing rows or unspecified exact dates are reported as unavailable without substituting a different day.
- Expanded merchant evidence with latest available daily sales and last-seven-day series, category-level growth, repeat/high-value aggregate counts, and all currently valid language-matched synthetic merchant knowledge documents.
- Updated deterministic English/Hindi/Hinglish fallback to use these aggregate facts and preserve synthetic / simulated-data disclosures.
- Added compact synthetic evidence cards to the integrated Copilot UI for sales, customer aggregates, product/category performance, inventory, seven-day demand, support and campaign simulation. No customer/ticket record identifiers are rendered.
- Final focused tests run separately: copilot 22, assurance 30, ML split/model-card 3, dataset ML evaluation 2, CLI 1, dataset-builder regression 1 = **59 passed**. `compileall` passed. Frontend JS/JSX parser check across 60 source files and `node --check src/app/api.js` passed.
- Tried `npm ci` again; blocked by `EAI_AGAIN` resolving `registry.npmjs.org`, npm exit-handler failure, and Node v22.16.0 below the jsdom@31 engine floor. Frontend Vitest/build/lint and real-browser voice remain unverified. No provider key or real Paytm integration was invented. Baseline audit: all 340 original files are either in place or preserved byte-identically in the dated P1 data backup (29 moved, 0 missing). Compared with Checkpoint 03, only the copilot API implementation file changed; public API contracts and existing payment/campaign routes remain unchanged.

- Final multi-merchant smoke: all 12 exact dataset merchant IDs returned profile, daily sales, aggregate customer health, product/category, inventory, support, language-matched knowledge, campaign simulation and seven-day SKU forecast evidence (`ALL_12_MERCHANT_SCOPES_OK`).
