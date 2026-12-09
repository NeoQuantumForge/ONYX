"""Bridge, veth, link state, offload control, and interface counter operations (`link.*`)."""

from __future__ import annotations

import json
import uuid
from typing import Any

from labd.ops.common import LabOpError, LabRuntimeState, run_cmd
from labd.schemas import (
    BridgeCreateParams,
    LinkSetStateParams,
    LinkStatsParams,
    VethCreateParams,
    validate_lab_interface_cidr,
)


def _disable_offloads(state: LabRuntimeState, ns: str, iface: str) -> dict[str, Any]:
    """Best-effort disable GSO/TSO/GRO on lab veth interfaces (mitigates R8 offload artefacts)."""
    ethtool = state.binaries.get("ethtool", {}).get("path")
    if not ethtool:
        return {"attempted": False, "disabled": False, "detail": "ethtool unavailable"}
    prefix = state.nsenter_prefix(ns)
    res = run_cmd(
        [*prefix, ethtool, "-K", iface, "gso", "off", "tso", "off", "gro", "off"],
        check=False,
    )
    return {
        "attempted": True,
        "disabled": res.returncode == 0,
        "detail": (res.stderr or res.stdout).strip()[:160],
    }


def op_link_create_bridge(state: LabRuntimeState, params: BridgeCreateParams) -> dict[str, Any]:
    prefix = state.nsenter_prefix(params.ns)
    ip_bin = state.binary_path("ip")

    if params.addr is not None:
        validate_lab_interface_cidr(params.addr, state.lab_cidr)

    run_cmd([*prefix, ip_bin, "link", "add", params.name, "type", "bridge"])
    if params.addr is not None:
        run_cmd([*prefix, ip_bin, "addr", "add", params.addr, "dev", params.name])
    run_cmd([*prefix, ip_bin, "link", "set", params.name, "up"])

    state.journal.record(
        kind="bridge",
        resource_id=f"{params.ns}:{params.name}",
        deployment_id=params.deployment_id,
        action="create",
        metadata={"ns": params.ns, "name": params.name, "addr": params.addr},
    )
    return {
        "ns": params.ns,
        "name": params.name,
        "addr": params.addr,
        "state": "up",
    }


def op_link_create_veth(state: LabRuntimeState, params: VethCreateParams) -> dict[str, Any]:
    if params.addr_a is not None:
        validate_lab_interface_cidr(params.addr_a, state.lab_cidr)
    if params.addr_b is not None:
        validate_lab_interface_cidr(params.addr_b, state.lab_cidr)

    pid_a = state.holder_pid(params.ns_a)
    pid_b = state.holder_pid(params.ns_b)
    ip_bin = state.binary_path("ip")

    # Temporary unique interface names in root labd ns so concurrent creation never collides
    tag = uuid.uuid4().hex[:6]
    tmp_a = f"oxta{tag}"
    tmp_b = f"oxtb{tag}"

    run_cmd([ip_bin, "link", "add", tmp_a, "type", "veth", "peer", "name", tmp_b])
    try:
        run_cmd([ip_bin, "link", "set", tmp_a, "netns", str(pid_a)])
        run_cmd([ip_bin, "link", "set", tmp_b, "netns", str(pid_b)])
    except LabOpError:
        run_cmd([ip_bin, "link", "del", tmp_a], check=False)
        raise

    prefix_a = state.nsenter_prefix(params.ns_a)
    prefix_b = state.nsenter_prefix(params.ns_b)

    run_cmd([*prefix_a, ip_bin, "link", "set", tmp_a, "name", params.if_a])
    run_cmd([*prefix_b, ip_bin, "link", "set", tmp_b, "name", params.if_b])

    if params.bridge_a is not None:
        run_cmd([*prefix_a, ip_bin, "link", "set", params.if_a, "master", params.bridge_a])
    if params.addr_a is not None:
        run_cmd([*prefix_a, ip_bin, "addr", "add", params.addr_a, "dev", params.if_a])
    if params.addr_b is not None:
        run_cmd([*prefix_b, ip_bin, "addr", "add", params.addr_b, "dev", params.if_b])

    run_cmd([*prefix_a, ip_bin, "link", "set", params.if_a, "up"])
    run_cmd([*prefix_b, ip_bin, "link", "set", params.if_b, "up"])

    offloads_a = _disable_offloads(state, params.ns_a, params.if_a) if params.disable_offloads else {}
    offloads_b = _disable_offloads(state, params.ns_b, params.if_b) if params.disable_offloads else {}

    res_id = f"{params.ns_a}:{params.if_a}<->{params.ns_b}:{params.if_b}"
    state.journal.record(
        kind="veth",
        resource_id=res_id,
        deployment_id=params.deployment_id,
        action="create",
        metadata={
            "ns_a": params.ns_a,
            "if_a": params.if_a,
            "ns_b": params.ns_b,
            "if_b": params.if_b,
            "addr_a": params.addr_a,
            "addr_b": params.addr_b,
            "bridge_a": params.bridge_a,
        },
    )
    return {
        "resource_id": res_id,
        "ns_a": params.ns_a,
        "if_a": params.if_a,
        "ns_b": params.ns_b,
        "if_b": params.if_b,
        "addr_a": params.addr_a,
        "addr_b": params.addr_b,
        "bridge_a": params.bridge_a,
        "offloads": {"a": offloads_a, "b": offloads_b},
    }


def op_link_set_state(state: LabRuntimeState, params: LinkSetStateParams) -> dict[str, Any]:
    prefix = state.nsenter_prefix(params.ns)
    ip_bin = state.binary_path("ip")
    run_cmd([*prefix, ip_bin, "link", "set", params.iface, params.state])
    return {"ns": params.ns, "iface": params.iface, "state": params.state}


def op_link_stats(state: LabRuntimeState, params: LinkStatsParams) -> dict[str, Any]:
    prefix = state.nsenter_prefix(params.ns)
    ip_bin = state.binary_path("ip")
    res = run_cmd([*prefix, ip_bin, "-j", "-s", "link", "show", "dev", params.iface])
    try:
        items = json.loads(res.stdout)
    except json.JSONDecodeError as exc:
        raise LabOpError("LINK_STATS_PARSE_ERROR", f"Invalid JSON from ip link stats: {exc}") from exc
    if not items:
        raise LabOpError("INTERFACE_NOT_FOUND", f"Interface '{params.iface}' not found in '{params.ns}'.")
    item = items[0]
    stats64 = item.get("stats64") or item.get("stats") or {}
    rx = stats64.get("rx") or {}
    tx = stats64.get("tx") or {}
    return {
        "ns": params.ns,
        "iface": params.iface,
        "operstate": str(item.get("operstate", "UNKNOWN")),
        "rx_bytes": int(rx.get("bytes", 0)),
        "rx_packets": int(rx.get("packets", 0)),
        "rx_errors": int(rx.get("errors", 0)),
        "rx_dropped": int(rx.get("dropped", 0)),
        "tx_bytes": int(tx.get("bytes", 0)),
        "tx_packets": int(tx.get("packets", 0)),
        "tx_errors": int(tx.get("errors", 0)),
        "tx_dropped": int(tx.get("dropped", 0)),
    }
