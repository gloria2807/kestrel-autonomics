#!/usr/bin/env bash
# One-shot local setup for Kestrel (macOS/Linux). CPU only, no credentials needed.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -d .venv ] || python3 -m venv .venv
./.venv/bin/python -m pip install --upgrade pip
./.venv/bin/pip install torch --index-url https://download.pytorch.org/whl/cpu
./.venv/bin/pip install -r requirements.txt
if [ ! -f frontend/dist/index.html ]; then (cd frontend && npm install && npm run build); fi
echo "Setup complete. Start with: ./.venv/bin/python -m backend.app  then open http://127.0.0.1:8000"
