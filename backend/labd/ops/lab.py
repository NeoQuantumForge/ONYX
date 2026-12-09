"""Lab-level control, self-test, containment verification, inventory, cleanup, and panic (`lab.*`)."""

from __future__ import annotations

import os
import signal
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from labd import LABD_PROTOCOL_VERSION, LABD_RPC_IMPLEMENTED, __version__
from labd.capabilities import inspect_lab_capabilities, inspect_network_isolation
from labd.ops.cap import stop_capture_internal
from labd.ops.common import LabRuntimeState, run_cmd
from labd.ops.fw import op_fw_egress_lockdown
from labd.ops.link import op_link_create_bridge, op_link_create_veth
from labd.ops.ns import delete_namespace_internal, op_ns_create
from labd.ops.proc import op_proc_run_probe, stop_child_internal
from labd.ops.tc import op_tc_apply, op_tc_clear
from labd.schemas import (
    BridgeCreateParams,
    FwLockdownParams,
    LabCleanupParams,
    LabPanicParams,
    LabVerifyIsolationParams,
    NetemSpec,
    NsCreateParams,
    ProcRunProbeParams,
    TcApplyParams,
    TcClearParams,
    VethCreateParams,
)


def _list_ox_interfaces(sys_net_dir: Path = Path("/sys/class/net")) -> list[str]:
    if not sys_net_dir.exists():
        return []
    return sorted(entry.name for entry in sys_net_dir.iterdir() if entry.name.startswith("ox"))


def _kill_pid_best_effort(pid: int) -> bool:
    if pid <= 1 or pid == os.getpid():
        return False
    try:
        os.kill(pid, signal.SIGKILL)
        return True
    except OSError:
        return False


def reconcile_startup_journal(state: LabRuntimeState) -> dict[str, int]:
    """Replay journal on labd boot and clean up any stale processes/namespaces from crashed sessions."""
    active = state.journal.reconstruct_active()
    killed_procs = 0
    killed_ns = 0

    for entry in active.values():
        if entry.kind in ("proc", "cap"):
            pid = entry.metadata.get("pid")
            if isinstance(pid, int) and _kill_pid_best_effort(pid):
                killed_procs += 1
            state.journal.record(
                kind=entry.kind,
                resource_id=entry.resource_id,
                deployment_id=entry.deployment_id,
                action="delete",
                metadata={"reason": "startup_reconcile"},
            )
    for entry in active.values():
        if entry.kind == "ns":
            holder_pid = entry.metadata.get("holder_pid")
            if isinstance(holder_pid, int) and _kill_pid_best_effort(holder_pid):
                killed_ns += 1
            state.journal.record(
                kind="ns",
                resource_id=entry.resource_id,
                deployment_id=entry.deployment_id,
                action="delete",
                metadata={"reason": "startup_reconcile"},
            )
    return {"killed_procs": killed_procs, "killed_ns": killed_ns}


def op_lab_ping(state: LabRuntimeState) -> dict[str, Any]:
    caps = inspect_lab_capabilities()
    emulation_tools_ok = all(
        bool(state.binaries.get(b, {}).get("path")) for b in ("ip", "tc", "nft", "unshare", "nsenter")
    )
    capture_tools_ok = bool(
        state.binaries.get("dumpcap", {}).get("path") or state.binaries.get("tcpdump", {}).get("path")
    )
    return {
        "pong": True,
        "version": __version__,
        "protocol": LABD_PROTOCOL_VERSION,
        "rpc_implemented": LABD_RPC_IMPLEMENTED,
        "pid": os.getpid(),
        "uid": os.getuid(),
        "gid": os.getgid(),
        "capabilities": caps,
        "emulation_tools_present": emulation_tools_ok,
        "capture_tools_present": capture_tools_ok,
        "journal_writable": state.journal.is_writable(),
        "timestamp": datetime.now(UTC).isoformat(),
    }


