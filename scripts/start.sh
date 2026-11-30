#!/usr/bin/env bash
# Serve the built SPA and the API from one process.
set -euo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/_common.sh"

if [[ ! -f "$ROOT/frontend/dist/index.html" ]]; then
  echo "frontend/dist is missing; building it first..."
  (cd "$ROOT/frontend" && npm run build)
fi

cd "$ROOT/backend"
exec "$PYTHON_BIN" -m uvicorn app.main:app --host "${HOST:-0.0.0.0}" --port "${PORT:-8000}"
