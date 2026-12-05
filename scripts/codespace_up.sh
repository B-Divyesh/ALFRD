#!/usr/bin/env bash
# One command on a fresh Codespace / VM:  bash scripts/codespace_up.sh
#   installs Python deps, ffmpeg, Lean (elan) and the Keane & Keith pack, builds the Lean library,
#   then starts the server on :8000. In a Codespace, PUBLIC_BASE_URL is set to the forwarded URL;
#   make port 8000 public (Ports tab > right-click > Port visibility > Public) so Twilio/ElevenLabs/Devin can reach it.
set -euo pipefail
cd "$(dirname "$0")/.."
command -v ffmpeg >/dev/null || (sudo apt-get update -qq && sudo apt-get install -y -qq ffmpeg)
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q -r requirements.txt
if ! command -v lake >/dev/null && [ ! -x "$HOME/.elan/bin/lake" ]; then
  curl -sSfL https://raw.githubusercontent.com/leanprover/elan/master/elan-init.sh | sh -s -- -y --default-toolchain none
fi
export PATH="$HOME/.elan/bin:$PATH"
(cd lean && lake build)
[ -d data/pack/clients ] || scripts/fetch_pack.sh
[ -f .env ] || { cp .env.example .env; chmod 600 .env; echo "created .env from .env.example - add keys"; }
if [ -n "${CODESPACE_NAME:-}" ]; then
  url="https://${CODESPACE_NAME}-8000.${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN:-app.github.dev}"
  sed -i "s#^PUBLIC_BASE_URL=.*#PUBLIC_BASE_URL=${url}#" .env
  echo "PUBLIC_BASE_URL=${url}"
fi
[ "${1:-}" = "--install-only" ] && exit 0
.venv/bin/python scripts/seed_demo.py
exec .venv/bin/uvicorn proven.app:app --host 0.0.0.0 --port 8000
