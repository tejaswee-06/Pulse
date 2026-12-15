# Creates .venv, installs Python and frontend dependencies. Run from the PULSE root.
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
if (-not (Test-Path .venv)) { python -m venv .venv }
. .venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r backend\requirements.txt -r PULSE-P1-DATA-ENGINEERING\requirements.txt
pip install -r backend\requirements-ml-extras.txt
Push-Location frontend; npm install; Pop-Location
Write-Host "Setup complete. Next: .\scripts\run-backend.ps1 and .\scripts\run-frontend.ps1"
