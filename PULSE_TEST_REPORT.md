# PULSE — Test report

Run date: **29 Nov 2026** (Asia/Calcutta session). Environment: Linux, Python 3.13.18, Node 22.23.5, npm 10.9.9,
Google Chrome for Testing 153.0.8010.12 driven by Playwright (Python). SQLite throw-away databases outside the project folder.
Raw (redacted) logs: `docs/test-evidence/`. Everything in section A was executed in this session; section B is carried-over history and is **not** proof of the current state.

## A. Fresh results (this verification pass, on the checkpoint codebase)

| Suite | Command (from repo root) | Result | Exit | Evidence |
|---|---|---|---|---|
| Backend — run 1, extras NOT installed | `cd backend && python -m pytest -q` | **179 passed, 3 failed** (142.65 s) | 1 | `backend_run1_without_ml_extras.log` |
| Backend — run 2, with `requirements-ml-extras.txt` | `cd backend && python -m pytest -q` | **182 passed, 0 failed** (127.72 s) | 0 | `backend_run2_with_ml_extras.log` |
| P1 data engineering | `cd PULSE-P1-DATA-ENGINEERING && PYTHONPATH=src python -m pytest -q` | **84 passed** (24.81 s) | 0 | `p1_suite.log` |
| Frontend unit (Vitest 5.1.2) | `cd frontend && npm ci && npm test` | **21 passed** in 3 files | 0 | `frontend_vitest.log` |
| Frontend production build (Vite 8) | `npm run build` | built successfully | 0 | `frontend_build.log` |
| Playwright `e2e/routes.py` | demo backend + `npx vite preview --port 4173` | **44 PASS, 0 FAIL** ("ALL PASSED") | 0 | `e2e_routes.log` |
| Playwright `e2e/growth.py` | same | **53 PASS, 0 FAIL** ("ALL PASSED", 0 console errors) | 0 | `e2e_growth.log` |

### The 3 backend failures in run 1 (cause established, no code change)
`tests/test_copilot.py::test_expanded_synthetic_dataset_is_merchant_scoped_and_aggregate_only`,
`::test_llm_copilot_response_gets_server_enforced_synthetic_label`,
`::test_expanded_dataset_returns_daily_sales_category_customer_and_language_matched_kb`.
Cause: `ModuleNotFoundError: No module named 'lightgbm'` when the saved SKU-forecast model is unpickled. After
`pip install -r backend/requirements-ml-extras.txt`, the three tests passed (22/22 in `test_copilot.py`) and the full
suite passed (182). This was an **environment dependency gap, not a code regression**; application code and tests were not modified.
The "optional" extras file is therefore required for the complete backend suite; setup docs and `backend/scripts/run_all_checks.sh` now say so.

### Test-run caveats
- The E2E growth script replaces the browser speech engine with a scripted fake (as documented in the script), so it verifies the voice **flow**, not real audio, ElevenLabs or Gemini.
- E2E ran against SQLite with `PULSE_DEMO_MODE=1`; no Gemini/ElevenLabs/Paytm credentials were present, so only fallback paths were exercised.
- The tests were not run on PostgreSQL, Docker, Windows/PowerShell, Safari/iOS or physical devices in this pass.
- Backend, P1 and Vitest counts are the runner's printed totals; Playwright counts are counts of `PASS` lines in the script output.

## B. Historical / previously reported (not re-verified as a whole)

| Item | Earlier figure | Source | Relation to fresh result |
|---|---|---|---|
| Backend | 109 passed | older `STATUS.md` snapshot | superseded; fresh 182 |
| Backend | 177 passed on last full run, +6 later tests passed individually, final total unknown | handoff (user-reported) | fresh full run = **182** (177 + 6 would be 183, so the arithmetic does not match exactly; the printed 182 is authoritative) |
| P1 | 84 passed | STATUS / handoff | **reproduced: 84** |
| Vitest | 12 (old STATUS) / 21 (latest reported) | | **reproduced: 21** |
| Browser routes | 44/44 | STATUS / handoff | **reproduced: 44** |
| Assistant / voice / growth | "about 60" | handoff (approximate) | fresh: **53** PASS lines in `growth.py` (the "about 60" was approximate; no failures) |
| PostgreSQL migration / seed / 8 scenarios, gunicorn run, Alembic round trip | passed | older STATUS | **not re-run now** |
| Mobile/desktop Chrome flows | passed | older STATUS | partly re-covered by the two E2E scripts |

## C. Capability status

Legend: **Tested** = automated test/E2E passed in this pass · **Partial** = some paths tested · **Credential-required** = needs keys not present · **Simulated** = demo/mocked · **Not implemented/not verified**.

| Capability | Status |
|---|---|
| V6 campaign assurance (preflight, approval, holdout, verdict KEEP/CHANGE/STOP/INCONCLUSIVE), 8 demo scenarios | Tested (backend + E2E); data synthetic |
| Tenant isolation, deterministic rules | Tested (backend suite) |
| Separate merchant pages + bottom dock + landing | Tested (routes E2E, Vitest) |
| Growth layer: score, profit leaks, early warning, what-if, budget allocator, CLV, loyalty, referrals, plans, expenses, partner offers, geo view | Tested (backend + growth E2E); outputs synthetic/estimates; A1/A2/A3/B4/B5/D10 labels **UNCONFIRMED** |
| Assistant (text) | Tested with deterministic fallback; Gemini path **credential-required** (unit tests mock it) |
| Voice | Flow tested with a fake speech engine; ElevenLabs **credential-required**; real audio not verified |
| Paytm PG / DQR / ECR, bank / UPI / POS feeds | **Simulated** (fakes); no live connection |
| WhatsApp / SMS delivery | **Not implemented** (simulated or in-store manual) |
| ML models | Evaluated offline; did not clear ship gates; deterministic ranking active |
| PostgreSQL full pytest suite, Docker images, Windows run, Safari/iOS | **Not verified** |
