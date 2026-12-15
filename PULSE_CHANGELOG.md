# PULSE — Changelog

Entries cover only changes made in the verification/documentation pass of 29 Nov 2026 on top of the emergency checkpoint.
Application source code, tests, migrations and frontend code were **not modified**.

## Added
- `PULSE_PROGRESS.md`, `PULSE_CHANGELOG.md`, `PULSE_TEST_REPORT.md`.
- `docs/ENVIRONMENT_VARIABLES.md` — variable names only, derived from `backend/app/config.py`, `docker-compose.yml`, P1 settings, `frontend/vite.config.js`, `frontend/src`, `frontend/e2e`. No `.env` file was opened.
- `docs/JUDGE_DEMO_FLOW.md`.
- `SETUP_WINDOWS.md`, `scripts/setup-windows.ps1`, `scripts/run-backend.ps1`, `scripts/run-frontend.ps1`, `scripts/run-tests.ps1`.
- `backend/scripts/generate_api_contracts.py` — regenerates the operation tables of `docs/API_CONTRACTS.md` from `docs/openapi.json`.
- `docs/test-evidence/*.log` — redacted raw output of this pass's test runs.

## Changed
- `docs/API_CONTRACTS.md`: regenerated from `docs/openapi.json`; **117 operations** across 14 groups (was 68, now includes growth, voice, merchant-copilot, internal-paytm). Hand-written conventions, "Blueprint page APIs" and "Key response shapes" sections preserved.
- `README.md`, `STATUS.md`, `docs/KNOWN_LIMITATIONS.md`: updated to current verified results and boundaries (older STATUS figures kept as labelled history).
- `backend/scripts/run_all_checks.sh`: now also installs `requirements-ml-extras.txt`, because the full backend suite needs `lightgbm` (see test report).

## Fixed
- Nothing in application code. The only failures seen (3 tests in `backend/tests/test_copilot.py`) were an environment gap (`lightgbm` not installed) and passed after installing the extras.
