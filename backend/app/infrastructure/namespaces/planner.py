"""Deterministic Linux namespace, bridge, veth, and IPv4 address planner (NETWORK_MODEL.md §3.1)."""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass

from app.core.errors import OnyxError
from app.network.topology import TopologyModel
from app.protocols.registry import Execution


@dataclass(frozen=True)
class NamespacedNodePlan:
    node_id: str
    node_name: str
    kind: str
    execution: str
    index: int
    ns_name: str
    veth_core: str
    veth_node: str
    ipv4_address: str
    ipv4_cidr: str


@dataclass(frozen=True)
class NamespacedDeploymentPlan:
    deployment_id: str
    dep_tag: str
    lab_cidr: str
    core_ns: str
    bridge_name: str
    nodes: dict[str, NamespacedNodePlan]


def _make_dep_tag(deployment_id: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]", "", deployment_id.lower())
    tag = cleaned[-6:] if len(cleaned) >= 6 else cleaned.ljust(6, "0")
    return tag


def plan_namespaced_deployment(
    deployment_id: str,
    topology: TopologyModel,
) -> NamespacedDeploymentPlan:
    """Plan namespaces, core bridge, veth names (<= 15 chars), and IPv4 addresses for a deployment."""
    dep_tag = _make_dep_tag(deployment_id)
    core_ns = f"onyx-{dep_tag}-core"
    bridge_name = f"oxbr{dep_tag}"

    net = ipaddress.IPv4Network(topology.lab_cidr, strict=False)
    prefix_len = net.prefixlen
    deployable = [
        n for n in topology.nodes if n.execution in (Execution.TOR_PROCESS, Execution.LAB_HOST)
    ]

    # Collect pinned addresses first
    used_ips: set[ipaddress.IPv4Address] = {
        net.network_address,
        net.broadcast_address,
    }
    # Reserve first host (.1) as bridge/gateway reference
    hosts = list(net.hosts())
    if hosts:
        used_ips.add(hosts[0])

    pinned: dict[str, ipaddress.IPv4Address] = {}
    for node in deployable:
        raw_addr = node.config.get("address")
        if isinstance(raw_addr, str) and raw_addr.strip():
            ip_obj = (
                ipaddress.IPv4Interface(raw_addr.strip()).ip
                if "/" in raw_addr
                else ipaddress.IPv4Address(raw_addr.strip())
            )
            if ip_obj not in net or ip_obj in (net.network_address, net.broadcast_address):
                raise OnyxError(
                    "ADDRESS_OUTSIDE_LAB_CIDR",
                    f"Node '{node.name}' pinned address '{ip_obj}' is outside '{net}'.",
                    http_status=422,
                )
            if ip_obj in used_ips:
                raise OnyxError(
                    "DUPLICATE_NODE_ADDRESS",
                    f"Pinned address '{ip_obj}' on node '{node.name}' conflicts with another node.",
                    http_status=422,
                )
            pinned[node.id] = ip_obj
            used_ips.add(ip_obj)

    # Auto-assign remaining nodes starting from .10 if available
    available_hosts = [h for h in hosts if h not in used_ips]
    preferred = [h for h in available_hosts if int(h) - int(net.network_address) >= 10]
    fallback = [h for h in available_hosts if int(h) - int(net.network_address) < 10]
    pool = iter(preferred + fallback)

    planned_nodes: dict[str, NamespacedNodePlan] = {}
    for idx, node in enumerate(deployable):
        assigned_ip: ipaddress.IPv4Address | None = pinned.get(node.id)
        if assigned_ip is None:
            try:
                assigned_ip = next(pool)
            except StopIteration as exc:
                raise OnyxError(
                    "LAB_SUBNET_EXHAUSTED",
                    f"Lab CIDR '{net}' does not have enough host addresses for {len(deployable)} nodes.",
                    http_status=422,
                ) from exc
            used_ips.add(assigned_ip)

        ns_name = f"onyx-{dep_tag}-n{idx:02d}"
        veth_core = f"ox{dep_tag}n{idx:02d}"  # 2 + 6 + 3 = 11 chars (<= 15)
        planned_nodes[node.id] = NamespacedNodePlan(
            node_id=node.id,
            node_name=node.name,
            kind=node.kind.value,
            execution=node.execution.value,
            index=idx,
            ns_name=ns_name,
            veth_core=veth_core,
            veth_node="eth0",
            ipv4_address=str(assigned_ip),
            ipv4_cidr=f"{assigned_ip}/{prefix_len}",
        )

    return NamespacedDeploymentPlan(
        deployment_id=deployment_id,
        dep_tag=dep_tag,
        lab_cidr=str(net),
        core_ns=core_ns,
        bridge_name=bridge_name,
        nodes=planned_nodes,
    )
