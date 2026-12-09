"""nftables egress lockdown and L2 bridge partition operations (`fw.*`).

Strictly scopes all firewall operations to tables `inet onyx` and `bridge onyx` inside ONYX-owned
namespaces; never touches host firewall tables.
"""

from __future__ import annotations

import re
from typing import Any

from labd.ops.common import LabRuntimeState, run_cmd
from labd.schemas import (
    FwHealPartitionParams,
    FwLockdownParams,
    FwPartitionParams,
    validate_lab_ipv4,
)


def op_fw_egress_lockdown(state: LabRuntimeState, params: FwLockdownParams) -> dict[str, Any]:
    """Install defence-in-depth nftables `inet onyx` egress lockdown inside a lab namespace."""
    prefix = state.nsenter_prefix(params.ns)
    nft = state.binary_path("nft")

    # Recreate table cleanly (idempotent)
    run_cmd([*prefix, nft, "delete", "table", "inet", "onyx"], check=False)
    run_cmd([*prefix, nft, "add", "table", "inet", "onyx"])
    run_cmd(
        [
            *prefix,
            nft,
            "add",
            "chain",
            "inet",
            "onyx",
            "output",
            "{ type filter hook output priority 0 ; policy drop ; }",
        ]
    )
    run_cmd([*prefix, nft, "add", "rule", "inet", "onyx", "output", "oifname", '"lo"', "accept"])
    run_cmd(
        [*prefix, nft, "add", "rule", "inet", "onyx", "output", "ip", "daddr", params.lab_cidr, "accept"]
    )
    run_cmd(
        [
            *prefix,
            nft,
            "add",
            "rule",
            "inet",
            "onyx",
            "output",
            "reject",
            "with",
            "icmpx",
            "type",
            "admin-prohibited",
        ]
    )

    state.journal.record(
        kind="fw_table",
        resource_id=f"{params.ns}:inet:onyx",
        deployment_id=params.deployment_id,
        action="create",
        metadata={"ns": params.ns, "family": "inet", "table": "onyx", "lab_cidr": params.lab_cidr},
    )
    return {"ns": params.ns, "table": "inet onyx", "lab_cidr": params.lab_cidr, "locked_down": True}


def _ensure_bridge_table(state: LabRuntimeState, ns: str, deployment_id: str) -> None:
    prefix = state.nsenter_prefix(ns)
    nft = state.binary_path("nft")
    check = run_cmd([*prefix, nft, "list", "table", "bridge", "onyx"], check=False)
    if check.returncode == 0:
        return
    run_cmd([*prefix, nft, "add", "table", "bridge", "onyx"])
    run_cmd(
        [
            *prefix,
            nft,
            "add",
            "chain",
            "bridge",
            "onyx",
            "forward",
            "{ type filter hook forward priority 0 ; policy accept ; }",
        ]
    )
    state.journal.record(
        kind="fw_table",
        resource_id=f"{ns}:bridge:onyx",
        deployment_id=deployment_id,
        action="create",
        metadata={"ns": ns, "family": "bridge", "table": "onyx"},
    )


def op_fw_partition(state: LabRuntimeState, params: FwPartitionParams) -> dict[str, Any]:
    """Block bidirectional IPv4 traffic between `set_a` and `set_b` on the core bridge."""
    ips_a = [validate_lab_ipv4(ip, state.lab_cidr) for ip in params.set_a]
    ips_b = [validate_lab_ipv4(ip, state.lab_cidr) for ip in params.set_b]

    _ensure_bridge_table(state, params.ns, params.deployment_id)
    prefix = state.nsenter_prefix(params.ns)
    nft = state.binary_path("nft")
    comment_tag = f"part:{params.partition_id}"

    rules_added = 0
    for ip_a in ips_a:
        for ip_b in ips_b:
            if ip_a == ip_b:
                continue
            run_cmd(
                [
                    *prefix,
                    nft,
                    "add",
                    "rule",
                    "bridge",
                    "onyx",
                    "forward",
                    "ip",
                    "saddr",
                    ip_a,
                    "ip",
                    "daddr",
                    ip_b,
                    "drop",
                    "comment",
                    f'"{comment_tag}"',
                ]
            )
            run_cmd(
                [
                    *prefix,
                    nft,
                    "add",
                    "rule",
                    "bridge",
                    "onyx",
                    "forward",
                    "ip",
                    "saddr",
                    ip_b,
                    "ip",
                    "daddr",
                    ip_a,
                    "drop",
                    "comment",
                    f'"{comment_tag}"',
                ]
            )
            rules_added += 2

    state.journal.record(
        kind="fw_partition",
        resource_id=f"{params.ns}:{params.partition_id}",
        deployment_id=params.deployment_id,
        action="create",
        metadata={"ns": params.ns, "partition_id": params.partition_id, "set_a": ips_a, "set_b": ips_b},
    )
    return {
        "ns": params.ns,
        "partition_id": params.partition_id,
        "rules_added": rules_added,
        "set_a": ips_a,
        "set_b": ips_b,
    }


def op_fw_heal_partition(state: LabRuntimeState, params: FwHealPartitionParams) -> dict[str, Any]:
    """Remove all nftables drop rules tagged with `part:<partition_id>` from `bridge onyx`."""
    prefix = state.nsenter_prefix(params.ns)
    nft = state.binary_path("nft")
    listing = run_cmd([*prefix, nft, "-a", "list", "chain", "bridge", "onyx", "forward"], check=False)
    removed = 0
    marker = f'comment "part:{params.partition_id}"'
    if listing.returncode == 0:
        for line in listing.stdout.splitlines():
            if marker not in line:
                continue
            m = re.search(r"# handle (\d+)", line)
            if not m:
                continue
            handle = m.group(1)
            del_res = run_cmd(
                [*prefix, nft, "delete", "rule", "bridge", "onyx", "forward", "handle", handle],
                check=False,
            )
            if del_res.returncode == 0:
                removed += 1

    dep_id = state.ns_deployments.get(params.ns, "unknown")
    state.journal.record(
        kind="fw_partition",
        resource_id=f"{params.ns}:{params.partition_id}",
        deployment_id=dep_id,
        action="delete",
        metadata={"ns": params.ns, "partition_id": params.partition_id, "removed": removed},
    )
    return {
        "ns": params.ns,
        "partition_id": params.partition_id,
        "rules_removed": removed,
        "healed": True,
    }
