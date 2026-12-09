"""Container and native healthcheck for onyx-labd (`python -m labd.healthcheck`)."""

from __future__ import annotations

import json
import os
import socket
import sys
from pathlib import Path

from labd.__main__ import default_socket_path, sentinel_path


def ping_labd_socket(sock_path: Path, *, timeout_s: float = 2.0) -> tuple[bool, str]:
    """Perform a live `lab.ping` RPC round-trip over the onyx-labd Unix socket."""
    if not sock_path.exists():
        return False, f"labd socket not found: {sock_path}"
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.settimeout(timeout_s)
    try:
        sock.connect(str(sock_path))
        req = json.dumps({"id": "hc-1", "method": "lab.ping", "params": {}}) + "\n"
        sock.sendall(req.encode("utf-8"))
        buf = b""
        while b"\n" not in buf:
            chunk = sock.recv(4096)
            if not chunk:
                break
            buf += chunk
        if not buf:
            return False, "Empty response from labd socket"
        resp = json.loads(buf.decode("utf-8").splitlines()[0])
        if not resp.get("ok"):
            return False, f"lab.ping failed: {resp.get('error')}"
        result = resp.get("result") or {}
        caps = result.get("capabilities") or {}
        if not caps.get("required_present", False):
            return False, f"Required lab capabilities missing: {caps}"
        if caps.get("privileged_detected", True):
            return False, "Refusing healthy status: privileged mode detected"
        return True, "ok"
    except (OSError, json.JSONDecodeError) as exc:
        return False, f"labd socket ping error: {exc}"
    finally:
        sock.close()


def check_health(custom_path: Path | None = None) -> tuple[bool, str]:
    """Check health via status sentinel file (unit-testable) and live RPC socket when present."""
    if custom_path is not None:
        target = custom_path
        if not target.exists():
            return False, f"Status file not found: {target}"
        try:
            data = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return False, f"Invalid status JSON: {exc}"

        pid = data.get("pid")
        if not isinstance(pid, int) or pid <= 0:
            return False, "Missing or invalid PID in status file"
        try:
            os.kill(pid, 0)
        except OSError as exc:
            return False, f"labd process {pid} is not running: {exc}"

        caps = data.get("capabilities", {})
        if not caps.get("required_present", False):
            return False, f"Required lab capabilities missing: {caps}"
        if caps.get("privileged_detected", True):
            return False, "Refusing healthy status: container appears to be running privileged"
        return True, "ok"

    # Live container/daemon healthcheck: verify RPC socket ping directly
    sock = default_socket_path()
    if sock.exists():
        return ping_labd_socket(sock)
    return check_health(sentinel_path())


def main() -> int:
    ok, reason = check_health()
    if not ok:
        print(f"labd unhealthy: {reason}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
