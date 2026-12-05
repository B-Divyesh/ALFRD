#!/usr/bin/env bash
# Start Proven locally on :8000. Uses .env if present; with no keys everything runs in dry-run mode.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -d data/pack/clients ] || scripts/fetch_pack.sh
.venv/bin/python scripts/seed_demo.py "$@"
exec .venv/bin/uvicorn proven.app:app --host 0.0.0.0 --port "${PORT:-8000}"
