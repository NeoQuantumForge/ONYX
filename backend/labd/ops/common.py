"""Shared allow-listed subprocess execution, child privilege drop, and state container for labd ops."""

from __future__ import annotations

import ctypes
import os
import resource
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from labd.capabilities import inspect_lab_capabilities, resolve_allowlisted_binaries
from labd.journal import ResourceJournal

PR_CAPBSET_DROP = 24
PR_SET_NO_NEW_PRIVS = 38
_LINUX_CAPABILITY_VERSION_3 = 0x20080522


class _CapHeader(ctypes.Structure):
    _fields_ = [("version", ctypes.c_uint32), ("pid", ctypes.c_int)]


class _CapData(ctypes.Structure):
    _fields_ = [
        ("effective", ctypes.c_uint32),
        ("permitted", ctypes.c_uint32),
        ("inheritable", ctypes.c_uint32),
    ]


class LabOpError(RuntimeError):
    """Structured error raised by labd operations and mapped to RpcError."""

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


@dataclass
class ManagedChild:
    proc_id: str
    deployment_id: str
    kind: str
    ns: str
    popen: subprocess.Popen[bytes]
    stats_file: Path | None = None


@dataclass
class ManagedCapture:
    capture_id: str
    deployment_id: str
    ns: str
    iface: str
    tool: str
    file_format: str
    capture_dir: Path
    output_base: Path
    bpf_filter: str
    snaplen: int
    max_bytes: int
    max_seconds: int
    rotate_bytes: int | None
    ring_files: int
    popen: subprocess.Popen[bytes]
    wall_start: str
    mono_start: int
    iface_counters_start: dict[str, Any]
    stderr_path: Path | None = None
    stopped_manually: bool = False


@dataclass
class LabRuntimeState:
    """In-memory handles synchronized with the append-only ResourceJournal."""

    runtime_dir: Path
    log_dir: Path
    lab_cidr: str
    lab_uid: int
    lab_gid: int
    journal: ResourceJournal
    capture_dir: Path = field(default_factory=lambda: Path(os.environ.get("ONYX_CAPTURE_DIR", "/captures")))
    binaries: dict[str, dict[str, str | None]] = field(default_factory=resolve_allowlisted_binaries)
    ns_holders: dict[str, subprocess.Popen[bytes]] = field(default_factory=dict)
    ns_deployments: dict[str, str] = field(default_factory=dict)
    children: dict[str, ManagedChild] = field(default_factory=dict)
    captures: dict[str, ManagedCapture] = field(default_factory=dict)
    can_setuid: bool = field(default_factory=lambda: bool(inspect_lab_capabilities().get("can_setuid")))

    def binary_path(self, name: str) -> str:
        entry = self.binaries.get(name)
        if not entry or not entry.get("path"):
            raise LabOpError("BINARY_NOT_FOUND", f"Required allow-listed binary '{name}' not found.")
        return str(entry["path"])

    def python_executable(self) -> str:
        return sys.executable

    def holder_pid(self, ns_name: str) -> int:
        proc = self.ns_holders.get(ns_name)
        if proc is None or proc.poll() is not None:
            raise LabOpError(
                "NAMESPACE_NOT_FOUND",
                f"Namespace '{ns_name}' is not active or not owned by onyx-labd.",
            )
        return proc.pid

    def nsenter_prefix(self, ns_name: str) -> list[str]:
        pid = self.holder_pid(ns_name)
        return [self.binary_path("nsenter"), f"--net=/proc/{pid}/ns/net"]

    def safe_resolve_under_runtime(self, rel_path: str) -> Path:
        root = self.runtime_dir.resolve()
        candidate = (root / rel_path).resolve()
        try:
            candidate.relative_to(root)
        except ValueError as exc:
            raise LabOpError(
                "PATH_TRAVERSAL_FORBIDDEN",
                f"Path '{rel_path}' escapes lab runtime directory.",
            ) from exc
        return candidate

    def safe_resolve_under_capture(self, rel_path: str) -> Path:
        root = self.capture_dir.expanduser().resolve()
        root.mkdir(parents=True, exist_ok=True)
        candidate = (root / rel_path).resolve()
        try:
            candidate.relative_to(root)
        except ValueError as exc:
            raise LabOpError(
                "PATH_TRAVERSAL_FORBIDDEN",
                f"Path '{rel_path}' escapes capture directory.",
            ) from exc
        return candidate


def make_child_preexec(
    *,
    drop_uid: int | None = None,
    drop_gid: int | None = None,
    can_setuid: bool = False,
    nofile_limit: int = 8192,
) -> Callable[[], None]:
    """Build a preexec_fn that drops all Linux capabilities, sets NO_NEW_PRIVS, and applies RLIMITs."""

    def _preexec() -> None:
        # Enforce file descriptor ceiling
        try:
            soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
            target = min(nofile_limit, hard) if hard != resource.RLIM_INFINITY else nofile_limit
            if soft > target or soft < target:
                resource.setrlimit(resource.RLIMIT_NOFILE, (target, hard))
        except (OSError, ValueError):
            pass

        # When running natively as root with CAP_SETUID/CAP_SETGID, drop to lab UID/GID
        if can_setuid and os.geteuid() == 0 and drop_uid is not None and drop_gid is not None:
            if drop_gid != 0:
                os.setgid(drop_gid)
            if drop_uid != 0:
                os.setuid(drop_uid)

        # Clear Linux capability bounding set and effective/permitted/inheritable masks
        try:
            libc = ctypes.CDLL("libc.so.6", use_errno=True)
            for cap in range(64):
                libc.prctl(PR_CAPBSET_DROP, cap, 0, 0, 0)
            hdr = _CapHeader(_LINUX_CAPABILITY_VERSION_3, 0)
            data = (_CapData * 2)()
            libc.capset(ctypes.byref(hdr), ctypes.byref(data))
            libc.prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0)
        except OSError:
            pass

    return _preexec


def run_cmd(
    argv: list[str],
    *,
    timeout_s: float = 15.0,
    check: bool = True,
    input_text: str | None = None,
    preexec_fn: Callable[[], None] | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Execute an allow-listed command vector safely (never shell=True)."""
    try:
        completed = subprocess.run(
            argv,
            input=input_text,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
            preexec_fn=preexec_fn,
            env=env,
        )
    except subprocess.TimeoutExpired as exc:
        raise LabOpError(
            "COMMAND_TIMEOUT",
            f"Command '{argv[0]}' timed out after {timeout_s}s.",
            {"cmd": argv[:4]},
        ) from exc
    except OSError as exc:
        raise LabOpError(
            "COMMAND_EXEC_FAILED",
            f"Failed to execute '{argv[0]}': {exc}",
            {"cmd": argv[:4]},
        ) from exc

    if check and completed.returncode != 0:
        err_msg = (completed.stderr or completed.stdout).strip()[:400]
        raise LabOpError(
            "COMMAND_FAILED",
            f"Command '{' '.join(argv[:5])}' failed (rc={completed.returncode}): {err_msg}",
            {"returncode": completed.returncode, "stderr": err_msg},
        )
    return completed
