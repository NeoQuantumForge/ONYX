#!/usr/bin/env bash
# Native Linux launcher for onyx-labd (start | stop | status | panic).
# Usage:
#   sudo ./scripts/onyx-labd.sh start
#   ./scripts/onyx-labd.sh status
#   sudo ./scripts/onyx-labd.sh stop
#   sudo ./scripts/onyx-labd.sh panic
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd -- "${SCRIPT_DIR}/.." && pwd)"
ACTION="${1:-status}"

TARGET_USER="${SUDO_USER:-$(id -un)}"
TARGET_UID="$(id -u "${TARGET_USER}")"
TARGET_GID="$(id -g "${TARGET_USER}")"
TARGET_HOME="$(eval echo "~${TARGET_USER}")"

RUNTIME_DIR="${ONYX_LAB_RUNTIME_DIR:-${ONYX_RUNTIME_DIR:-${TARGET_HOME}/.local/state/onyx/runtime}}"
SOCK_PATH="${ONYX_LABD_SOCKET:-${RUNTIME_DIR}/labd.sock}"
PID_FILE="${RUNTIME_DIR}/labd.pid"
LOG_DIR="${ONYX_LOG_DIR:-${REPO_ROOT}/logs}"
CAPTURE_DIR="${ONYX_CAPTURE_DIR:-${REPO_ROOT}/captures}"
VENV_PYTHON="${ONYX_VENV:-${REPO_ROOT}/backend/.venv}/bin/python"

if [[ ! -x "${VENV_PYTHON}" ]]; then
  VENV_PYTHON="$(command -v python3)"
fi

case "${ACTION}" in
  start)
    if [[ "$(id -u)" -ne 0 ]]; then
      echo "onyx-labd start requires sudo (to acquire CAP_NET_ADMIN, CAP_NET_RAW, CAP_SYS_ADMIN)." >&2
      exit 1
    fi
    mkdir -p "${RUNTIME_DIR}" "${LOG_DIR}" "${CAPTURE_DIR}"
    chown "${TARGET_UID}:${TARGET_GID}" "${RUNTIME_DIR}"
    if [[ -f "${PID_FILE}" ]] && kill -0 "$(cat "${PID_FILE}")" 2>/dev/null; then
      echo "onyx-labd is already running (pid $(cat "${PID_FILE}"))."
      exit 0
    fi
    PYTHONPATH="${REPO_ROOT}/backend" \
    ONYX_LAB_RUNTIME_DIR="${RUNTIME_DIR}" \
    ONYX_LABD_SOCKET="${SOCK_PATH}" \
    ONYX_CAPTURE_DIR="${CAPTURE_DIR}" \
    ONYX_LOG_DIR="${LOG_DIR}" \
    ONYX_LAB_UID="${TARGET_UID}" \
    ONYX_LAB_GID="${TARGET_GID}" \
      nohup "${VENV_PYTHON}" -m labd --socket "${SOCK_PATH}" --runtime-dir "${RUNTIME_DIR}" --log-dir "${LOG_DIR}" --capture-dir "${CAPTURE_DIR}" \
      >>"${LOG_DIR}/labd-stdout.log" 2>&1 &
    LABD_PID=$!
    echo "${LABD_PID}" > "${PID_FILE}"
    chown "${TARGET_UID}:${TARGET_GID}" "${PID_FILE}"
    for _ in $(seq 1 30); do
      if [[ -S "${SOCK_PATH}" ]]; then
        chown "${TARGET_UID}:${TARGET_GID}" "${SOCK_PATH}" 2>/dev/null || true
        echo "onyx-labd started (pid ${LABD_PID}, socket ${SOCK_PATH})."
        exit 0
      fi
      sleep 0.1
    done
    echo "onyx-labd failed to bind ${SOCK_PATH}; inspect ${LOG_DIR}/labd-stdout.log" >&2
    exit 1
    ;;
  stop)
    if [[ -f "${PID_FILE}" ]]; then
      LABD_PID="$(cat "${PID_FILE}")"
      if kill -0 "${LABD_PID}" 2>/dev/null; then
        kill -TERM "${LABD_PID}"
        for _ in $(seq 1 40); do
          kill -0 "${LABD_PID}" 2>/dev/null || break
          sleep 0.2
        done
      fi
      rm -f "${PID_FILE}"
    fi
    rm -f "${SOCK_PATH}"
    echo "onyx-labd stopped."
    ;;
  status)
    PYTHONPATH="${REPO_ROOT}/backend" \
    ONYX_LABD_SOCKET="${SOCK_PATH}" \
      "${VENV_PYTHON}" -m labd.healthcheck && echo "onyx-labd healthy (${SOCK_PATH})" || exit 1
    ;;
  panic)
    PYTHONPATH="${REPO_ROOT}/backend" "${VENV_PYTHON}" -c "
import json, socket, sys
sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
sock.settimeout(10.0)
sock.connect('${SOCK_PATH}')
sock.sendall((json.dumps({'id': 'cli-panic', 'method': 'lab.panic', 'params': {'reason': 'onyx-labd.sh panic'}}) + '\n').encode())
data = sock.recv(65536).decode()
print(data.strip())
"
    ;;
  *)
    echo "Usage: $0 {start|stop|status|panic}" >&2
    exit 2
    ;;
esac
