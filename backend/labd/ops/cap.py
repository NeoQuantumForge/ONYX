"""Least-privilege packet capture operations inside target namespaces (`cap.*`)."""

from __future__ import annotations

import hashlib
import os
import signal
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from labd.ops.common import (
    LabOpError,
    LabRuntimeState,
    ManagedCapture,
    make_child_preexec,
    run_cmd,
)
from labd.ops.link import op_link_stats
from labd.schemas import (
    CapStartParams,
    CapStatusParams,
    CapStopParams,
    CapValidateFilterParams,
    LinkStatsParams,
)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _chmod_if_owned(path: Path, mode: int) -> None:
    try:
        if path.stat().st_uid == os.getuid():
            os.chmod(path, mode)
    except OSError:
        pass


def _read_stderr_tail(path: Path | None) -> str:
    if path is None or not path.is_file():
        return ""
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()[-500:]
    except OSError:
        return ""


def _scan_capture_files(
    state: LabRuntimeState,
    cap: ManagedCapture,
    *,
    compute_hashes: bool = False,
) -> list[dict[str, Any]]:
    root = state.capture_dir.expanduser().resolve()
    if not cap.capture_dir.exists():
        return []
    candidates = [
        p
        for p in cap.capture_dir.iterdir()
        if p.is_file() and (".pcap" in p.name or p.suffix in (".pcapng", ".pcap"))
    ]
    candidates.sort(key=lambda p: (p.stat().st_mtime_ns, p.name))

    segments: list[dict[str, Any]] = []
    for path in candidates:
        _chmod_if_owned(path, 0o640)
        try:
            st = path.stat()
            rel = str(path.resolve().relative_to(root))
        except (OSError, ValueError):
            continue
        item: dict[str, Any] = {
            "path": str(path.resolve()),
            "rel_path": rel,
            "filename": path.name,
            "size_bytes": int(st.st_size),
            "mtime_ns": int(st.st_mtime_ns),
        }
        if compute_hashes:
            item["sha256"] = _sha256_file(path)
        segments.append(item)
    return segments


def op_cap_validate_filter(state: LabRuntimeState, params: CapValidateFilterParams) -> dict[str, Any]:
    """Validate BPF syntax using unprivileged `tcpdump -y EN10MB -d` (no interface open, no shell)."""
    bpf = params.bpf_filter.strip()
    if not bpf:
        return {"valid": True, "bpf_filter": "", "instructions": 0}

    tcpdump_bin = state.binary_path("tcpdump")
    preexec = make_child_preexec(
        drop_uid=state.lab_uid,
        drop_gid=state.lab_gid,
        can_setuid=state.can_setuid,
    )
    res = run_cmd(
        [tcpdump_bin, "-y", "EN10MB", "-d", bpf],
        timeout_s=5.0,
        check=False,
        preexec_fn=preexec,
    )
    if res.returncode != 0:
        err = (res.stderr or res.stdout).strip()[:300]
        raise LabOpError(
            "INVALID_BPF_FILTER",
            f"BPF filter compilation failed: {err or 'syntax error'}",
            {"bpf_filter": bpf, "stderr": err},
        )
    lines = [ln for ln in res.stdout.splitlines() if ln.strip()]
    return {
        "valid": True,
        "bpf_filter": bpf,
        "instructions": len(lines),
    }


