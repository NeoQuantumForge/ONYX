"""Zero-capability lab process supervision, Tor keygen, and active probe execution (`proc.*`)."""

from __future__ import annotations

import json
import os
import re
import signal
import subprocess
from pathlib import Path
from typing import Any

from labd.ops.common import (
    LabOpError,
    LabRuntimeState,
    ManagedChild,
    make_child_preexec,
    run_cmd,
)
from labd.schemas import (
    ProcReadTorArtifactParams,
    ProcRunProbeParams,
    ProcSetAuthApprovedRoutersParams,
    ProcSignalParams,
    ProcSpawnParams,
    ProcStatusParams,
    ProcStopParams,
    ProcTorKeygenParams,
    validate_lab_ipv4,
)

_SIGNAL_MAP: dict[str, int] = {
    "SIGTERM": int(signal.SIGTERM),
    "SIGKILL": int(signal.SIGKILL),
    "SIGHUP": int(signal.SIGHUP),
    "SIGINT": int(signal.SIGINT),
}


def _chmod_if_owned(path: Path, mode: int) -> None:
    try:
        if path.stat().st_uid == os.getuid():
            os.chmod(path, mode)
    except OSError:
        pass


def _chmod_group_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True, mode=0o750)
    _chmod_if_owned(path, 0o750)


def op_proc_tor_keygen(state: LabRuntimeState, params: ProcTorKeygenParams) -> dict[str, Any]:
    """Generate Tor identity/authority keys inside `runtime_dir` with matching Tor child ownership."""
    node_dir = state.safe_resolve_under_runtime(params.node_rel_dir)
    node_dir.mkdir(parents=True, exist_ok=True, mode=0o770)
    _chmod_if_owned(node_dir, 0o770)

    data_dir = node_dir / "d"
    _chmod_group_dir(data_dir)

    hs_dir: Path | None = None
    if params.create_hs_dir:
        hs_dir = node_dir / "hs"
        _chmod_group_dir(hs_dir)

    preexec = make_child_preexec(
        drop_uid=state.lab_uid,
        drop_gid=state.lab_gid,
        can_setuid=state.can_setuid,
    )
    tor_bin = state.binary_path("tor")
    v3ident: str | None = None

    if params.is_authority:
        if not params.address or params.dir_port is None:
            raise LabOpError(
                "KEYGEN_INVALID_PARAMS",
                "Authority keygen requires both 'address' and 'dir_port'.",
            )
        validate_lab_ipv4(params.address, state.lab_cidr)
        gencert_bin = state.binary_path("tor-gencert")
        keys_dir = data_dir / "keys"
        _chmod_group_dir(keys_dir)
        id_key = keys_dir / "authority_identity_key"
        sign_key = keys_dir / "authority_signing_key"
        cert_file = keys_dir / "authority_certificate"

        run_cmd(
            [
                gencert_bin,
                "--create-identity-key",
                "-m",
                "12",
                "-a",
                f"{params.address}:{params.dir_port}",
                "-i",
                str(id_key),
                "-s",
                str(sign_key),
                "-c",
                str(cert_file),
                "--passphrase-fd",
                "0",
            ],
            input_text="onyx-lab-authority\n",
            timeout_s=20.0,
            preexec_fn=preexec,
        )
        for line in cert_file.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("fingerprint "):
                cand = line.split()[1].strip().upper()
                if re.fullmatch(r"[0-9A-F]{40}", cand):
                    v3ident = cand
                    break
        if not v3ident:
            raise LabOpError("TOR_GENCERT_FAILED", f"Failed to extract v3ident from '{cert_file}'.")

    # Generate RSA relay fingerprint
    run_cmd(
        [
            tor_bin,
            "--list-fingerprint",
            "--orport",
            "1",
            "--datadirectory",
            str(data_dir),
            "--DataDirectoryGroupReadable",
            "1",
            "--quiet",
        ],
        timeout_s=20.0,
        preexec_fn=preexec,
    )
    fp_file = data_dir / "fingerprint"
    if not fp_file.is_file():
        raise LabOpError("TOR_KEYGEN_FAILED", f"Tor did not create fingerprint file at '{fp_file}'.")
    parts = fp_file.read_text(encoding="utf-8").strip().split()
    fp = "".join(parts[1:]).upper() if len(parts) >= 2 else ""
    if not re.fullmatch(r"[0-9A-F]{40}", fp):
        raise LabOpError("TOR_KEYGEN_FAILED", f"Invalid Tor fingerprint '{fp}'.")

    _chmod_if_owned(data_dir, 0o750)
    if hs_dir is not None:
        _chmod_if_owned(hs_dir, 0o750)

    return {
        "fingerprint": fp,
        "v3ident": v3ident,
        "data_dir": str(data_dir),
        "hs_dir": str(hs_dir) if hs_dir is not None else None,
    }


