#!/usr/bin/env bash
# Install backend and frontend dependencies.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON="${PYTHON:-python3}"

echo "==> Backend"
cd "$ROOT/backend"
if [[ ! -d .venv ]]; then
  "$PYTHON" -m venv .venv
fi
.venv/bin/python -m pip install --upgrade pip
.venv/bin/pip install -r requirements.txt

echo "==> Frontend"
cd "$ROOT/frontend"
npm install

echo
echo "Done. Start the stack with:"
echo "  ./scripts/dev-api.sh      # http://127.0.0.1:8000"
echo "  ./scripts/dev-worker.sh"
echo "  ./scripts/dev-web.sh      # http://127.0.0.1:5173"
echo
echo "Default login: admin / admin123"
