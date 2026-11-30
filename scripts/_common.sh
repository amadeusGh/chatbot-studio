#!/usr/bin/env bash
# Shared helpers for the run scripts.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export ROOT

# Optional local configuration. Copy .env.example to .env to override defaults.
if [[ -f "$ROOT/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$ROOT/.env"
  set +a
fi

if [[ -x "$ROOT/backend/.venv/bin/python" ]]; then
  PYTHON_BIN="$ROOT/backend/.venv/bin/python"
else
  PYTHON_BIN="${PYTHON:-python3}"
fi
export PYTHON_BIN
