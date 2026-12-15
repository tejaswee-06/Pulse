# Migrates, seeds demo data and starts the API on :8000 using a local SQLite file. Run from the PULSE root.
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
. .venv\Scripts\Activate.ps1
Set-Location backend
$env:DATABASE_URL = "sqlite:///./pulse_dev.db"
$env:PULSE_DEMO_MODE = "1"
$env:FRONTEND_URL = "http://localhost:5173"
alembic upgrade head
python -m app.cli seed
python -m app.cli demo-reset
uvicorn app.main:app_factory --factory --reload --port 8000