def op_lab_info(state: LabRuntimeState) -> dict[str, Any]:
    return {
        "version": __version__,
        "protocol": LABD_PROTOCOL_VERSION,
        "rpc_implemented": LABD_RPC_IMPLEMENTED,
        "pid": os.getpid(),
        "uid": os.getuid(),
        "gid": os.getgid(),
        "lab_uid": state.lab_uid,
        "lab_gid": state.lab_gid,
        "lab_cidr": state.lab_cidr,
        "runtime_dir": str(state.runtime_dir),
        "capture_dir": str(state.capture_dir),
        "journal_path": str(state.journal.path),
        "journal_writable": state.journal.is_writable(),
        "capabilities": inspect_lab_capabilities(),
        "network": inspect_network_isolation(),
        "binaries": state.binaries,
        "active_namespaces": sorted(state.ns_holders.keys()),
        "active_processes": sorted(state.children.keys()),
        "active_captures": sorted(state.captures.keys()),
    }


def op_lab_inventory(state: LabRuntimeState) -> dict[str, Any]:
    active_ns = [name for name, p in state.ns_holders.items() if p.poll() is None]
    active_procs = [
        {"proc_id": pid_key, "pid": c.popen.pid, "kind": c.kind, "ns": c.ns}
        for pid_key, c in state.children.items()
        if c.popen.poll() is None
    ]
    active_caps = [
        {"capture_id": cid, "pid": c.popen.pid, "tool": c.tool, "ns": c.ns, "iface": c.iface}
        for cid, c in state.captures.items()
        if c.popen.poll() is None
    ]
    ox_ifaces = _list_ox_interfaces()
    active_journal = state.journal.reconstruct_active()
    return {
        "namespaces": sorted(active_ns),
        "processes": active_procs,
        "captures": active_caps,
        "root_ox_interfaces": ox_ifaces,
        "journal_active_count": len(active_journal),
        "clean": (
            len(active_ns) == 0
            and len(active_procs) == 0
            and len(active_caps) == 0
            and len(ox_ifaces) == 0
        ),
    }


def op_lab_self_test(state: LabRuntimeState) -> dict[str, Any]:
    """Execute Preflight Check #4: create/delete ephemeral ns, veth, netem, nftables lockdown."""
    tag = uuid.uuid4().hex[:6]
    dep_id = f"selftest-{tag}"
    ns_core = f"onyx-{tag}-core"
    ns_node = f"onyx-{tag}-n1"
    checks: list[dict[str, Any]] = []
    passed = True

    try:
        op_ns_create(state, NsCreateParams(deployment_id=dep_id, name=ns_core))
        op_ns_create(state, NsCreateParams(deployment_id=dep_id, name=ns_node))
        checks.append({"check": "namespace_create", "passed": True, "detail": f"{ns_core}, {ns_node}"})

        op_link_create_bridge(
            state, BridgeCreateParams(deployment_id=dep_id, ns=ns_core, name=f"oxbr{tag}")
        )
        op_link_create_veth(
            state,
            VethCreateParams(
                deployment_id=dep_id,
                ns_a=ns_core,
                ns_b=ns_node,
                if_a=f"ox{tag}1",
                if_b="eth0",
                addr_b="10.66.250.11/24",
                bridge_a=f"oxbr{tag}",
            ),
        )
        checks.append({"check": "bridge_and_veth", "passed": True, "detail": "veth + bridge attached"})

        tc_res = op_tc_apply(
            state,
            TcApplyParams(
                ns=ns_node,
                iface="eth0",
                spec=NetemSpec(delay_ms=50.0, loss_pct=1.0),
            ),
        )
        qdiscs = tc_res.get("qdiscs", [])
        netem_seen = any(q.get("kind") == "netem" for q in qdiscs)
        if not netem_seen:
            passed = False
        checks.append(
            {
                "check": "tc_netem_apply_readback",
                "passed": netem_seen,
                "detail": f"qdiscs={[q.get('kind') for q in qdiscs]}",
            }
        )
        op_tc_clear(state, TcClearParams(ns=ns_node, iface="eth0"))
        checks.append({"check": "tc_clear", "passed": True, "detail": "qdisc cleared"})

        op_fw_egress_lockdown(
            state, FwLockdownParams(deployment_id=dep_id, ns=ns_node, lab_cidr=state.lab_cidr)
        )
        checks.append({"check": "nftables_lockdown", "passed": True, "detail": "inet onyx active"})
    except Exception as exc:
        passed = False
        checks.append({"check": "self_test_exception", "passed": False, "detail": str(exc)})
    finally:
        op_lab_cleanup(state, LabCleanupParams(deployment_id=dep_id))

    inv_after = op_lab_inventory(state)
    cleanup_ok = ns_core not in inv_after["namespaces"] and ns_node not in inv_after["namespaces"]
    if not cleanup_ok:
        passed = False
    checks.append({"check": "cleanup", "passed": cleanup_ok, "detail": "ephemeral resources removed"})

    return {
        "passed": passed,
        "checks": checks,
        "capabilities": inspect_lab_capabilities(),
        "timestamp": datetime.now(UTC).isoformat(),
    }


