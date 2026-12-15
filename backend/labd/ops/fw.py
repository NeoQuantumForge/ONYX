"""nftables egress lockdown and L2 bridge partition operations (`fw.*`).

Strictly scopes all firewall operations to tables `inet onyx` and `bridge onyx` inside ONYX-owned
namespaces; never touches host firewall tables.
"""

from __future__ import annotations

import json
import re
from typing import Any

from labd.ops.common import LabOpError, LabRuntimeState, run_cmd
from labd.ops.tc import op_tc_apply, op_tc_clear
from labd.schemas import (
    FwClearCountryDpiParams,
    FwClearSelectiveDropParams,
    FwCountryDpiParams,
    FwHealPartitionParams,
    FwIsolateNodeParams,
    FwIsolationStatsParams,
    FwLockdownParams,
    FwPartitionParams,
    FwSelectiveDropParams,
    FwSelectiveDropStatsParams,
    FwUnisolateNodeParams,
    NetemSpec,
    TcApplyParams,
    TcClearParams,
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
    run_cmd([*prefix, nft, "add", "rule", "inet", "onyx", "output", "ip", "daddr", params.lab_cidr, "accept"])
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


def _ensure_inet_selective_drop_chains(
    state: LabRuntimeState,
    ns: str,
    deployment_id: str,
) -> None:
    prefix = state.nsenter_prefix(ns)
    nft = state.binary_path("nft")
    if run_cmd([*prefix, nft, "list", "table", "inet", "onyx"], check=False).returncode != 0:
        run_cmd([*prefix, nft, "add", "table", "inet", "onyx"])
        state.journal.record(
            kind="fw_table",
            resource_id=f"{ns}:inet:onyx",
            deployment_id=deployment_id,
            action="create",
            metadata={"ns": ns, "family": "inet", "table": "onyx"},
        )
    if run_cmd([*prefix, nft, "list", "chain", "inet", "onyx", "sdrop_out"], check=False).returncode != 0:
        run_cmd(
            [
                *prefix,
                nft,
                "add",
                "chain",
                "inet",
                "onyx",
                "sdrop_out",
                "{ type filter hook output priority -10 ; policy accept ; }",
            ]
        )
    if run_cmd([*prefix, nft, "list", "chain", "inet", "onyx", "sdrop_in"], check=False).returncode != 0:
        run_cmd(
            [
                *prefix,
                nft,
                "add",
                "chain",
                "inet",
                "onyx",
                "sdrop_in",
                "{ type filter hook input priority -10 ; policy accept ; }",
            ]
        )


def op_fw_selective_drop(state: LabRuntimeState, params: FwSelectiveDropParams) -> dict[str, Any]:
    """Install kernel-level selective packet dropping (probability/peer/size) inside a lab namespace."""
    peer_ip = validate_lab_ipv4(params.peer_ip, state.lab_cidr) if params.peer_ip is not None else None
    _ensure_inet_selective_drop_chains(state, params.ns, params.deployment_id)
    prefix = state.nsenter_prefix(params.ns)
    nft = state.binary_path("nft")
    comment_tag = f"sdrop:{params.drop_id}"

    # Remove any prior rule with the same drop_id for idempotency
    op_fw_clear_selective_drop(state, FwClearSelectiveDropParams(ns=params.ns, drop_id=params.drop_id))

    threshold = round(params.drop_probability * 10_000)
    chains: list[tuple[str, str]] = []
    if params.direction in ("egress", "both"):
        chains.append(("sdrop_out", "daddr"))
    if params.direction in ("ingress", "both"):
        chains.append(("sdrop_in", "saddr"))

    rules_added = 0
    backend = "nftables"
    try:
        for chain, addr_dir in chains:
            cmd = [*prefix, nft, "add", "rule", "inet", "onyx", chain]
            if chain == "sdrop_out":
                cmd.extend(["oifname", '"eth0"'])
            else:
                cmd.extend(["iifname", '"eth0"'])
            if peer_ip is not None:
                cmd.extend(["ip", addr_dir, peer_ip])
            if params.min_bytes is not None:
                cmd.extend(["ip", "length", ">=", str(params.min_bytes)])
            if params.max_bytes is not None:
                cmd.extend(["ip", "length", "<=", str(params.max_bytes)])
            if threshold < 10_000:
                cmd.extend(["numgen", "random", "mod", "10000", "<", str(max(1, threshold))])
            cmd.extend(["counter", "drop", "comment", f'"{comment_tag}"'])
            run_cmd(cmd)
            rules_added += 1
    except LabOpError:
        # Fallback to tc netem loss random if kernel lacks nft_numgen
        op_fw_clear_selective_drop(state, FwClearSelectiveDropParams(ns=params.ns, drop_id=params.drop_id))
        op_tc_apply(
            state,
            TcApplyParams(
                ns=params.ns,
                iface="eth0",
                spec=NetemSpec(
                    loss_pct=round(params.drop_probability * 100.0, 3),
                    peer_ip=peer_ip,
                ),
            ),
        )
        backend = "tc_fallback"
        rules_added = 1

    state.journal.record(
        kind="fw_selective_drop",
        resource_id=f"{params.ns}:{params.drop_id}",
        deployment_id=params.deployment_id,
        action="create",
        metadata={
            "ns": params.ns,
            "drop_id": params.drop_id,
            "drop_probability": params.drop_probability,
            "direction": params.direction,
            "peer_ip": peer_ip,
            "min_bytes": params.min_bytes,
            "max_bytes": params.max_bytes,
            "backend": backend,
        },
    )
    return {
        "ns": params.ns,
        "drop_id": params.drop_id,
        "drop_probability": params.drop_probability,
        "direction": params.direction,
        "peer_ip": peer_ip,
        "min_bytes": params.min_bytes,
        "max_bytes": params.max_bytes,
        "rules_added": rules_added,
        "backend": backend,
        "applied": True,
    }


def op_fw_clear_selective_drop(
    state: LabRuntimeState,
    params: FwClearSelectiveDropParams,
) -> dict[str, Any]:
    """Remove all selective-drop rules tagged with `sdrop:<drop_id>` from `inet onyx` (and tc fallback)."""
    prefix = state.nsenter_prefix(params.ns)
    nft = state.binary_path("nft")
    marker = f'comment "sdrop:{params.drop_id}"'
    removed = 0
    for chain in ("sdrop_out", "sdrop_in"):
        listing = run_cmd([*prefix, nft, "-a", "list", "chain", "inet", "onyx", chain], check=False)
        if listing.returncode != 0:
            continue
        for line in listing.stdout.splitlines():
            if marker not in line:
                continue
            m = re.search(r"# handle (\d+)", line)
            if not m:
                continue
            handle = m.group(1)
            del_res = run_cmd(
                [*prefix, nft, "delete", "rule", "inet", "onyx", chain, "handle", handle],
                check=False,
            )
            if del_res.returncode == 0:
                removed += 1

    # Also check journal to clear tc_fallback if used
    active = state.journal.reconstruct_active()
    rec = active.get(("fw_selective_drop", f"{params.ns}:{params.drop_id}"))
    if rec is not None and rec.metadata.get("backend") == "tc_fallback":
        op_tc_clear(state, TcClearParams(ns=params.ns, iface="eth0"))

    dep_id = state.ns_deployments.get(params.ns, "unknown")
    state.journal.record(
        kind="fw_selective_drop",
        resource_id=f"{params.ns}:{params.drop_id}",
        deployment_id=dep_id,
        action="delete",
        metadata={"ns": params.ns, "drop_id": params.drop_id, "removed": removed},
    )
    return {
        "ns": params.ns,
        "drop_id": params.drop_id,
        "rules_removed": removed,
        "cleared": True,
    }


def op_fw_selective_drop_stats(
    state: LabRuntimeState,
    params: FwSelectiveDropStatsParams,
) -> dict[str, Any]:
    """Read real kernel packet/byte drop counters for `sdrop:<drop_id>` from nftables."""
    prefix = state.nsenter_prefix(params.ns)
    nft = state.binary_path("nft")
    tag = f"sdrop:{params.drop_id}"
    packets = 0
    byte_count = 0
    matched_rules = 0

    res = run_cmd([*prefix, nft, "-j", "list", "table", "inet", "onyx"], check=False)
    if res.returncode == 0 and res.stdout.strip():
        try:
            doc = json.loads(res.stdout)
            for item in doc.get("nftables", []):
                rule = item.get("rule") if isinstance(item, dict) else None
                if not isinstance(rule, dict) or rule.get("comment") != tag:
                    continue
                matched_rules += 1
                for expr in rule.get("expr", []):
                    if isinstance(expr, dict) and isinstance(expr.get("counter"), dict):
                        ctr = expr["counter"]
                        packets += int(ctr.get("packets", 0))
                        byte_count += int(ctr.get("bytes", 0))
        except (ValueError, TypeError):
            pass

    return {
        "ns": params.ns,
        "drop_id": params.drop_id,
        "matched_rules": matched_rules,
        "dropped_packets": packets,
        "dropped_bytes": byte_count,
    }


def _ensure_inet_isolation_chains(
    state: LabRuntimeState,
    ns: str,
    deployment_id: str,
) -> None:
    prefix = state.nsenter_prefix(ns)
    nft = state.binary_path("nft")
    if run_cmd([*prefix, nft, "list", "table", "inet", "onyx"], check=False).returncode != 0:
        run_cmd([*prefix, nft, "add", "table", "inet", "onyx"])
        state.journal.record(
            kind="fw_table",
            resource_id=f"{ns}:inet:onyx",
            deployment_id=deployment_id,
            action="create",
            metadata={"ns": ns, "family": "inet", "table": "onyx"},
        )
    if run_cmd([*prefix, nft, "list", "chain", "inet", "onyx", "isolate_out"], check=False).returncode != 0:
        run_cmd(
            [
                *prefix,
                nft,
                "add",
                "chain",
                "inet",
                "onyx",
                "isolate_out",
                "{ type filter hook output priority -20 ; policy accept ; }",
            ]
        )
    if run_cmd([*prefix, nft, "list", "chain", "inet", "onyx", "isolate_in"], check=False).returncode != 0:
        run_cmd(
            [
                *prefix,
                nft,
                "add",
                "chain",
                "inet",
                "onyx",
                "isolate_in",
                "{ type filter hook input priority -20 ; policy accept ; }",
            ]
        )


def op_fw_isolate_node(state: LabRuntimeState, params: FwIsolateNodeParams) -> dict[str, Any]:
    """Drop all non-loopback ingress and egress traffic on `eth0` in a lab node namespace (S24)."""
    _ensure_inet_isolation_chains(state, params.ns, params.deployment_id)
    prefix = state.nsenter_prefix(params.ns)
    nft = state.binary_path("nft")
    comment_tag = f"iso:{params.isolation_id}"

    # Idempotent: clear any prior rules with same isolation_id first
    op_fw_unisolate_node(state, FwUnisolateNodeParams(ns=params.ns, isolation_id=params.isolation_id))

    run_cmd(
        [
            *prefix,
            nft,
            "add",
            "rule",
            "inet",
            "onyx",
            "isolate_out",
            "oifname",
            '"eth0"',
            "counter",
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
            "inet",
            "onyx",
            "isolate_in",
            "iifname",
            '"eth0"',
            "counter",
            "drop",
            "comment",
            f'"{comment_tag}"',
        ]
    )
    state.journal.record(
        kind="fw_isolation",
        resource_id=f"{params.ns}:{params.isolation_id}",
        deployment_id=params.deployment_id,
        action="create",
        metadata={"ns": params.ns, "isolation_id": params.isolation_id},
    )
    return {
        "ns": params.ns,
        "isolation_id": params.isolation_id,
        "rules_added": 2,
        "isolated": True,
    }


def op_fw_unisolate_node(state: LabRuntimeState, params: FwUnisolateNodeParams) -> dict[str, Any]:
    """Remove all node-isolation drop rules tagged `iso:<isolation_id>` from `inet onyx`."""
    prefix = state.nsenter_prefix(params.ns)
    nft = state.binary_path("nft")
    marker = f'comment "iso:{params.isolation_id}"'
    removed = 0
    for chain in ("isolate_out", "isolate_in"):
        listing = run_cmd([*prefix, nft, "-a", "list", "chain", "inet", "onyx", chain], check=False)
        if listing.returncode != 0:
            continue
        for line in listing.stdout.splitlines():
            if marker not in line:
                continue
            m = re.search(r"# handle (\d+)", line)
            if not m:
                continue
            handle = m.group(1)
            del_res = run_cmd(
                [*prefix, nft, "delete", "rule", "inet", "onyx", chain, "handle", handle],
                check=False,
            )
            if del_res.returncode == 0:
                removed += 1

    dep_id = state.ns_deployments.get(params.ns, "unknown")
    state.journal.record(
        kind="fw_isolation",
        resource_id=f"{params.ns}:{params.isolation_id}",
        deployment_id=dep_id,
        action="delete",
        metadata={"ns": params.ns, "isolation_id": params.isolation_id, "removed": removed},
    )
    return {
        "ns": params.ns,
        "isolation_id": params.isolation_id,
        "rules_removed": removed,
        "isolated": False,
    }


def op_fw_isolation_stats(state: LabRuntimeState, params: FwIsolationStatsParams) -> dict[str, Any]:
    """Read real kernel packet/byte drop counters for `iso:<isolation_id>` from nftables."""
    prefix = state.nsenter_prefix(params.ns)
    nft = state.binary_path("nft")
    tag = f"iso:{params.isolation_id}"
    packets = 0
    byte_count = 0
    matched_rules = 0

    res = run_cmd([*prefix, nft, "-j", "list", "table", "inet", "onyx"], check=False)
    if res.returncode == 0 and res.stdout.strip():
        try:
            doc = json.loads(res.stdout)
            for item in doc.get("nftables", []):
                rule = item.get("rule") if isinstance(item, dict) else None
                if not isinstance(rule, dict) or rule.get("comment") != tag:
                    continue
                matched_rules += 1
                for expr in rule.get("expr", []):
                    if isinstance(expr, dict) and isinstance(expr.get("counter"), dict):
                        ctr = expr["counter"]
                        packets += int(ctr.get("packets", 0))
                        byte_count += int(ctr.get("bytes", 0))
        except (ValueError, TypeError):
            pass

    return {
        "ns": params.ns,
        "isolation_id": params.isolation_id,
        "matched_rules": matched_rules,
        "dropped_packets": packets,
        "dropped_bytes": byte_count,
    }


def _ensure_inet_dpi_chains(
    state: LabRuntimeState,
    ns: str,
    deployment_id: str,
) -> None:
    prefix = state.nsenter_prefix(ns)
    nft = state.binary_path("nft")
    if run_cmd([*prefix, nft, "list", "table", "inet", "onyx"], check=False).returncode != 0:
        run_cmd([*prefix, nft, "add", "table", "inet", "onyx"])
        state.journal.record(
            kind="fw_table",
            resource_id=f"{ns}:inet:onyx",
            deployment_id=deployment_id,
            action="create",
            metadata={"ns": ns, "family": "inet", "table": "onyx"},
        )
    if run_cmd([*prefix, nft, "list", "chain", "inet", "onyx", "dpi_out"], check=False).returncode != 0:
        run_cmd(
            [
                *prefix,
                nft,
                "add",
                "chain",
                "inet",
                "onyx",
                "dpi_out",
                "{ type filter hook output priority -15 ; policy accept ; }",
            ]
        )
    if run_cmd([*prefix, nft, "list", "chain", "inet", "onyx", "dpi_in"], check=False).returncode != 0:
        run_cmd(
            [
                *prefix,
                nft,
                "add",
                "chain",
                "inet",
                "onyx",
                "dpi_in",
                "{ type filter hook input priority -15 ; policy accept ; }",
            ]
        )


def op_fw_clear_country_dpi(
    state: LabRuntimeState,
    params: FwClearCountryDpiParams,
) -> dict[str, Any]:
    """Remove all countrywide National Firewall / DPI rules tagged `dpi:<CC>` from `inet onyx`."""
    prefix = state.nsenter_prefix(params.ns)
    nft = state.binary_path("nft")
    marker = f'comment "dpi:{params.country_code}"'
    removed = 0
    for chain in ("dpi_out", "dpi_in"):
        listing = run_cmd([*prefix, nft, "-a", "list", "chain", "inet", "onyx", chain], check=False)
        if listing.returncode != 0:
            continue
        for line in listing.stdout.splitlines():
            if marker not in line:
                continue
            m = re.search(r"# handle (\d+)", line)
            if not m:
                continue
            handle = m.group(1)
            del_res = run_cmd(
                [*prefix, nft, "delete", "rule", "inet", "onyx", chain, "handle", handle],
                check=False,
            )
            if del_res.returncode == 0:
                removed += 1

    dep_id = state.ns_deployments.get(params.ns, "unknown")
    state.journal.record(
        kind="fw_country_dpi",
        resource_id=f"{params.ns}:{params.country_code}",
        deployment_id=dep_id,
        action="delete",
        metadata={"ns": params.ns, "country_code": params.country_code, "removed": removed},
    )
    return {
        "ns": params.ns,
        "country_code": params.country_code,
        "rules_removed": removed,
        "cleared": True,
    }


def op_fw_apply_country_dpi(
    state: LabRuntimeState,
    params: FwCountryDpiParams,
) -> dict[str, Any]:
    """Enforce per-country National Firewall / DPI rules inside an ONYX namespace (`inet onyx`)."""
    # Clear existing DPI rules for this country first for idempotency
    op_fw_clear_country_dpi(
        state,
        FwClearCountryDpiParams(ns=params.ns, country_code=params.country_code),
    )

    if params.mode == "off":
        return {
            "ns": params.ns,
            "country_code": params.country_code,
            "mode": "off",
            "bypass_method": params.bypass_method,
            "rules_added": 0,
            "effective_blocked": False,
        }

    # Satellite bridge bypasses terrestrial national IXP firewalls entirely
    if params.bypass_method == "satellite_bridge":
        state.journal.record(
            kind="fw_country_dpi",
            resource_id=f"{params.ns}:{params.country_code}",
            deployment_id=params.deployment_id,
            action="create",
            metadata={
                "ns": params.ns,
                "country_code": params.country_code,
                "mode": params.mode,
                "bypass_method": params.bypass_method,
                "effective_blocked": False,
            },
        )
        return {
            "ns": params.ns,
            "country_code": params.country_code,
            "mode": params.mode,
            "bypass_method": params.bypass_method,
            "rules_added": 0,
            "effective_blocked": False,
        }

    _ensure_inet_dpi_chains(state, params.ns, params.deployment_id)
    prefix = state.nsenter_prefix(params.ns)
    nft = state.binary_path("nft")
    comment_tag = f"dpi:{params.country_code}"
    rules_added = 0

    if params.mode == "full_blackout":
        run_cmd(
            [
                *prefix,
                nft,
                "add",
                "rule",
                "inet",
                "onyx",
                "dpi_out",
                "oifname",
                '"eth0"',
                "counter",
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
                "inet",
                "onyx",
                "dpi_in",
                "iifname",
                '"eth0"',
                "counter",
                "drop",
                "comment",
                f'"{comment_tag}"',
            ]
        )
        rules_added += 2
        effective_blocked = True
    else:
        # If WebTunnel HTTPS bypass is active, accept TLS 1.3 HTTPS fronting ports before DPI drops
        if params.bypass_method == "webtunnel":
            for port in sorted({443, params.webtunnel_port}):
                run_cmd(
                    [
                        *prefix,
                        nft,
                        "add",
                        "rule",
                        "inet",
                        "onyx",
                        "dpi_out",
                        "oifname",
                        '"eth0"',
                        "tcp",
                        "dport",
                        str(port),
                        "counter",
                        "accept",
                        "comment",
                        f'"{comment_tag}"',
                    ]
                )
                rules_added += 1

        # Block standard Tor ORPort/DirPort ranges used by lab daemons
        port_ranges = ["5000-7999", "9000-9199"]
        if params.mode == "active_probing_obfs4_block":
            port_ranges.append("9200-9599")
        for prange in port_ranges:
            run_cmd(
                [
                    *prefix,
                    nft,
                    "add",
                    "rule",
                    "inet",
                    "onyx",
                    "dpi_out",
                    "oifname",
                    '"eth0"',
                    "tcp",
                    "dport",
                    prange,
                    "counter",
                    "drop",
                    "comment",
                    f'"{comment_tag}"',
                ]
            )
            rules_added += 1
        effective_blocked = params.bypass_method != "webtunnel"

    state.journal.record(
        kind="fw_country_dpi",
        resource_id=f"{params.ns}:{params.country_code}",
        deployment_id=params.deployment_id,
        action="create",
        metadata={
            "ns": params.ns,
            "country_code": params.country_code,
            "mode": params.mode,
            "bypass_method": params.bypass_method,
            "rules_added": rules_added,
            "effective_blocked": effective_blocked,
        },
    )
    return {
        "ns": params.ns,
        "country_code": params.country_code,
        "mode": params.mode,
        "bypass_method": params.bypass_method,
        "rules_added": rules_added,
        "effective_blocked": effective_blocked,
    }
