"""Topology validation engine enforcing every rule in NETWORK_MODEL.md §2.4."""

from __future__ import annotations

import ipaddress
from collections import defaultdict
from typing import Literal

from pydantic import BaseModel

from app.core.config import PROFILE_GUIDANCE, ResourceProfile
from app.infrastructure.capabilities import CapabilityReport
from app.network.topology import TopologyModel
from app.protocols.registry import Execution, NodeKind

RELAY_KINDS: frozenset[NodeKind] = frozenset({NodeKind.GUARD, NodeKind.MIDDLE, NodeKind.EXIT})


class ValidationIssue(BaseModel):
    rule_id: str
    level: Literal["error", "warning"]
    message: str
    node_id: str | None = None
    link_id: str | None = None


class TopologyValidationReport(BaseModel):
    topology_id: str
    topology_version: int
    valid: bool
    error_count: int
    warning_count: int
    issues: list[ValidationIssue]
    profile: ResourceProfile
    tor_process_count: int
    tor_process_limit: int


def _transport_available(transport: str, capabilities: CapabilityReport) -> tuple[bool, str]:
    if transport == "none":
        return True, ""
    if transport == "obfs4":
        ok = capabilities.tools["obfs4proxy"].found or capabilities.tools["lyrebird"].found
        return ok, "obfs4proxy or lyrebird"
    if transport == "webtunnel":
        ok = capabilities.tools["webtunnel"].found
        return ok, "webtunnel"
    if transport == "snowflake":
        ok = capabilities.tools["snowflake_client"].found
        return ok, "snowflake-client"
    return False, transport


