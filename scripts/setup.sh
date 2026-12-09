#!/usr/bin/env bash
# One-time setup for Linux/macOS: virtualenv, packages, Chromium, .env and database.
set -euo pipefail
cd "$(dirname "$0")/.."

PY=${PYTHON:-python3}
command -v "$PY" >/dev/null || { echo "Python 3.10+ is required."; exit 1; }
command -v ffmpeg >/dev/null || { echo "FFmpeg is required (apt install ffmpeg / brew install ffmpeg)."; exit 1; }

[ -d .venv ] || "$PY" -m venv .venv
# shellcheck disable=SC1091
source .venv/bin/activate

echo "[1/4] Installing Python packages..."
pip install --disable-pip-version-check -q -r requirements.txt
echo "[2/4] Installing headless Chromium..."
python -m playwright install chromium
echo "[3/4] Settings file..."
if [ ! -f .env ]; then
  cp .env.example .env
  echo ".env created from .env.example - edit it (DATABASE_KIND, DB_PASSWORD, API keys) and run this script again."
  exit 0
fi
echo "[4/4] Setting up the database..."
python manage.py setup-db
python manage.py check || true
echo "Done. Start with: scripts/start.sh"