def _select_capture_tool(state: LabRuntimeState, prefer: str) -> tuple[str, str, str]:
    """Choose `(tool_name, binary_path, file_format)` preferring `dumpcap` (PCAPNG)."""
    dumpcap_path = state.binaries.get("dumpcap", {}).get("path")
    tcpdump_path = state.binaries.get("tcpdump", {}).get("path")
    if prefer == "dumpcap":
        if not dumpcap_path:
            raise LabOpError("BINARY_NOT_FOUND", "Requested capture tool 'dumpcap' is not installed.")
        return "dumpcap", str(dumpcap_path), "pcapng"
    if prefer == "tcpdump":
        if not tcpdump_path:
            raise LabOpError("BINARY_NOT_FOUND", "Requested capture tool 'tcpdump' is not installed.")
        return "tcpdump", str(tcpdump_path), "pcap"
    if dumpcap_path:
        return "dumpcap", str(dumpcap_path), "pcapng"
    if tcpdump_path:
        return "tcpdump", str(tcpdump_path), "pcap"
    raise LabOpError(
        "BINARY_NOT_FOUND",
        "Neither 'dumpcap' nor 'tcpdump' is available inside onyx-labd.",
    )


def op_cap_start(state: LabRuntimeState, params: CapStartParams) -> dict[str, Any]:
    """Start a bounded packet capture inside `params.ns` on `params.iface` with CAP_NET_RAW only."""
    existing = state.captures.get(params.capture_id)
    if existing is not None and existing.popen.poll() is None:
        raise LabOpError("CAPTURE_EXISTS", f"Capture '{params.capture_id}' is already running.")

    if params.bpf_filter:
        op_cap_validate_filter(state, CapValidateFilterParams(bpf_filter=params.bpf_filter))

    # Confirm target namespace & interface exist before spawning
    initial_counters = op_link_stats(state, LinkStatsParams(ns=params.ns, iface=params.iface))

    tool_name, tool_bin, file_format = _select_capture_tool(state, params.prefer_tool)
    cap_dir = state.safe_resolve_under_capture(params.rel_dir)
    cap_dir.mkdir(parents=True, exist_ok=True)
    _chmod_if_owned(cap_dir, 0o770)

    ext = "pcapng" if file_format == "pcapng" else "pcap"
    output_base = cap_dir / f"{params.capture_id}.{ext}"

    tool_argv: list[str]
    if tool_name == "dumpcap":
        tool_argv = [
            tool_bin,
            "-i",
            params.iface,
            "-s",
            str(params.snaplen),
            "-n",
            "-g",
            "-q",
            "-a",
            f"duration:{params.max_seconds}",
        ]
        if params.rotate_bytes is not None and params.ring_files > 1:
            rotate_kib = max(1, params.rotate_bytes // 1024)
            tool_argv.extend(["-b", f"filesize:{rotate_kib}", "-b", f"files:{params.ring_files}"])
        else:
            max_kib = max(64, params.max_bytes // 1024)
            tool_argv.extend(["-a", f"filesize:{max_kib}"])
        if params.bpf_filter:
            tool_argv.extend(["-f", params.bpf_filter])
        if params.capture_comment:
            tool_argv.extend(["--capture-comment", params.capture_comment])
        tool_argv.extend(["-w", str(output_base)])
    else:
        tool_argv = [
            tool_bin,
            "-i",
            params.iface,
            "-s",
            str(params.snaplen),
            "-U",
            "-n",
            "-Z",
            "root",
        ]
        if params.rotate_bytes is not None and params.ring_files > 1:
            rotate_mb = max(1, params.rotate_bytes // (1024 * 1024))
            tool_argv.extend(["-C", str(rotate_mb), "-W", str(params.ring_files)])
        tool_argv.extend(["-w", str(output_base)])
        if params.bpf_filter:
            tool_argv.append(params.bpf_filter)

    ns_prefix = state.nsenter_prefix(params.ns)
    python_bin = state.python_executable()
    wrapped_argv = [
        *ns_prefix,
        python_bin,
        "-m",
        "labd.tools.capdrop_exec",
        "--keep-net-raw",
        *tool_argv,
    ]

    env = dict(os.environ)
    env["PYTHONUNBUFFERED"] = "1"
    labd_parent = str(Path(__file__).resolve().parents[2])
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{labd_parent}:{existing_pp}" if existing_pp else labd_parent

    cap_log_dir = state.runtime_dir / "cap_logs"
    cap_log_dir.mkdir(parents=True, exist_ok=True, mode=0o770)
    _chmod_if_owned(cap_log_dir, 0o770)
    stderr_path = cap_log_dir / f"{params.capture_id}.stderr.log"

    old_umask = os.umask(0o027)
    stderr_handle = stderr_path.open("wb")
    try:
        popen = subprocess.Popen(
            wrapped_argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=stderr_handle,
            env=env,
            start_new_session=True,
        )
    finally:
        stderr_handle.close()
        os.umask(old_umask)

    # Wait until the capture tool creates its header file (confirming AF_PACKET socket is listening)
    deadline = time.monotonic() + 2.0
    ready = False
    while time.monotonic() < deadline:
        rc = popen.poll()
        if rc is not None:
            err_tail = _read_stderr_tail(stderr_path)
            raise LabOpError(
                "CAPTURE_START_FAILED",
                f"{tool_name} exited immediately (rc={rc}): {err_tail or 'no stderr'}",
                {"returncode": rc, "stderr": err_tail, "tool": tool_name},
            )
        if any(
            p.is_file() and p.stat().st_size > 0
            for p in cap_dir.iterdir()
            if ".pcap" in p.name or p.suffix in (".pcapng", ".pcap")
        ):
            ready = True
            break
        time.sleep(0.05)

    # Record synchronized (wall, mono) and start interface counters once capture socket is open
    try:
        counters_start = op_link_stats(state, LinkStatsParams(ns=params.ns, iface=params.iface))
    except LabOpError:
        counters_start = initial_counters
    wall_start = datetime.now(UTC).isoformat()
    mono_start = time.monotonic_ns()

    cap = ManagedCapture(
        capture_id=params.capture_id,
        deployment_id=params.deployment_id,
        ns=params.ns,
        iface=params.iface,
        tool=tool_name,
        file_format=file_format,
        capture_dir=cap_dir,
        output_base=output_base,
        bpf_filter=params.bpf_filter,
        snaplen=params.snaplen,
        max_bytes=params.max_bytes,
        max_seconds=params.max_seconds,
        rotate_bytes=params.rotate_bytes,
        ring_files=params.ring_files,
        popen=popen,
        wall_start=wall_start,
        mono_start=mono_start,
        iface_counters_start=counters_start,
        stderr_path=stderr_path,
    )
    state.captures[params.capture_id] = cap
    state.journal.record(
        kind="cap",
        resource_id=params.capture_id,
        deployment_id=params.deployment_id,
        action="create",
        metadata={
            "pid": popen.pid,
            "ns": params.ns,
            "iface": params.iface,
            "tool": tool_name,
            "capture_dir": str(cap_dir),
        },
    )

    segments = _scan_capture_files(state, cap, compute_hashes=False)
    return {
        "capture_id": params.capture_id,
        "pid": popen.pid,
        "tool": tool_name,
        "format": file_format,
        "ns": params.ns,
        "iface": params.iface,
        "capture_dir": str(cap_dir),
        "ready": ready,
        "wall_start": wall_start,
        "mono_start": mono_start,
        "iface_counters_start": counters_start,
        "files": segments,
    }


def stop_capture_internal(
    state: LabRuntimeState,
    capture_id: str,
    *,
    timeout_s: float = 5.0,
) -> dict[str, Any] | None:
    """Gracefully flush and stop a running capture process, returning final file metadata and hashes."""
    cap = state.captures.pop(capture_id, None)
    if cap is None:
        return None

    was_already_stopped = cap.popen.poll() is not None
    limit_reached = bool(was_already_stopped and cap.popen.returncode == 0 and not cap.stopped_manually)

    if not was_already_stopped:
        cap.stopped_manually = True
        try:
            os.killpg(os.getpgid(cap.popen.pid), signal.SIGINT)
        except OSError:
            cap.popen.send_signal(signal.SIGINT)
        try:
            cap.popen.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(os.getpgid(cap.popen.pid), signal.SIGTERM)
            except OSError:
                cap.popen.terminate()
            try:
                cap.popen.wait(timeout=2.0)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(os.getpgid(cap.popen.pid), signal.SIGKILL)
                except OSError:
                    cap.popen.kill()
                cap.popen.wait(timeout=2.0)

    wall_end = datetime.now(UTC).isoformat()
    mono_end = time.monotonic_ns()
    try:
        counters_end = op_link_stats(state, LinkStatsParams(ns=cap.ns, iface=cap.iface))
    except LabOpError:
        counters_end = None

    segments = _scan_capture_files(state, cap, compute_hashes=True)
    total_bytes = sum(int(seg["size_bytes"]) for seg in segments)
    stderr_tail = _read_stderr_tail(cap.stderr_path)

    state.journal.record(
        kind="cap",
        resource_id=capture_id,
        deployment_id=cap.deployment_id,
        action="delete",
        metadata={
            "pid": cap.popen.pid,
            "returncode": cap.popen.returncode,
            "file_count": len(segments),
            "total_bytes": total_bytes,
        },
    )

    return {
        "capture_id": capture_id,
        "stopped": True,
        "tool": cap.tool,
        "format": cap.file_format,
        "returncode": cap.popen.returncode,
        "limit_reached": limit_reached,
        "wall_start": cap.wall_start,
        "wall_end": wall_end,
        "mono_start": cap.mono_start,
        "mono_end": mono_end,
        "iface_counters_start": cap.iface_counters_start,
        "iface_counters_end": counters_end,
        "files": segments,
        "total_bytes": total_bytes,
        "stderr_tail": stderr_tail,
    }


def op_cap_stop(state: LabRuntimeState, params: CapStopParams) -> dict[str, Any]:
    result = stop_capture_internal(state, params.capture_id, timeout_s=params.timeout_s)
    if result is None:
        return {"capture_id": params.capture_id, "stopped": False, "files": [], "total_bytes": 0}
    return result


def op_cap_status(state: LabRuntimeState, params: CapStatusParams) -> dict[str, Any]:
    cap = state.captures.get(params.capture_id)
    if cap is None:
        return {
            "capture_id": params.capture_id,
            "exists": False,
            "running": False,
            "files": [],
            "total_bytes": 0,
        }

    rc = cap.popen.poll()
    running = rc is None
    segments = _scan_capture_files(state, cap, compute_hashes=False)
    total_bytes = sum(int(seg["size_bytes"]) for seg in segments)
    elapsed_s = max(0.0, (time.monotonic_ns() - cap.mono_start) / 1e9)

    # Enforce hard byte/duration ceiling for fallback tools (e.g. tcpdump without -a duration)
    limit_reached = bool((not running) and rc == 0 and not cap.stopped_manually)
    if running and (total_bytes >= cap.max_bytes or elapsed_s >= cap.max_seconds):
        stopped = stop_capture_internal(state, params.capture_id, timeout_s=3.0)
        if stopped is not None:
            stopped["exists"] = True
            stopped["running"] = False
            stopped["limit_reached"] = True
            return stopped

    try:
        counters_now = op_link_stats(state, LinkStatsParams(ns=cap.ns, iface=cap.iface))
    except LabOpError:
        counters_now = None

    return {
        "capture_id": params.capture_id,
        "exists": True,
        "running": running,
        "pid": cap.popen.pid,
        "returncode": rc,
        "tool": cap.tool,
        "format": cap.file_format,
        "ns": cap.ns,
        "iface": cap.iface,
        "elapsed_s": round(elapsed_s, 3),
        "limit_reached": limit_reached,
        "wall_start": cap.wall_start,
        "mono_start": cap.mono_start,
        "iface_counters_start": cap.iface_counters_start,
        "iface_counters_now": counters_now,
        "files": segments,
        "segment_count": len(segments),
        "total_bytes": total_bytes,
    }
