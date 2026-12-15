"""Linux policy routing & nftables packet-marking operations for Phase 15 BGP Hijack / RAPTOR (`route.*`).

Strictly scopes all routing tables (table 166), policy rules (priority 1660), more-specific static
routes, and nftables rules (`inet onyx`) inside ONYX-owned namespaces and within `state.lab_cidr`.
Never touches host routing or host firewall tables.
"""

from __future__ import annotations

import json
import re
from typing import Any

from labd.ops.common import LabRuntimeState, run_cmd
from labd.schemas import (
    RouteApplyBgpHijackParams,
    RouteClearBgpHijackParams,
    RouteListBgpHijackParams,
    validate_lab_ipv4,
    validate_lab_prefix,
)

BGP_ROUTING_TABLE = "166"
BGP_RULE_PREF = "1660"
BGP_FWMARK = "0x166"


def _ensure_bgp_nft_chains(state: LabRuntimeState, ns: str, deployment_id: str) -> None:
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
    out_chk = run_cmd([*prefix, nft, "list", "chain", "inet", "onyx", "bgp_hijack_out"], check=False)
    if out_chk.returncode != 0:
        run_cmd(
            [
                *prefix,
                nft,
                "add",
                "chain",
                "inet",
                "onyx",
                "bgp_hijack_out",
                "{ type route hook output priority -150 ; policy accept ; }",
            ]
        )
    if run_cmd([*prefix, nft, "list", "chain", "inet", "onyx", "bgp_hijack_in"], check=False).returncode != 0:
        run_cmd(
            [
                *prefix,
                nft,
                "add",
                "chain",
                "inet",
                "onyx",
                "bgp_hijack_in",
                "{ type filter hook input priority -150 ; policy accept ; }",
            ]
        )


def _clear_nft_bgp_rules(state: LabRuntimeState, ns: str, hijack_id: str) -> int:
    prefix = state.nsenter_prefix(ns)
    nft = state.binary_path("nft")
    marker = f'comment "bgp:{hijack_id}"'
    removed = 0
    for chain in ("bgp_hijack_out", "bgp_hijack_in"):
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
    return removed


def op_route_apply_bgp_hijack(
    state: LabRuntimeState,
    params: RouteApplyBgpHijackParams,
) -> dict[str, Any]:
    """Install a real kernel more-specific prefix route + RAPTOR policy rule inside an ONYX namespace."""
    announced = validate_lab_prefix(params.announced_prefix, state.lab_cidr)
    nexthop = validate_lab_ipv4(params.nexthop_ip, state.lab_cidr) if params.nexthop_ip else None

    # Idempotently clear any prior rules for this hijack_id first
    op_route_clear_bgp_hijack(
        state,
        RouteClearBgpHijackParams(ns=params.ns, hijack_id=params.hijack_id),
    )

    prefix = state.nsenter_prefix(params.ns)
    ip_bin = state.binary_path("ip")
    nft = state.binary_path("nft")

    _ensure_bgp_nft_chains(state, params.ns, params.deployment_id)
    comment_tag = f"bgp:{params.hijack_id}"

    # 1. Install nftables packet-marking & counter rules for forward hijack + optional asymmetric TCP ACK path
    nft_rules_added = 0
    run_cmd(
        [
            *prefix,
            nft,
            "add",
            "rule",
            "inet",
            "onyx",
            "bgp_hijack_out",
            "ip",
            "daddr",
            announced,
            "meta",
            "mark",
            "set",
            BGP_FWMARK,
            "counter",
            "comment",
            f'"{comment_tag}"',
        ]
    )
    nft_rules_added += 1

    if params.asymmetric_raptor:
        # Asymmetric RAPTOR return path: intercept TCP ACK packets returning from hijacked prefix
        run_cmd(
            [
                *prefix,
                nft,
                "add",
                "rule",
                "inet",
                "onyx",
                "bgp_hijack_in",
                "ip",
                "saddr",
                announced,
                "tcp",
                "flags",
                "&",
                "ack",
                "==",
                "ack",
                "meta",
                "mark",
                "set",
                BGP_FWMARK,
                "counter",
                "comment",
                f'"{comment_tag}"',
            ]
        )
        nft_rules_added += 1

    # 2. Install real Linux kernel policy rule (fwmark -> table 166) and more-specific static route
    # Ensure no duplicate pref 1660 rule exists
    run_cmd([*prefix, ip_bin, "rule", "del", "pref", BGP_RULE_PREF], check=False)
    run_cmd(
        [
            *prefix,
            ip_bin,
            "rule",
            "add",
            "fwmark",
            BGP_FWMARK,
            "lookup",
            BGP_ROUTING_TABLE,
            "pref",
            BGP_RULE_PREF,
        ]
    )

    # Install more-specific prefix into both table 166 and main (metric 10) for longest-prefix match
    route_base = [announced]
    if nexthop is not None:
        route_base.extend(["via", nexthop, "dev", "eth0", "onlink"])
    else:
        route_base.extend(["dev", "eth0", "scope", "link"])

    run_cmd([*prefix, ip_bin, "route", "replace", *route_base, "proto", "static", "table", BGP_ROUTING_TABLE])
    run_cmd([*prefix, ip_bin, "route", "replace", *route_base, "proto", "static", "metric", "10"])

    # Read back kernel routing table for verifiable evidence
    table_res = run_cmd(
        [*prefix, ip_bin, "-j", "route", "show", "table", BGP_ROUTING_TABLE],
        check=False,
    )
    kernel_routes: list[dict[str, Any]] = []
    if table_res.returncode == 0 and table_res.stdout.strip():
        try:
            parsed = json.loads(table_res.stdout)
            if isinstance(parsed, list):
                kernel_routes = parsed
        except ValueError:
            kernel_routes = []

    state.journal.record(
        kind="route_bgp_hijack",
        resource_id=f"{params.ns}:{params.hijack_id}",
        deployment_id=params.deployment_id,
        action="create",
        metadata={
            "ns": params.ns,
            "hijack_id": params.hijack_id,
            "announced_prefix": announced,
            "rogue_as": params.rogue_as,
            "asymmetric_raptor": params.asymmetric_raptor,
            "nexthop_ip": nexthop,
            "table": BGP_ROUTING_TABLE,
        },
    )
    return {
        "ns": params.ns,
        "hijack_id": params.hijack_id,
        "announced_prefix": announced,
        "rogue_as": params.rogue_as,
        "asymmetric_raptor": params.asymmetric_raptor,
        "routing_table": int(BGP_ROUTING_TABLE),
        "policy_rule_pref": int(BGP_RULE_PREF),
        "fwmark": BGP_FWMARK,
        "nft_rules_added": nft_rules_added,
        "kernel_routes": kernel_routes,
        "applied": True,
    }


