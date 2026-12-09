"""Entry point for onyx-labd (`python -m labd`).

Starts the typed AF_UNIX JSON-RPC server, replays the resource journal on boot for crash recovery,
verifies least-privilege capabilities, and cleans up all lab resources on SIGTERM/SIGINT.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import signal
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from labd import LABD_PROTOCOL_VERSION, LABD_RPC_IMPLEMENTED, __version__
from labd.capabilities import inspect_lab_capabilities, inspect_lab_tools, inspect_network_isolation
from labd.journal import ResourceJournal
from labd.ops.common import LabRuntimeState
from labd.ops.lab import op_lab_panic, reconcile_startup_journal
from labd.schemas import DEFAULT_LAB_CIDR, LabPanicParams
from labd.server import LabdServer

STUB_SENTINEL_DEFAULT = Path("/tmp/onyx-labd-status.json")  # noqa: S108


def sentinel_path(custom_path: Path | None = None) -> Path:
    if custom_path is not None:
        return custom_path
    override = os.environ.get("ONYX_LABD_STATUS_PATH") or os.environ.get("ONYX_LABD_STUB_PATH")
    if override:
        return Path(override).expanduser()
    return STUB_SENTINEL_DEFAULT


def default_runtime_dir() -> Path:
    raw = os.environ.get("ONYX_LAB_RUNTIME_DIR") or os.environ.get("ONYX_RUNTIME_DIR") or "/run/onyx-lab"
    return Path(raw).expanduser()


def default_socket_path(runtime_dir: Path | None = None) -> Path:
    override = os.environ.get("ONYX_LABD_SOCKET")
    if override:
        return Path(override).expanduser()
    base = runtime_dir or default_runtime_dir()
    return base / "labd.sock"


def _write_status(target: Path, sock_path: Path) -> dict[str, Any]:
    status: dict[str, Any] = {
        "version": __version__,
        "protocol": LABD_PROTOCOL_VERSION,
        "pid": os.getpid(),
        "uid": os.getuid(),
        "gid": os.getgid(),
        "status": "running",
        "rpc_implemented": LABD_RPC_IMPLEMENTED,
        "socket": str(sock_path),
        "started_at": datetime.now(UTC).isoformat(),
        "capabilities": inspect_lab_capabilities(),
        "network": inspect_network_isolation(),
        "tools": inspect_lab_tools(),
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(status, indent=2) + "\n", encoding="utf-8")
    os.chmod(target, 0o644)
    return status


async def _run_daemon(
    socket_path: Path,
    runtime_dir: Path,
    log_dir: Path,
    capture_dir: Path,
    lab_cidr: str,
) -> int:
    await asyncio.to_thread(runtime_dir.mkdir, parents=True, exist_ok=True)
    await asyncio.to_thread(capture_dir.mkdir, parents=True, exist_ok=True)
    journal_path = runtime_dir / "labd-journal.jsonl"
    lab_uid = int(os.environ.get("ONYX_LAB_UID", str(os.getuid())))
    lab_gid = int(os.environ.get("ONYX_LAB_GID", str(os.getgid())))

    state = LabRuntimeState(
        runtime_dir=runtime_dir,
        log_dir=log_dir,
        capture_dir=capture_dir,
        lab_cidr=lab_cidr,
        lab_uid=lab_uid,
        lab_gid=lab_gid,
        journal=ResourceJournal(journal_path),
    )

    reconciled = reconcile_startup_journal(state)
    server = LabdServer(state=state, socket_path=socket_path)
    await server.start()

    status_file = sentinel_path()
    status = _write_status(status_file, socket_path)
    print(
        json.dumps(
            {
                "timestamp": datetime.now(UTC).isoformat(),
                "logger": "onyx.labd",
                "event": "labd_started",
                "version": __version__,
                "protocol": LABD_PROTOCOL_VERSION,
                "socket": str(socket_path),
                "runtime_dir": str(runtime_dir),
                "reconciled": reconciled,
                "required_caps_present": status["capabilities"]["required_present"],
                "privileged_detected": status["capabilities"]["privileged_detected"],
            },
            sort_keys=True,
        ),
        flush=True,
    )

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            pass

    try:
        await stop_event.wait()
    finally:
        await server.stop()
        op_lab_panic(state, LabPanicParams(reason="labd daemon shutdown"))
        status_file.unlink(missing_ok=True)
        print(
            json.dumps(
                {
                    "timestamp": datetime.now(UTC).isoformat(),
                    "logger": "onyx.labd",
                    "event": "labd_stopped",
                },
                sort_keys=True,
            ),
            flush=True,
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m labd", description="ONYX privileged lab daemon")
    parser.add_argument("--socket", default=None, help="Unix domain socket path")
    parser.add_argument("--runtime-dir", default=None, help="Shared POSIX lab runtime directory")
    parser.add_argument("--log-dir", default=None, help="Log directory")
    parser.add_argument("--capture-dir", default=None, help="Shared packet capture directory")
    parser.add_argument("--lab-cidr", default=os.environ.get("ONYX_LAB_CIDR", DEFAULT_LAB_CIDR))
    args = parser.parse_args(argv)

    rt_dir = Path(args.runtime_dir).expanduser() if args.runtime_dir else default_runtime_dir()
    sock_path = Path(args.socket).expanduser() if args.socket else default_socket_path(rt_dir)
    log_dir = Path(args.log_dir or os.environ.get("ONYX_LOG_DIR", "/tmp")).expanduser()  # noqa: S108
    cap_dir = Path(args.capture_dir or os.environ.get("ONYX_CAPTURE_DIR", "/captures")).expanduser()

    return asyncio.run(_run_daemon(sock_path, rt_dir, log_dir, cap_dir, str(args.lab_cidr)))


if __name__ == "__main__":
    sys.exit(main())
