# Runs backend, P1, Vitest and the production build. Playwright E2E needs the demo backend + vite preview (see SETUP_WINDOWS.md).
$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
. "$root\.venv\Scripts\Activate.ps1"
Push-Location "$root\backend"; python -m pytest -q; Pop-Location
Push-Location "$root\PULSE-P1-DATA-ENGINEERING"; $env:PYTHONPATH = "src"; python -m pytest -q; Pop-Location
Push-Location "$root\frontend"; npm ci; npm test; npm run build; Pop-Location
