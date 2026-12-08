"""Container healthcheck for onyx-labd (`python -m labd.healthcheck`)."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from labd.__main__ import sentinel_path


def check_health(custom_path: Path | None = None) -> tuple[bool, str]:
    target = sentinel_path(custom_path)
    if not target.exists():
        return False, f"Sentinel file not found: {target}"
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return False, f"Invalid sentinel JSON: {exc}"

    pid = data.get("pid")
    if not isinstance(pid, int) or pid <= 0:
        return False, "Missing or invalid PID in sentinel"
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


def main() -> int:
    ok, reason = check_health()
    if not ok:
        print(f"labd unhealthy: {reason}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
