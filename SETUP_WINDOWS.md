# PULSE — Windows (PowerShell) setup

Prerequisites: Python 3.11+ (3.13 was used for the verification run), Node.js 20+ (22 used), Git optional. Run from the unzipped `PULSE` folder.

## One-command helpers
```powershell
Set-ExecutionPolicy -Scope Process Bypass      # only for this PowerShell window
.\scripts\setup-windows.ps1                    # venv + Python deps + frontend deps
.\scripts\run-backend.ps1                      # terminal 1: migrate, seed, demo-reset, start API on :8000
.\scripts\run-frontend.ps1                     # terminal 2: Vite dev server on :5173
```
Open `http://localhost:5173/app` and pick a demo shop.

## Manual steps (equivalent)
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt -r PULSE-P1-DATA-ENGINEERING\requirements.txt
pip install -r backend\requirements-ml-extras.txt     # REQUIRED to pass the full backend test suite (see note)
cd backend
$env:DATABASE_URL="sqlite:///./pulse_dev.db"
$env:PULSE_DEMO_MODE="1"
$env:FRONTEND_URL="http://localhost:5173"
alembic upgrade head
python -m app.cli seed
python -m app.cli demo-reset
uvicorn app.main:app_factory --factory --reload --port 8000
```
```powershell
cd frontend
npm install
npm run dev
```

> **Note on `requirements-ml-extras.txt`:** the handoff called it optional. In the verification run, without `lightgbm`
> three tests in `backend/tests/test_copilot.py` failed (the saved SKU-forecast model needs it to load); after installing it the
> full backend suite passed. Install it to run the complete test suite.
>
> **Not verified on Windows:** the `.ps1` helpers and these steps were written from the handoff's supplied commands and were
> executed only in the Linux verification environment's equivalent commands, not in PowerShell on Windows.

## Optional keys (names only; set in your own shell or a local `.env` you never share)
```powershell
$env:GEMINI_API_KEY="<your key>"          # assistant answers
$env:ELEVENLABS_API_KEY="<your key>"      # spoken replies / speech-to-text
```
Full list: `docs/ENVIRONMENT_VARIABLES.md`. Without keys the app uses documented fallbacks (deterministic answers, browser voice).

## Running the tests on Windows
```powershell
cd backend; python -m pytest -q; cd ..
cd PULSE-P1-DATA-ENGINEERING; $env:PYTHONPATH="src"; python -m pytest -q; cd ..
cd frontend; npm ci; npm test; npm run build
# Playwright E2E: start the demo backend (above), then:
npx vite preview --port 4173          # separate terminal
pip install playwright; python -m playwright install chromium
python e2e\routes.py; python e2e\growth.py
```
`backend` tests take roughly 2–3 minutes; run them in a normal terminal rather than a tool with a short time limit.

## Troubleshooting
- `Activate.ps1` blocked: `Set-ExecutionPolicy -Scope Process Bypass`.
- Port busy: change `--port` and set `PULSE_API_PROXY` for the frontend.
- Stale demo data: `python -m app.cli demo-reset` (from `backend`).
