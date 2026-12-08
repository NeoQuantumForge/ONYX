#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT_DIR}"

echo "[ONYX] Preparing native development workspace in ${ROOT_DIR}"

if [ ! -f ".env" ]; then
  cp .env.example .env
  echo "[ONYX] Created .env from .env.example"
fi

mkdir -p captures reports logs experiments/scenarios experiments/configurations experiments/datasets

echo "[ONYX] Setting up Python virtual environment in backend/.venv"
cd "${ROOT_DIR}/backend"
if [ ! -d ".venv" ]; then
  python3 -m venv .venv
fi
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/pip freeze > requirements.lock

echo "[ONYX] Installing frontend dependencies"
cd "${ROOT_DIR}/frontend"
npm install --no-audit --no-fund

echo "[ONYX] Running environment capability verification"
cd "${ROOT_DIR}"
backend/.venv/bin/python scripts/check_env.py
echo "[ONYX] Setup complete."
