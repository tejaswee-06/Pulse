# PULSE — delivery status

**Latest verification: 29 November 2026** — executed fresh in this pass; exact commands, counts and logs in `PULSE_TEST_REPORT.md` and `docs/test-evidence/`.

| Check | Fresh result |
|---|---|
| Backend `python -m pytest -q` (with `requirements-ml-extras.txt`) | **182 passed**, exit 0 (without the extras: 179 passed / 3 failed — missing `lightgbm`, environment gap) |
| P1 `PYTHONPATH=src python -m pytest -q` | **84 passed** |
| Frontend Vitest | **21 passed** (3 files) |
| Frontend production build | passed |
| Playwright `frontend/e2e/routes.py` | **44/44** |
| Playwright `frontend/e2e/growth.py` (growth, assistant, text + scripted-voice flow) | **53/53** |

Not re-run now: PostgreSQL checks, Docker builds, Windows PowerShell, Safari/iOS/physical devices. Integrations remain simulated or credential-required (see `docs/KNOWN_LIMITATIONS.md`).

---

# Historical snapshots below (older runs; **not** the latest status)

Older snapshot (separate merchant pages + bottom dock). These results were recorded earlier and are kept for history. Route map and changed files: `docs/CHANGES_SEPARATE_PAGES.md`.

## Separate-page restructuring (historical run)

| Check | Result |
|---|---|
| P1 suite | **84 passed**, data byte-identical |
| Backend suite | **109 passed** (adds 5 page-API tests, incl. a demo-reset regression) |
| Frontend unit tests (Vitest) | **12 passed** (adds dock/routing tests) |
| Frontend build | passed; landing and each app page are separate chunks |
| Browser route test `frontend/e2e/routes.py` (Chrome) | **44/44 checks**, run twice in a row: landing has no app elements; Open PULSE → `/app` same tab; each of 8 dock pages loads alone and is highlighted; no top nav in app; Back/Forward; direct URL + refresh on 11 routes; S2 Monitor → result *Change it*; idea → check *Ready* → approve → launch (SIMULATED); payment search; customer row → customer page; brand → landing; no console errors; 390 px: no overflow on 8 pages, dock 4 + More |
| Landing unchanged | pixel comparison vs previous build: identical except the scroll-progress line and scene counter (page is shorter; counter back to the original 8 scenes) |


## Verified by execution (historical run)

| Check | Command | Result |
|---|---|---|
| P1 data engineering suite | `cd PULSE-P1-DATA-ENGINEERING && PYTHONPATH=src python -m pytest -q` | **84 passed**, P1 data files byte-identical before/after |
| Backend suite (P2 payments + assurance + intelligence) | `cd backend && python -m pytest -q` | **109 passed** (73 original + 36 new) |
| Backend compile | `python -m compileall -q app` | passed |
| Alembic on SQLite | upgrade → downgrade → upgrade | passed |
| **Alembic on PostgreSQL 16.15** | `scripts/verify_postgres_url.sh` | up/down/up passed, **0 schema differences** vs models, P1 seed (3 merchants, 4,200 customers, 15,910 transactions), all 8 scenarios reproduce |
| Production server command | `gunicorn "app.main:app_factory()" -k uvicorn.workers.UvicornWorker` on PostgreSQL | health 200, security headers present |
| ML evaluation | `python -m app.cli evaluate-ml` | report regenerated (`docs/ML_EVALUATION.md`); deterministic engine ships |
| Frontend unit tests | `cd frontend && npm test` | **12 passed** |
| Frontend production build | `npm run build` | passed (one 702 kB JS chunk) |
| Browser end-to-end (Chrome, desktop 1440×900) | Playwright scripts in delivery notes | demo onboarding → dashboard → customers → products → ideas → **idea → preflight READY → owner approval → launch (SIMULATED)** → monitor → advance → verdict; **0 console errors** |
| Browser end-to-end (mobile 390×844) | same | bottom dock navigation, simulated payment **Pending → Failed + Unmatched customer**, SSE **Live**, no horizontal overflow, 0 console errors |

## Demo scenarios (verdicts computed by the engine, not hard-coded)

| # | Scenario | Expected | Result (SQLite and PostgreSQL) |
|---|---|---|---|
| S1 | Successful win-back | KEEP | **KEEP**, grade A, net contribution CI fully > 0 |
| S2 | Sales up, profit down | CHANGE / STOP | **CHANGE** |
| S3 | Regulars buy anyway | STOP / INCONCLUSIVE | **STOP** (holdout regulars 98% vs offer 97%) |
| S4 | Data integrity failure | INCONCLUSIVE | **INCONCLUSIVE**, grade F (4-day feed gap, contamination) |
| S5 | Product campaign success | KEEP | **KEEP**, Laddoo KEEP_PROMOTING |
| S6 | Product campaign failure | CHANGE / STOP | **CHANGE**, Rasgulla TEST_DIFFERENT_OFFER |
| S7 | Payment failure | FAILED, never SUCCESS | **FAILED** (+ PENDING shown as pending) |
| S8 | Unmatched payment | SUCCESS + UNMATCHED | **SUCCESS / UNMATCHED**, no invented products |

## Not verified here

- **No real Paytm, bank, UPI acquirer or POS connection.** All provider paths use fakes/mocks; the supplied UPI ID is a display-only setting. See `docs/PAYMENT_ACTIVATION.md`.
- Docker images not built (no Docker daemon available). Full pytest suite not run on PostgreSQL (migrations + seed + scenarios were).
- No physical-device, Safari or iOS testing.

## Definition-of-done tracker

| Item | State |
|---|---|
| P1 preserved and tested | ✅ |
| P2 payment backend integrated and tested | ✅ (mock providers) |
| P2 intelligence implemented and evaluated | ✅ deterministic engine + evaluation; trained model did not meet ship rule |
| P3 merchant application | ✅ separate pages under `/app`, bottom dock; landing at `/` unchanged |
| Animated storytelling | ✅ original scenes kept; Asha shopkeeper character through the app |
| Responsive mobile + desktop | ✅ verified in Chrome emulation |
| Paytm payment interface connects to backend | ✅ code path; ❌ live credentials |
| Payment statuses correct, verified transactions visible | ✅ |
| Cohorts, regular vs new, product sales from invoices | ✅ |
| Campaign create / preflight / approve / assign / monitor / economics / verdict | ✅ |
| Demo scenarios reproducible | ✅ fixed seeds |
| Tenant isolation tested | ✅ |
| Security checks documented | ✅ `docs/SECURITY_CHECKLIST.md` |
| PostgreSQL path validated | ✅ migrations, schema, seed, scenarios |
| Frontend build, backend tests, end-to-end | ✅ |
| Deployment instructions | ✅ `DEPLOYMENT.md` (images unbuilt) |
| External activation blockers documented | ✅ |

## Run everything

```bash
# backend + P1
python -m pip install -r backend/requirements.txt -r PULSE-P1-DATA-ENGINEERING/requirements.txt
(cd PULSE-P1-DATA-ENGINEERING && PYTHONPATH=src python -m pytest -q)
(cd backend && python -m pytest -q)
# PostgreSQL (disposable database)
(cd backend && DATABASE_URL=postgresql+psycopg://user:pass@host:5432/db ./scripts/verify_postgres_url.sh)
# frontend
(cd frontend && npm ci && npm test && npm run build)
```