def validate_topology(
    topology: TopologyModel,
    *,
    profile: ResourceProfile,
    capabilities: CapabilityReport,
    host_lab_cidr: str,
    tor_process_limit_override: int | None = None,
) -> TopologyValidationReport:
    """Validate a topology against every rule in NETWORK_MODEL.md §2.4."""
    issues: list[ValidationIssue] = []

    nodes_by_id = {node.id: node for node in topology.nodes}
    tor_nodes = [node for node in topology.nodes if node.execution == Execution.TOR_PROCESS]
    deployable_nodes = [
        node for node in topology.nodes if node.execution in (Execution.TOR_PROCESS, Execution.LAB_HOST)
    ]

    # 1. Unique node names
    names_seen: dict[str, list[str]] = defaultdict(list)
    for node in topology.nodes:
        normalized = node.name.strip().lower()
        names_seen[normalized].append(node.id)
    for norm_name, ids in names_seen.items():
        if len(ids) > 1:
            for dup_id in ids:
                issues.append(
                    ValidationIssue(
                        rule_id="UNIQUE_NODE_NAMES",
                        level="error",
                        message=f"Duplicate node name '{norm_name}' within topology (must be unique).",
                        node_id=dup_id,
                    )
                )

    # 2. Links reference existing nodes & 3. No self-links
    for link in topology.links:
        if link.a not in nodes_by_id or link.b not in nodes_by_id:
            missing = [ep for ep in (link.a, link.b) if ep not in nodes_by_id]
            issues.append(
                ValidationIssue(
                    rule_id="LINK_REFERENCES_VALID_NODES",
                    level="error",
                    message=f"Link '{link.id}' references non-existent node(s): {', '.join(missing)}.",
                    link_id=link.id,
                )
            )
        if link.a == link.b:
            issues.append(
                ValidationIssue(
                    rule_id="NO_SELF_LINKS",
                    level="error",
                    message=f"Link '{link.id}' connects node '{link.a}' to itself (self-links forbidden).",
                    node_id=link.a if link.a in nodes_by_id else None,
                    link_id=link.id,
                )
            )

    # 4 & 5. Directory authority requirements for real Tor networks
    dir_auths = [node for node in tor_nodes if node.kind == NodeKind.DIR_AUTH]
    if tor_nodes:
        if len(dir_auths) < 1:
            issues.append(
                ValidationIssue(
                    rule_id="DIR_AUTH_REQUIRED",
                    level="error",
                    message=(
                        "Real Tor network requires at least 1 directory_authority node "
                        "with execution=tor_process."
                    ),
                )
            )
        elif len(dir_auths) < 3:
            issues.append(
                ValidationIssue(
                    rule_id="DIR_AUTH_QUORUM_LOW",
                    level="warning",
                    message=(
                        f"Only {len(dir_auths)} directory authority node(s) defined; "
                        "< 3 directory authorities yields a fragile consensus."
                    ),
                )
            )

    # 6. Exit-requiring traffic needs an exit-role relay
    exit_requiring_clients = [
        node
        for node in tor_nodes
        if node.kind == NodeKind.TOR_CLIENT and bool(node.config.get("requires_exit_traffic", True))
    ]
    real_relays = [node for node in tor_nodes if node.kind in RELAY_KINDS]
    exit_capable_relays = [
        node
        for node in real_relays
        if (node.kind == NodeKind.EXIT or node.config.get("requested_role") == "exit")
        and node.config.get("exit_policy", "lab_only") != "reject_all"
    ]
    if exit_requiring_clients and not exit_capable_relays:
        issues.append(
            ValidationIssue(
                rule_id="EXIT_RELAY_REQUIRED",
                level="error",
                message=(
                    "Topology has Tor client(s) configured for exit traffic, "
                    "but no exit-role relay with lab_only exit policy is defined."
                ),
                node_id=exit_requiring_clients[0].id,
            )
        )

    # 7. At least 3 distinct relays able to form guard / middle / exit
    if tor_nodes:
        roles_present: set[str] = set()
        for relay in real_relays:
            role = str(relay.config.get("requested_role") or "")
            if not role:
                if relay.kind == NodeKind.GUARD:
                    role = "guard"
                elif relay.kind == NodeKind.EXIT:
                    role = "exit"
                else:
                    role = "middle"
            roles_present.add(role)
        has_clients_or_relays = bool(
            real_relays
            or any(n.kind in (NodeKind.TOR_CLIENT, NodeKind.ONION_SERVICE) for n in tor_nodes)
        )
        if has_clients_or_relays and (
            len(real_relays) < 3 or not {"guard", "middle", "exit"}.issubset(roles_present)
        ):
            missing_roles = sorted({"guard", "middle", "exit"} - roles_present)
            detail_roles = f" (missing role(s): {', '.join(missing_roles)})" if missing_roles else ""
            issues.append(
                ValidationIssue(
                    rule_id="RELAY_PATH_DIVERSITY",
                    level="error",
                    message=(
                        "Circuit experiments require >= 3 relays able to form distinct "
                        f"guard/middle/exit hops; found {len(real_relays)} relay(s){detail_roles}."
                    ),
                )
            )

    # 8. Onion service HSDir + intro(3) + rend(1) relay count
    onion_services = [node for node in tor_nodes if node.kind == NodeKind.ONION_SERVICE]
    if onion_services:
        hsdir_relays = [relay for relay in real_relays if bool(relay.config.get("hsdir", False))]
        if len(hsdir_relays) < 1:
            issues.append(
                ValidationIssue(
                    rule_id="ONION_SERVICE_HSDIR_REQUIRED",
                    level="error",
                    message=(
                        "Onion service requires at least 1 tor_process relay with HSDir flag requested "
                        "(config.hsdir = true)."
                    ),
                    node_id=onion_services[0].id,
                )
            )
        if len(real_relays) < 4:
            issues.append(
                ValidationIssue(
                    rule_id="ONION_SERVICE_RELAY_COUNT",
                    level="warning",
                    message=(
                        f"Onion service has only {len(real_relays)} relay(s); "
                        "recommend >= 4 relays for 3 introduction points plus 1 rendezvous point."
                    ),
                    node_id=onion_services[0].id,
                )
            )

    # 9. Number of tor_process nodes exceeds active profile cap
    profile_limit = (
        tor_process_limit_override
        if tor_process_limit_override is not None
        else PROFILE_GUIDANCE[profile].advisory_max_tor_processes
    )
    if len(tor_nodes) > profile_limit:
        issues.append(
            ValidationIssue(
                rule_id="TOR_PROFILE_CAP_EXCEEDED",
                level="error",
                message=(
                    f"Topology defines {len(tor_nodes)} tor_process nodes, exceeding the "
                    f"'{profile.value}' profile ceiling of {profile_limit}."
                ),
            )
        )

    # 10. Namespaced backend: every tor_process/lab_host node attached to L2/L3 fabric
    if topology.tor_backend == "namespaced" and deployable_nodes:
        attached_ids: set[str] = set()
        for link in topology.links:
            if link.kind in ("lan", "wan") and link.a in nodes_by_id and link.b in nodes_by_id:
                node_a = nodes_by_id[link.a]
                node_b = nodes_by_id[link.b]
                if (
                    node_a.execution in (Execution.TOR_PROCESS, Execution.LAB_HOST)
                    and node_b.execution in (Execution.TOR_PROCESS, Execution.LAB_HOST)
                    and link.a != link.b
                ):
                    attached_ids.add(link.a)
                    attached_ids.add(link.b)
        for node in deployable_nodes:
            if node.id not in attached_ids:
                issues.append(
                    ValidationIssue(
                        rule_id="NAMESPACED_FABRIC_ATTACHMENT",
                        level="error",
                        message=(
                            f"Deployable node '{node.name}' ({node.execution.value}) is not attached "
                            "to the L2/L3 fabric via a deployable (lan/wan) link."
                        ),
                        node_id=node.id,
                    )
                )

    # 11. Loopback backend: link conditions not supported
    if topology.tor_backend == "loopback":
        for link in topology.links:
            if link.conditions.has_active_conditions():
                issues.append(
                    ValidationIssue(
                        rule_id="LOOPBACK_CONDITIONS_UNSUPPORTED",
                        level="error",
                        message=(
                            f"Link '{link.id}' defines network emulation conditions, which are not "
                            "supported on the 'loopback' Tor backend."
                        ),
                        link_id=link.id,
                    )
                )

    # 11b. Reorder requires delay > 0 (NETWORK_MODEL.md §4)
    for link in topology.links:
        if link.conditions.reorder_pct > 0.0 and link.conditions.delay_ms <= 0.0:
            issues.append(
                ValidationIssue(
                    rule_id="LINK_REORDER_REQUIRES_DELAY",
                    level="error",
                    message=(
                        f"Link '{link.id}' sets reorder_pct={link.conditions.reorder_pct}%, "
                        "which requires delay_ms > 0 in Linux netem."
                    ),
                    link_id=link.id,
                )
            )

    # 12. Custom addresses must stay inside topology lab_cidr, and topology lab_cidr inside host ONYX_LAB_CIDR
    try:
        topo_net = ipaddress.IPv4Network(topology.lab_cidr, strict=False)
        host_net = ipaddress.IPv4Network(host_lab_cidr, strict=False)
        if not topo_net.subnet_of(host_net):
            issues.append(
                ValidationIssue(
                    rule_id="ADDRESS_OUTSIDE_LAB_CIDR",
                    level="error",
                    message=(
                        f"Topology lab_cidr '{topo_net}' is outside the configured host "
                        f"ONYX_LAB_CIDR '{host_net}'."
                    ),
                )
            )
    except ValueError:
        topo_net = None
        issues.append(
            ValidationIssue(
                rule_id="ADDRESS_OUTSIDE_LAB_CIDR",
                level="error",
                message=f"Topology lab_cidr '{topology.lab_cidr}' is not a valid IPv4 network.",
            )
        )

    pinned_ips: dict[str, list[str]] = defaultdict(list)
    if topo_net is not None:
        for node in topology.nodes:
            raw_addr = node.config.get("address")
            if not raw_addr or not isinstance(raw_addr, str):
                continue
            try:
                ip_obj = (
                    ipaddress.IPv4Interface(raw_addr).ip
                    if "/" in raw_addr
                    else ipaddress.IPv4Address(raw_addr)
                )
            except ValueError:
                issues.append(
                    ValidationIssue(
                        rule_id="ADDRESS_OUTSIDE_LAB_CIDR",
                        level="error",
                        message=f"Node '{node.name}' has invalid IPv4 address '{raw_addr}'.",
                        node_id=node.id,
                    )
                )
                continue
            if ip_obj not in topo_net or ip_obj in (topo_net.network_address, topo_net.broadcast_address):
                issues.append(
                    ValidationIssue(
                        rule_id="ADDRESS_OUTSIDE_LAB_CIDR",
                        level="error",
                        message=(
                            f"Node '{node.name}' address '{ip_obj}' is outside usable host range of "
                            f"topology lab slice '{topo_net}'."
                        ),
                        node_id=node.id,
                    )
                )
            else:
                pinned_ips[str(ip_obj)].append(node.id)

        for ip_str, dup_node_ids in pinned_ips.items():
            if len(dup_node_ids) > 1:
                for dup_id in dup_node_ids:
                    issues.append(
                        ValidationIssue(
                            rule_id="DUPLICATE_NODE_ADDRESS",
                            level="error",
                            message=f"Pinned IPv4 address '{ip_str}' is assigned to multiple nodes.",
                            node_id=dup_id,
                        )
                    )

    # 13. Bridge transport requires available binary (capability check)
    for node in tor_nodes:
        if node.kind == NodeKind.BRIDGE:
            transport = str(node.config.get("transport", "none"))
            ok, binary_hint = _transport_available(transport, capabilities)
            if not ok:
                issues.append(
                    ValidationIssue(
                        rule_id="BRIDGE_TRANSPORT_UNAVAILABLE",
                        level="error",
                        message=(
                            f"Bridge '{node.name}' requests transport '{transport}', "
                            f"but required binary ({binary_hint}) is unavailable on this host."
                        ),
                        node_id=node.id,
                    )
                )
        elif node.kind == NodeKind.TOR_CLIENT and bool(node.config.get("use_bridges", False)):
            transport = str(node.config.get("bridge_transport", "none"))
            ok, binary_hint = _transport_available(transport, capabilities)
            if not ok:
                issues.append(
                    ValidationIssue(
                        rule_id="BRIDGE_TRANSPORT_UNAVAILABLE",
                        level="error",
                        message=(
                            f"Client '{node.name}' requests bridge transport '{transport}', "
                            f"but required binary ({binary_hint}) is unavailable on this host."
                        ),
                        node_id=node.id,
                    )
                )

    # 14. Simulated node linked to a real node with a deployable link -> warning
    for link in topology.links:
        if link.kind not in ("lan", "wan"):
            continue
        ep_a = nodes_by_id.get(link.a)
        ep_b = nodes_by_id.get(link.b)
        if ep_a is None or ep_b is None:
            continue
        execs = {ep_a.execution, ep_b.execution}
        if Execution.SIMULATED in execs and execs != {Execution.SIMULATED}:
            issues.append(
                ValidationIssue(
                    rule_id="SIMULATED_NODE_DEPLOYABLE_LINK",
                    level="warning",
                    message=(
                        f"Deployable '{link.kind}' link '{link.id}' connects simulated node with real node "
                        f"('{ep_a.name}' <-> '{ep_b.name}'); link will be treated as logical only."
                    ),
                    link_id=link.id,
                )
            )

    error_count = sum(1 for item in issues if item.level == "error")
    warning_count = sum(1 for item in issues if item.level == "warning")

    return TopologyValidationReport(
        topology_id=topology.id,
        topology_version=topology.version,
        valid=error_count == 0,
        error_count=error_count,
        warning_count=warning_count,
        issues=issues,
        profile=profile,
        tor_process_count=len(tor_nodes),
        tor_process_limit=profile_limit,
    )