def op_lab_verify_isolation(state: LabRuntimeState, params: LabVerifyIsolationParams) -> dict[str, Any]:
    """Run Preflight Check #7 containment probe from inside `params.ns` to non-lab addresses."""
    return op_proc_run_probe(
        state,
        ProcRunProbeParams(
            ns=params.ns,
            probe_kind="containment",
            targets=params.targets,
            timeout_s=params.timeout_s,
        ),
    )


def op_lab_cleanup(state: LabRuntimeState, params: LabCleanupParams) -> dict[str, Any]:
    """Cleanly tear down all captures, processes, and namespaces belonging to `deployment_id`."""
    stopped_caps = 0
    for cap_id, cap in list(state.captures.items()):
        if cap.deployment_id == params.deployment_id:
            if stop_capture_internal(state, cap_id, timeout_s=3.0) is not None:
                stopped_caps += 1

    stopped_procs = 0
    for proc_id, child in list(state.children.items()):
        if child.deployment_id == params.deployment_id:
            if stop_child_internal(state, proc_id):
                stopped_procs += 1

    deleted_ns = 0
    for ns_name, dep_id in list(state.ns_deployments.items()):
        if dep_id == params.deployment_id:
            if delete_namespace_internal(state, ns_name, deployment_id=params.deployment_id):
                deleted_ns += 1

    # Also clear remaining journal entries for this deployment (bridges, veths, fw tables)
    for entry in state.journal.active_for_deployment(params.deployment_id):
        state.journal.record(
            kind=entry.kind,
            resource_id=entry.resource_id,
            deployment_id=params.deployment_id,
            action="delete",
            metadata={"reason": "lab_cleanup"},
        )

    return {
        "deployment_id": params.deployment_id,
        "stopped_captures": stopped_caps,
        "stopped_processes": stopped_procs,
        "deleted_namespaces": deleted_ns,
        "inventory": op_lab_inventory(state),
    }


def op_lab_panic(state: LabRuntimeState, params: LabPanicParams) -> dict[str, Any]:
    """Emergency Stop: kill all managed captures & processes, destroy all onyx-* namespaces and ox* links."""
    stopped_caps = 0
    for cap_id in list(state.captures.keys()):
        if stop_capture_internal(state, cap_id, timeout_s=1.5) is not None:
            stopped_caps += 1

    killed_procs = 0
    for proc_id in list(state.children.keys()):
        child = state.children.get(proc_id)
        if child is not None and child.popen.poll() is None:
            try:
                os.killpg(os.getpgid(child.popen.pid), signal.SIGKILL)
            except OSError:
                child.popen.kill()
        if stop_child_internal(state, proc_id, timeout_s=1.0):
            killed_procs += 1

    deleted_ns = 0
    for ns_name in list(state.ns_holders.keys()):
        if delete_namespace_internal(state, ns_name):
            deleted_ns += 1

    # Clean up any stray ox* interfaces in labd's root network namespace
    ip_bin = state.binaries.get("ip", {}).get("path")
    deleted_ifaces = 0
    if ip_bin:
        for iface in _list_ox_interfaces():
            res = run_cmd([ip_bin, "link", "del", iface], check=False)
            if res.returncode == 0:
                deleted_ifaces += 1

    state.journal.compact_empty()
    inventory = op_lab_inventory(state)
    return {
        "status": "panicked",
        "reason": params.reason,
        "stopped_captures": stopped_caps,
        "killed_processes": killed_procs,
        "deleted_namespaces": deleted_ns,
        "deleted_interfaces": deleted_ifaces,
        "inventory": inventory,
    }
