# Starts the Vite dev server on :5173 (proxies /api to the backend on :8000). Run from the PULSE root.
$ErrorActionPreference = "Stop"
Set-Location (Join-Path (Split-Path -Parent $PSScriptRoot) "frontend")
if (-not (Test-Path node_modules)) { npm install }
npm run dev
