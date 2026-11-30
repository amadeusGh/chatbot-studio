#!/usr/bin/env bash
# Run the background worker (polling, webhooks, AI queue, outbox).
set -euo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/_common.sh"
cd "$ROOT/backend"
exec "$PYTHON_BIN" worker.py
