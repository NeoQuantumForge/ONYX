"""Phase 2 netlab profile stub for onyx-labd.

Validates least-privilege capabilities (CAP_NET_ADMIN, CAP_NET_RAW, CAP_SYS_ADMIN without
privileged mode), verifies network_mode: none isolation, and writes a status sentinel to
ONYX_RUNTIME_DIR/labd-stub.json.

Deliberately does NOT bind labd.sock in Phase 2 so backend capability detection continues to
report Phase 7 features (namespaced_tor, traffic_emulation, live_capture) as unavailable until
the typed JSON-RPC daemon and cleanup journal are implemented in Phase 7.
"""

from __future__ import annotations

import json
import os
import signal
import sys
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from labd import LABD_RPC_IMPLEMENTED, __version__
from labd.capabilities import (
    inspect_lab_capabilities,
    inspect_lab_tools,
    inspect_network_isolation,
)

STUB_SENTINEL_DEFAULT = Path("/tmp/onyx-labd-stub.json")  # noqa: S108


def sentinel_path(custom_path: Path | None = None) -> Path:
    if custom_path is not None:
        return custom_path
    override = os.environ.get("ONYX_LABD_STUB_PATH")
    if override:
        return Path(override).expanduser()
    return STUB_SENTINEL_DEFAULT


def _log(event: str, **fields: Any) -> None:
    record = {
        "timestamp": datetime.now(UTC).isoformat(),
        "logger": "onyx.labd.stub",
        "event": event,
        **fields,
    }
    line = json.dumps(record, sort_keys=True)
    print(line, flush=True)

    log_dir_raw = os.environ.get("ONYX_LOG_DIR")
    if log_dir_raw:
        try:
            log_file = Path(log_dir_raw) / "labd.log"
            with log_file.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")
        except OSError:
            pass


def build_stub_status() -> dict[str, Any]:
    return {
        "version": __version__,
        "pid": os.getpid(),
        "uid": os.getuid(),
        "status": "phase2_stub",
        "rpc_implemented": LABD_RPC_IMPLEMENTED,
        "started_at": datetime.now(UTC).isoformat(),
        "capabilities": inspect_lab_capabilities(),
        "network": inspect_network_isolation(),
        "tools": inspect_lab_tools(),
    }


def main() -> int:
    stop_event = threading.Event()

    def _handle_signal(signum: int, _frame: object) -> None:
        _log("labd_stub_signal_received", signal=signum)
        stop_event.set()

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    target = sentinel_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    status = build_stub_status()
    target.write_text(json.dumps(status, indent=2) + "\n", encoding="utf-8")
    os.chmod(target, 0o644)

    _log(
        "labd_phase2_stub_started",
        sentinel=str(target),
        rpc_implemented=LABD_RPC_IMPLEMENTED,
        required_caps_present=status["capabilities"]["required_present"],
        privileged_detected=status["capabilities"]["privileged_detected"],
        loopback_only=status["network"]["loopback_only"],
    )

    try:
        while not stop_event.is_set():
            stop_event.wait(timeout=1.0)
    finally:
        target.unlink(missing_ok=True)
        _log("labd_phase2_stub_stopped", sentinel_removed=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
