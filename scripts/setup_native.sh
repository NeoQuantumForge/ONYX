#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT_DIR}"

UPDATE_LOCK=false
INSTALL_DEV=true
for arg in "$@"; do
  case "${arg}" in
    --update-lock) UPDATE_LOCK=true ;;
    --prod) INSTALL_DEV=false ;;
    -h|--help)
      echo "Usage: ./scripts/setup_native.sh [--prod] [--update-lock]"
      echo "  ONYX_VENV=/path/to/venv   Optional custom virtualenv path (default: backend/.venv)"
      exit 0
      ;;
    *)
      echo "[ONYX] Unknown option: ${arg}" >&2
      exit 2
      ;;
  esac
done

echo "[ONYX] Preparing native development workspace in ${ROOT_DIR}"

if ! command -v python3 >/dev/null 2>&1; then
  echo "[ONYX] ERROR: python3 is required (>= 3.12)." >&2
  exit 1
fi
if ! command -v node >/dev/null 2>&1 || ! command -v npm >/dev/null 2>&1; then
  echo "[ONYX] ERROR: node (>= 20) and npm are required." >&2
  exit 1
fi

python3 - <<'PY'
import sys
if sys.version_info < (3, 12):
    raise SystemExit(f"[ONYX] ERROR: Python >= 3.12 required, found {sys.version.split()[0]}")
PY

if [ ! -f ".env" ]; then
  cp .env.example .env
  echo "[ONYX] Created .env from .env.example"
fi

mkdir -p captures reports logs experiments/scenarios experiments/configurations experiments/datasets

VENV_DIR="${ONYX_VENV:-${ROOT_DIR}/backend/.venv}"
echo "[ONYX] Setting up Python virtual environment in ${VENV_DIR}"
if [ ! -d "${VENV_DIR}" ]; then
  python3 -m venv "${VENV_DIR}"
fi
"${VENV_DIR}/bin/pip" install --upgrade pip
if [ "${INSTALL_DEV}" = true ]; then
  "${VENV_DIR}/bin/pip" install -r "${ROOT_DIR}/backend/requirements-dev.txt"
else
  "${VENV_DIR}/bin/pip" install -r "${ROOT_DIR}/backend/requirements.txt"
fi
if [ "${UPDATE_LOCK}" = true ]; then
  "${VENV_DIR}/bin/pip" freeze > "${ROOT_DIR}/backend/requirements.lock"
  echo "[ONYX] Updated backend/requirements.lock"
fi

echo "[ONYX] Installing frontend dependencies"
cd "${ROOT_DIR}/frontend"
if [ -f "package-lock.json" ]; then
  npm ci --no-audit --no-fund
else
  npm install --no-audit --no-fund
fi

echo "[ONYX] Running environment capability verification"
cd "${ROOT_DIR}"
"${VENV_DIR}/bin/python" scripts/check_env.py
echo "[ONYX] Setup complete."
echo "[ONYX] Next steps:"
echo "  Backend : cd backend && source \"${VENV_DIR}/bin/activate\" && uvicorn app.main:app --reload --host 127.0.0.1 --port 8000"
echo "  Frontend: cd frontend && npm run dev"