def op_proc_spawn(state: LabRuntimeState, params: ProcSpawnParams) -> dict[str, Any]:
    existing = state.children.get(params.proc_id)
    if existing is not None and existing.popen.poll() is None:
        raise LabOpError("PROCESS_EXISTS", f"Process '{params.proc_id}' is already running.")

    ns_prefix = state.nsenter_prefix(params.ns)
    python_bin = state.python_executable()
    stats_file: Path | None = None
    env = dict(os.environ)
    env["PYTHONUNBUFFERED"] = "1"
    # Ensure `labd` package is importable for tools
    labd_parent = str(Path(__file__).resolve().parents[2])
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{labd_parent}:{existing_pp}" if existing_pp else labd_parent

    if params.kind == "tor":
        if not params.torrc_rel_path:
            raise LabOpError("MISSING_TORRC_PATH", "Spawning kind='tor' requires 'torrc_rel_path'.")
        torrc_path = state.safe_resolve_under_runtime(params.torrc_rel_path)
        if not torrc_path.is_file():
            raise LabOpError("TORRC_NOT_FOUND", f"Tor config not found: '{torrc_path}'.")
        # Ensure sibling d/ and optional hs/ directories exist with 0750 owned by labd's uid
        d_dir = torrc_path.parent / "d"
        if not d_dir.exists():
            _chmod_group_dir(d_dir)
        torrc_text = torrc_path.read_text(encoding="utf-8", errors="replace")
        if "HiddenServiceDir " in torrc_text:
            hs_dir = torrc_path.parent / "hs"
            if not hs_dir.exists():
                _chmod_group_dir(hs_dir)
        argv = [*ns_prefix, state.binary_path("tor"), "-f", str(torrc_path)]
    elif params.kind == "onyx-httpd":
        if not params.listen_host:
            raise LabOpError("MISSING_LISTEN_HOST", "Spawning kind='onyx-httpd' requires 'listen_host'.")
        validate_lab_ipv4(params.listen_host, state.lab_cidr)
        argv = [
            *ns_prefix,
            python_bin,
            "-m",
            "labd.tools.onyx_httpd",
            "--host",
            params.listen_host,
            "--http-port",
            str(params.http_port or 8080),
            "--tcp-echo-port",
            str(params.tcp_echo_port or 8081),
            "--udp-echo-port",
            str(params.udp_echo_port or 8082),
            "--name",
            params.proc_id,
        ]
    elif params.kind == "onyx-trafficgen":
        if not params.generator_config:
            raise LabOpError(
                "MISSING_GENERATOR_CONFIG",
                "Spawning kind='onyx-trafficgen' requires 'generator_config'.",
            )
        stats_dir = state.runtime_dir / "tgen"
        stats_dir.mkdir(parents=True, exist_ok=True, mode=0o770)
        _chmod_if_owned(stats_dir, 0o770)
        safe_name = re.sub(r"[^a-zA-Z0-9_.-]", "_", params.proc_id)
        stats_file = stats_dir / f"{safe_name}.jsonl"
        argv = [
            *ns_prefix,
            python_bin,
            "-m",
            "labd.tools.onyx_trafficgen",
            "--config-json",
            json.dumps(params.generator_config),
            "--stats-file",
            str(stats_file),
        ]
    elif params.kind == "onyx-loadgen":
        if not params.loadgen_config:
            raise LabOpError(
                "MISSING_LOADGEN_CONFIG",
                "Spawning kind='onyx-loadgen' requires 'loadgen_config'.",
            )
        target_host = str(params.loadgen_config.get("target_host") or "")
        validate_lab_ipv4(target_host, state.lab_cidr)
        target_port = int(params.loadgen_config.get("target_port") or 0)
        if target_port < 1 or target_port > 65535:
            raise LabOpError("INVALID_LOADGEN_PORT", "loadgen_config.target_port must be 1..65535.")
        max_conns = int(params.loadgen_config.get("max_connections", 100))
        rate_s = float(params.loadgen_config.get("rate_per_s", 20.0))
        dur_s = float(params.loadgen_config.get("duration_s", 30.0))
        if max_conns < 1 or max_conns > 10_000 or rate_s <= 0 or rate_s > 1_000 or dur_s <= 0 or dur_s > 600:
            raise LabOpError(
                "LOADGEN_BOUNDS_EXCEEDED",
                "loadgen_config exceeds hard laboratory safety limits "
                "(max_connections<=10000, rate_per_s<=1000, duration_s<=600).",
            )
        stats_dir = state.runtime_dir / "loadgen"
        stats_dir.mkdir(parents=True, exist_ok=True, mode=0o770)
        _chmod_if_owned(stats_dir, 0o770)
        safe_name = re.sub(r"[^a-zA-Z0-9_.-]", "_", params.proc_id)
        stats_file = stats_dir / f"{safe_name}.jsonl"
        argv = [
            *ns_prefix,
            python_bin,
            "-m",
            "labd.tools.onyx_loadgen",
            "--config-json",
            json.dumps(params.loadgen_config),
            "--stats-file",
            str(stats_file),
        ]
    else:
        raise LabOpError("UNSUPPORTED_PROC_KIND", f"Unsupported process kind '{params.kind}'.")

    # nsenter needs CAP_SYS_ADMIN for setns(), so capdrop_exec drops ALL caps immediately inside the netns.
    target_cmd = argv[len(ns_prefix) :]
    wrapped_argv = [*ns_prefix, python_bin, "-m", "labd.tools.capdrop_exec", *target_cmd]

    stdout_target: Any = subprocess.DEVNULL
    stderr_target: Any = subprocess.DEVNULL
    log_handle = None
    if params.log_rel_path:
        if params.log_rel_path.startswith("t/"):
            log_path = state.safe_resolve_under_runtime(params.log_rel_path)
        else:
            log_path = (state.log_dir / params.log_rel_path).resolve()
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_handle = log_path.open("ab")
        stdout_target = log_handle
        stderr_target = log_handle

    try:
        popen = subprocess.Popen(
            wrapped_argv,
            stdin=subprocess.DEVNULL,
            stdout=stdout_target,
            stderr=stderr_target,
            env=env,
            start_new_session=True,
        )
    finally:
        if log_handle is not None:
            log_handle.close()

    child = ManagedChild(
        proc_id=params.proc_id,
        deployment_id=params.deployment_id,
        kind=params.kind,
        ns=params.ns,
        popen=popen,
        stats_file=stats_file,
    )
    state.children[params.proc_id] = child
    state.journal.record(
        kind="proc",
        resource_id=params.proc_id,
        deployment_id=params.deployment_id,
        action="create",
        metadata={"pid": popen.pid, "kind": params.kind, "ns": params.ns},
    )
    return {
        "proc_id": params.proc_id,
        "pid": popen.pid,
        "kind": params.kind,
        "ns": params.ns,
        "stats_file": str(stats_file) if stats_file is not None else None,
    }


