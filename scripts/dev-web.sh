#!/usr/bin/env bash
# Run the Vite dev server (proxies /api to the API on port 8000).
set -euo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/_common.sh"
cd "$ROOT/frontend"
exec npm run dev
