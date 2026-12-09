"""PID-anchored Linux network namespace lifecycle operations (`ns.*`)."""

from __future__ import annotations

import os
import signal
import subprocess
import time
from typing import Any

from labd.ops.common import LabOpError, LabRuntimeState, run_cmd
from labd.schemas import NsCreateParams, NsDeleteParams


def _spawn_ns_holder(state: LabRuntimeState) -> subprocess.Popen[bytes]:
    """Spawn a minimal PID-anchored network namespace holder (`unshare --net`).

    Works inside unprivileged-AppArmor Docker containers without bind-mounting `/run/netns`.
    """
    unshare_bin = state.binary_path("unshare")
    python_bin = state.python_executable()
    # Lightweight pause loop that exits immediately on SIGTERM
    holder_script = (
        "import signal, sys; "
        "signal.signal(signal.SIGTERM, lambda *_: sys.exit(0)); "
        "signal.signal(signal.SIGINT, lambda *_: sys.exit(0)); "
        "[signal.pause() for _ in iter(int, 1)]"
    )
    proc = subprocess.Popen(
        [unshare_bin, "--net", python_bin, "-c", holder_script],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    # Wait briefly for unshare(CLONE_NEWNET) to complete (different netns inode than labd)
    self_ns = os.readlink("/proc/self/ns/net")
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            err = proc.stderr.read().decode("utf-8", errors="replace").strip() if proc.stderr else ""
            raise LabOpError("NS_CREATE_FAILED", f"unshare --net exited early: {err}")
        try:
            child_ns = os.readlink(f"/proc/{proc.pid}/ns/net")
            if child_ns != self_ns:
                break
        except OSError:
            pass
        time.sleep(0.02)
    else:
        proc.terminate()
        raise LabOpError("NS_CREATE_FAILED", "Timed out waiting for new network namespace inode.")

    # Bring loopback interface UP inside the new namespace
    run_cmd(
        [
            state.binary_path("nsenter"),
            f"--net=/proc/{proc.pid}/ns/net",
            state.binary_path("ip"),
            "link",
            "set",
            "lo",
            "up",
        ]
    )
    return proc


def op_ns_create(state: LabRuntimeState, params: NsCreateParams) -> dict[str, Any]:
    if params.name in state.ns_holders and state.ns_holders[params.name].poll() is None:
        raise LabOpError("NAMESPACE_EXISTS", f"Namespace '{params.name}' already exists.")

    proc = _spawn_ns_holder(state)
    state.ns_holders[params.name] = proc
    state.ns_deployments[params.name] = params.deployment_id
    ns_inode = os.readlink(f"/proc/{proc.pid}/ns/net")
    state.journal.record(
        kind="ns",
        resource_id=params.name,
        deployment_id=params.deployment_id,
        action="create",
        metadata={"holder_pid": proc.pid, "ns_inode": ns_inode},
    )
    return {
        "name": params.name,
        "deployment_id": params.deployment_id,
        "holder_pid": proc.pid,
        "ns_inode": ns_inode,
    }


def delete_namespace_internal(state: LabRuntimeState, name: str, *, deployment_id: str | None = None) -> bool:
    proc = state.ns_holders.pop(name, None)
    dep = deployment_id or state.ns_deployments.pop(name, "unknown")
    if proc is None:
        return False
    if proc.poll() is None:
        try:
            proc.send_signal(signal.SIGTERM)
            proc.wait(timeout=2.0)
        except Exception:
            proc.kill()
            proc.wait(timeout=2.0)
    state.journal.record(
        kind="ns",
        resource_id=name,
        deployment_id=dep,
        action="delete",
        metadata={"holder_pid": proc.pid},
    )
    return True


def op_ns_delete(state: LabRuntimeState, params: NsDeleteParams) -> dict[str, Any]:
    if params.name not in state.ns_holders and not state.journal.owns("ns", params.name):
        raise LabOpError("NAMESPACE_NOT_FOUND", f"Namespace '{params.name}' is not owned by onyx-labd.")
    deleted = delete_namespace_internal(state, params.name)
    return {"name": params.name, "deleted": deleted}