def op_proc_run_probe(state: LabRuntimeState, params: ProcRunProbeParams) -> dict[str, Any]:
    """Run a bounded active network probe inside `params.ns` with zero capabilities."""
    ns_prefix = state.nsenter_prefix(params.ns)
    python_bin = state.python_executable()
    env = dict(os.environ)
    labd_parent = str(Path(__file__).resolve().parents[2])
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{labd_parent}:{existing_pp}" if existing_pp else labd_parent

    probe_argv = [
        python_bin,
        "-m",
        "labd.tools.onyx_probe",
        "--kind",
        params.probe_kind,
        "--count",
        str(params.count),
        "--rate-pps",
        str(params.rate_pps),
        "--download-bytes",
        str(params.download_bytes),
        "--timeout-s",
        str(params.timeout_s),
        "--http-path",
        params.http_path,
    ]
    if params.target_host:
        probe_argv.extend(["--target-host", params.target_host])
    if params.target_port is not None:
        probe_argv.extend(["--target-port", str(params.target_port)])
    if params.socks_host:
        probe_argv.extend(["--socks-host", params.socks_host])
    if params.socks_port is not None:
        probe_argv.extend(["--socks-port", str(params.socks_port)])
    if params.targets:
        probe_argv.extend(["--targets", ",".join(params.targets)])

    res = run_cmd(
        [*ns_prefix, python_bin, "-m", "labd.tools.capdrop_exec", *probe_argv],
        timeout_s=params.timeout_s + 15.0,
        env=env,
    )
    raw = res.stdout.strip()
    if not raw:
        raise LabOpError("PROBE_EMPTY_OUTPUT", "onyx_probe returned empty output.")
    try:
        parsed = json.loads(raw.splitlines()[-1])
        if not isinstance(parsed, dict):
            raise ValueError("Probe output must be JSON object")
        return parsed
    except (json.JSONDecodeError, ValueError) as exc:
        raise LabOpError("PROBE_PARSE_ERROR", f"Invalid probe JSON output: {exc}") from exc


def op_proc_signal(state: LabRuntimeState, params: ProcSignalParams) -> dict[str, Any]:
    child = state.children.get(params.proc_id)
    if child is None:
        raise LabOpError("PROCESS_NOT_FOUND", f"Process '{params.proc_id}' is not managed by labd.")
    sig = _SIGNAL_MAP[params.signal_name]
    if child.popen.poll() is None:
        try:
            os.killpg(os.getpgid(child.popen.pid), sig)
        except OSError:
            child.popen.send_signal(sig)
    return {
        "proc_id": params.proc_id,
        "pid": child.popen.pid,
        "signal": params.signal_name,
        "running": child.popen.poll() is None,
    }


