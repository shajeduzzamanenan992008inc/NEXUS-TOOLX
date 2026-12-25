#!/usr/bin/env bash
set -euo pipefail

echo "==> Creating Python 3.12 virtual environment..."
if command -v uv >/dev/null 2>&1; then
  uv venv --python 3.12 .venv
  uv pip install --python .venv/bin/python -r requirements-dev.txt
else
  python3.12 -m venv .venv
  .venv/bin/python -m pip install -r requirements-dev.txt
fi

if [ ! -f .env ]; then
  cp .env.example .env
  echo "==> Created .env from .env.example — override secrets before production."
fi

echo "==> Initializing database..."
.venv/bin/python main.py init-db

echo "==> Building React + TypeScript dashboard..."
(cd dashboard && npm install && npm run build)

echo "==> Setup complete. Start API with: .venv/bin/python main.py api"
