#!/usr/bin/env bash
# Starts the render worker in the background and the dashboard in the foreground.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] || { echo ".env is missing. Run scripts/setup.sh first."; exit 1; }
# shellcheck disable=SC1091
[ -d .venv ] && source .venv/bin/activate

python manage.py worker &
WORKER=$!
trap 'kill $WORKER 2>/dev/null || true' EXIT
python manage.py panel