def stop_child_internal(state: LabRuntimeState, proc_id: str, *, timeout_s: float = 5.0) -> bool:
    child = state.children.pop(proc_id, None)
    if child is None:
        return False
    if child.popen.poll() is None:
        try:
            os.killpg(os.getpgid(child.popen.pid), signal.SIGTERM)
        except OSError:
            child.popen.terminate()
        try:
            child.popen.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(os.getpgid(child.popen.pid), signal.SIGKILL)
            except OSError:
                child.popen.kill()
            child.popen.wait(timeout=2.0)
    state.journal.record(
        kind="proc",
        resource_id=proc_id,
        deployment_id=child.deployment_id,
        action="delete",
        metadata={"pid": child.popen.pid, "returncode": child.popen.returncode},
    )
    return True


def op_proc_stop(state: LabRuntimeState, params: ProcStopParams) -> dict[str, Any]:
    stopped = stop_child_internal(state, params.proc_id, timeout_s=params.timeout_s)
    return {"proc_id": params.proc_id, "stopped": stopped}


def _read_proc_resources(pid: int) -> tuple[int | None, int | None]:
    """Read real RSS bytes and open FD count from /proc/<pid> (best-effort)."""
    rss_bytes: int | None = None
    open_fds: int | None = None
    try:
        status_path = Path(f"/proc/{pid}/status")
        if status_path.is_file():
            for line in status_path.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.startswith("VmRSS:"):
                    parts = line.split()
                    if len(parts) >= 2:
                        rss_bytes = int(parts[1]) * 1024
                    break
    except (OSError, ValueError):
        pass
    try:
        fd_dir = Path(f"/proc/{pid}/fd")
        if fd_dir.is_dir():
            open_fds = sum(1 for _ in fd_dir.iterdir())
    except OSError:
        pass
    return rss_bytes, open_fds


def op_proc_status(state: LabRuntimeState, params: ProcStatusParams) -> dict[str, Any]:
    child = state.children.get(params.proc_id)
    if child is None:
        return {"proc_id": params.proc_id, "exists": False, "running": False, "pid": None}
    rc = child.popen.poll()
    rss_bytes: int | None = None
    open_fds: int | None = None
    if rc is None:
        rss_bytes, open_fds = _read_proc_resources(child.popen.pid)
    return {
        "proc_id": params.proc_id,
        "exists": True,
        "running": rc is None,
        "pid": child.popen.pid,
        "returncode": rc,
        "kind": child.kind,
        "ns": child.ns,
        "rss_bytes": rss_bytes,
        "open_fds": open_fds,
        "stats_file": str(child.stats_file) if child.stats_file is not None else None,
    }


def op_proc_read_tor_artifact(
    state: LabRuntimeState,
    params: ProcReadTorArtifactParams,
) -> dict[str, Any]:
    """Read only the public obfs4 bridge line or v3 .onion hostname from labd-owned Tor dirs."""
    node_dir = state.safe_resolve_under_runtime(params.node_rel_dir)
    target = (
        node_dir / "d" / "pt_state" / "obfs4_bridgeline.txt"
        if params.artifact == "obfs4_bridgeline"
        else node_dir / "hs" / "hostname"
    )
    if not target.is_file():
        return {"found": False, "content": None}
    return {
        "found": True,
        "content": target.read_text(encoding="utf-8", errors="replace"),
    }


def op_proc_set_auth_approved_routers(
    state: LabRuntimeState,
    params: ProcSetAuthApprovedRoutersParams,
) -> dict[str, Any]:
    """Add or clear a `!reject` / `!badexit` RSA fingerprint in a lab authority's `approved-routers`."""
    node_dir = state.safe_resolve_under_runtime(params.node_rel_dir)
    data_dir = node_dir / "d"
    if not data_dir.is_dir():
        raise LabOpError("DATA_DIR_NOT_FOUND", f"Authority data dir '{data_dir}' does not exist.")

    ar_path = data_dir / "approved-routers"
    existing_lines: list[str] = []
    if ar_path.is_file():
        existing_lines = [
            line.strip()
            for line in ar_path.read_text(encoding="utf-8", errors="replace").splitlines()
            if line.strip()
        ]

    fp = params.fingerprint.upper()
    filtered = [line for line in existing_lines if fp not in line.upper()]
    if params.action == "reject":
        filtered.append(f"!reject {fp}")
    elif params.action == "badexit":
        filtered.append(f"!badexit {fp}")

    content = ("\n".join(filtered) + "\n") if filtered else ""
    ar_path.write_text(content, encoding="utf-8")
    _chmod_if_owned(ar_path, 0o640)
    return {
        "node_rel_dir": params.node_rel_dir,
        "action": params.action,
        "fingerprint": fp,
        "entry_count": len(filtered),
    }
