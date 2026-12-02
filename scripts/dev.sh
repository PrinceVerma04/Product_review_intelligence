#!/usr/bin/env bash
# Local development (macOS/Linux/Git Bash). Run from the project root:  ./scripts/dev.sh
# Starts the API (with the embedded worker) on :8000 and the Vite dev server on :5173.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PY="$ROOT/.venv/bin/python"; [ -x "$PY" ] || PY="$ROOT/.venv/Scripts/python.exe"
[ -x "$PY" ] || { python3 -m venv "$ROOT/.venv"; PY="$ROOT/.venv/bin/python"; }
"$PY" -m pip install -q -r "$ROOT/backend/requirements-dev.txt"
(cd "$ROOT/backend" && "$PY" -m uvicorn app.main:app --reload --port 8000) &
API_PID=$!
trap 'kill $API_PID' EXIT
cd "$ROOT/frontend" && { [ -d node_modules ] || npm install; } && npm run dev
