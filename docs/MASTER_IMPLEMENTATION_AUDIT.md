# PULSE — master implementation audit

Audit date: 29 November 2026. Every result below was executed in this environment unless marked otherwise.

## 1. What was supplied (baseline, before any change)

| Component | Location | Baseline check | Result |
|---|---|---|---|
| P1 data engineering | `PULSE-P1-DATA-ENGINEERING/` | `PYTHONPATH=src pytest -q` (pyarrow installed this time) | **84 passed** |
| P2 all-channel payment backend | `backend/` | `pytest -q` | **73 passed** |
| P3 animated landing page | `frontend/` (was `pulse-landing`) | `npm ci && npm run build` | **builds** (one 603 kB JS chunk) |
| Docs | `STATUS.md`, `docs/ALL_CHANNEL_INTEGRATION_ARCHITECTURE.md`, `README.md`, masterplan, pitch, competitor analysis, design blueprint, Paytm feed guide | read | — |

Baseline is preserved as the first two commits of the repository (`git log`).

### Baseline findings

- **Implemented and working:** P1 pipeline/segments/eligibility/evidence packs; Paytm PG checkout with server-side status verification, signed webhooks, replay protection, refunds and reconciliation; Paytm DQR and POS/ECR routes (mock-tested); provider-connection registry, HMAC bridge and CSV statement import; invoices with SKU lines and split tenders; customer-impact, customer-cohort and product-impact endpoints; Alembic migrations 0001–0002 (SQLite-tested).
- **Missing / incomplete:**
  - No campaign object or lifecycle: no preflight, approval, freeze, assignment engine, execution, integrity monitor, economic engine or KEEP/CHANGE/STOP/INCONCLUSIVE decision. Assignments were free-form uploads.
  - No intelligence module (no scoring, no recommendations, no evaluation, no forecasting beyond a run-rate).
  - No merchant accounts, sessions, roles, settings or audit log (API keys only).
  - No demo mode or reproducible proof scenarios.
  - No explanation layer.
  - Frontend was a marketing story only: no API calls, no merchant screens, no payments view.
  - PostgreSQL never exercised; no Dockerfiles for the app; process-local SSE.
  - P1 suite had not been verified in the previous run (missing pyarrow).
- **Broken integrations found:** none in existing code paths. Gaps were missing modules, not bugs. Two latent issues fixed: payment display lacked `REVERSED`; `issue_stream_token` failed for merchants with no API key (session-only users).
- **Duplicate schemas:** none created. P2 intelligence calls P1's own `compute_customer_features`, `assign_segments` and `compute_eligibility` via `app/p1_bridge.py`; there is no second segmentation engine.

## 2. What exists now

| Area | Delivered | Evidence |
|---|---|---|
| Campaign assurance | `backend/app/assurance/` — preflight (12 checks), seeded stratified assignment frozen at approval with config hash, owner-only approval with explicit confirmation, simulated / in-store channels with labelled receipts, integrity monitor (9 checks incl. sample-ratio test, contamination, feed gaps, latency, budget), causal + economic engine (Newcombe CI for conversion lift, Welch CIs for revenue / units / contribution), deterministic verdict + validity grade, feedback record | `tests/test_assurance.py` (30 tests) |
| Intelligence (P2) | `backend/app/intelligence/` — deterministic opportunity scoring on P1 features, recommendation engine (margin, stock, consent, budget, past-outcome aware), SKU forecasting with backtested method selection, offline ML evaluation | `docs/ML_EVALUATION.md`, `tests/test_ml_evaluation.py` |
| Explanations | `assurance/explain.py` — English + Hinglish templates, numbers only from evidence, guard rejecting any LLM text with invented numbers | tests |
| Accounts | register / login / logout / me, scrypt passwords, 12 h sessions (hash stored), OWNER/STAFF/VIEWER roles, login rate limit | tests |
| Settings | display name, UPI destination (validated, always "not verified" until confirmed out of band), language, budget cap | tests |
| Audit trail | every account, settings and lifecycle action | `GET /api/v1/audit` |
| Demo mode | 8 seeded scenarios run through the real lifecycle; `PULSE_DEMO_MODE` gate; demo session, advance clock, simulated payments | tests + browser run |
| Merchant app | 10 sections inside the same single page after the animated story, mobile bottom dock, swipe, PWA | browser walkthrough desktop + mobile, 0 console errors |
| Migrations | `0003_assurance` (additive only) | SQLite + **PostgreSQL 16** up/down/up, 0 schema diffs |
| Deployment | `backend/Dockerfile`, `frontend/Dockerfile` + nginx, root `docker-compose.yml`, `DEPLOYMENT.md` | gunicorn command verified; images **not built** (no Docker daemon here) |

## 3. Test results (final run)

See `STATUS.md` for the exact commands and counts of the final run.

## 4. Payment activation blockers (unchanged by code)

Real Paytm PG / DQR / ECR credentials and approvals, public HTTPS callback URLs, an authorised acquirer/PSP feed for the static QR / UPI ID, and a real end-to-end staging transaction. Details: `docs/PAYMENT_ACTIVATION.md`.

## 5. ML readiness

Deterministic engine ships. Trained models were evaluated chronologically and did not meet the pre-set ship rule (AUC gain 0.0195 < 0.02; ECE 0.066 > 0.05). Uplift modelling requires real randomised outcomes, which the feedback table now collects. `docs/ML_EVALUATION.md`.

## 6. Frontend readiness

Production build passes; Vitest 9 passed; desktop (1440×900) and mobile (390×844) walkthroughs with no horizontal overflow and no console errors. Not yet tested on physical devices or Safari.

## 7. Deployment blockers

Docker images unbuilt here; no HTTPS host; process-local SSE broker and rate limiter (single worker until Redis is added); secrets manager, backups, monitoring and a security review are still required. `docs/KNOWN_LIMITATIONS.md`, `docs/SECURITY_CHECKLIST.md`.
