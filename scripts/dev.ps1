# Local development on Windows (PowerShell). Run from the project root:  .\scripts\dev.ps1
# Starts the API (with the embedded worker) on :8000 and the Vite dev server on :5173.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
if (-not (Test-Path "$root\.venv")) { python -m venv "$root\.venv" }
& "$root\.venv\Scripts\python.exe" -m pip install -q -r "$root\backend\requirements-dev.txt"
Start-Process -WorkingDirectory "$root\backend" -FilePath "$root\.venv\Scripts\python.exe" `
  -ArgumentList "-m", "uvicorn", "app.main:app", "--reload", "--port", "8000"
Set-Location "$root\frontend"
if (-not (Test-Path "node_modules")) { npm install }
npm run dev
