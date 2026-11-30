#!/usr/bin/env bash
# Run the FastAPI admin API with auto-reload.
set -euo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/_common.sh"
cd "$ROOT/backend"
exec "$PYTHON_BIN" -m uvicorn app.main:app --reload --host "${HOST:-127.0.0.1}" --port "${PORT:-8000}"