def op_route_clear_bgp_hijack(
    state: LabRuntimeState,
    params: RouteClearBgpHijackParams,
) -> dict[str, Any]:
    """Remove all BGP hijack policy rules, more-specific routes, and nftables markers in `params.ns`."""
    prefix = state.nsenter_prefix(params.ns)
    ip_bin = state.binary_path("ip")

    removed_nft = _clear_nft_bgp_rules(state, params.ns, params.hijack_id)

    # Flush table 166 and delete policy rule pref 1660
    run_cmd([*prefix, ip_bin, "rule", "del", "pref", BGP_RULE_PREF], check=False)

    # Remove any static metric-10 routes matching active table 166 entries before flushing
    table_res = run_cmd([*prefix, ip_bin, "-j", "route", "show", "table", BGP_ROUTING_TABLE], check=False)
    removed_routes = 0
    if table_res.returncode == 0 and table_res.stdout.strip():
        try:
            entries = json.loads(table_res.stdout)
            if isinstance(entries, list):
                for entry in entries:
                    dst = entry.get("dst")
                    if isinstance(dst, str) and dst:
                        del_main = run_cmd(
                            [*prefix, ip_bin, "route", "del", dst, "proto", "static", "metric", "10"],
                            check=False,
                        )
                        if del_main.returncode == 0:
                            removed_routes += 1
        except ValueError:
            pass

    flush_res = run_cmd([*prefix, ip_bin, "route", "flush", "table", BGP_ROUTING_TABLE], check=False)
    if flush_res.returncode == 0:
        removed_routes += 1

    dep_id = state.ns_deployments.get(params.ns, "unknown")
    state.journal.record(
        kind="route_bgp_hijack",
        resource_id=f"{params.ns}:{params.hijack_id}",
        deployment_id=dep_id,
        action="delete",
        metadata={
            "ns": params.ns,
            "hijack_id": params.hijack_id,
            "removed_nft": removed_nft,
            "removed_routes": removed_routes,
        },
    )
    return {
        "ns": params.ns,
        "hijack_id": params.hijack_id,
        "nft_rules_removed": removed_nft,
        "routes_removed": removed_routes,
        "cleared": True,
    }


def op_route_list_bgp_hijack(
    state: LabRuntimeState,
    params: RouteListBgpHijackParams,
) -> dict[str, Any]:
    """Read back active kernel BGP hijack routes and nftables counters from `params.ns`."""
    prefix = state.nsenter_prefix(params.ns)
    ip_bin = state.binary_path("ip")
    nft = state.binary_path("nft")

    routes: list[dict[str, Any]] = []
    res = run_cmd([*prefix, ip_bin, "-j", "route", "show", "table", BGP_ROUTING_TABLE], check=False)
    if res.returncode == 0 and res.stdout.strip():
        try:
            parsed = json.loads(res.stdout)
            if isinstance(parsed, list):
                routes = parsed
        except ValueError:
            routes = []

    matched_packets = 0
    matched_bytes = 0
    nft_res = run_cmd([*prefix, nft, "-j", "list", "table", "inet", "onyx"], check=False)
    if nft_res.returncode == 0 and nft_res.stdout.strip():
        try:
            doc = json.loads(nft_res.stdout)
            for item in doc.get("nftables", []):
                rule = item.get("rule") if isinstance(item, dict) else None
                if not isinstance(rule, dict):
                    continue
                comment = rule.get("comment")
                if not isinstance(comment, str) or not comment.startswith("bgp:"):
                    continue
                for expr in rule.get("expr", []):
                    if isinstance(expr, dict) and isinstance(expr.get("counter"), dict):
                        ctr = expr["counter"]
                        matched_packets += int(ctr.get("packets", 0))
                        matched_bytes += int(ctr.get("bytes", 0))
        except (ValueError, TypeError):
            pass

    return {
        "ns": params.ns,
        "routing_table": int(BGP_ROUTING_TABLE),
        "routes": routes,
        "matched_packets": matched_packets,
        "matched_bytes": matched_bytes,
    }
