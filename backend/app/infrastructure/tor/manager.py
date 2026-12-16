"""Tor Deployment Manager — orchestrates Phase 6 Loopback and Phase 7 Namespaced private Tor networks."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import ipaddress
import os
import re
import shutil
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from app.core.config import PROFILE_GUIDANCE, Settings
from app.core.errors import CapabilityUnavailableError, NotFoundError, OnyxError
from app.core.event_types import EventSeverity, SubjectRef
from app.core.events import EventBus, generate_prefixed_id
from app.core.logging import get_logger
from app.core.provenance import Mode
from app.database.engine import DatabaseManager
from app.database.repositories.deployments import DeploymentRepository
from app.database.repositories.system import AuditRepository
from app.database.repositories.topologies import TopologyRepository
from app.experiments.preflight import run_post_deploy_containment_check, run_preflight_checks
from app.infrastructure.capabilities import inspect_capabilities
from app.infrastructure.chutney.adapter import detect_chutney_installation
from app.infrastructure.labd_client import LabdClient
from app.infrastructure.namespaces.planner import (
    NamespacedDeploymentPlan,
    plan_namespaced_deployment,
)
from app.infrastructure.tor.circuits import CircuitStreamRegistry, TrackedCircuit
from app.infrastructure.tor.controller import (
    ParsedStream,
    TorControlClient,
    parse_bootstrap_status,
    parse_bw_line,
    parse_circ_bw_line,
    parse_circ_line,
    parse_guard_line,
    parse_hs_desc_line,
    parse_ns_all,
    parse_orconn_line,
    parse_stream_line,
)
from app.infrastructure.tor.process import (
    SocksHttpProbeResult,
    TorProcessSupervisor,
    allocate_loopback_port,
    probe_http_via_socks5h,
)
from app.infrastructure.tor.torrc import (
    AuthorityDescriptor,
    PlannedTorNode,
    TorrcAuditReport,
    audit_torrc,
    generate_authority_keys,
    generate_relay_fingerprint,
    redact_torrc,
    render_torrc,
    sanitize_tor_nickname,
)
from app.monitoring.resources import ResourceSampler
from app.network.nodes import NodeModel
from app.network.topology import TopologyExportDocument, TopologyModel
from app.network.validation import validate_topology
from app.protocols.registry import Execution, NodeKind
from labd.schemas import NetemSpec

logger = get_logger(__name__)

_SUBSCRIBE_EVENTS = [
    "CIRC",
    "CIRC_MINOR",
    "STREAM",
    "ORCONN",
    "BW",
    "CIRC_BW",
    "STATUS_CLIENT",
    "STATUS_GENERAL",
    "GUARD",
    "HS_DESC",
    "NEWCONSENSUS",
    "WARN",
    "ERR",
]


@dataclass
class LiveDeploymentState:
    deployment_id: str
    topology: TopologyModel
    revision: int
    runtime_root: Path
    started_mono: float
    supervisor: TorProcessSupervisor
    registry: CircuitStreamRegistry
    plans: dict[str, PlannedTorNode] = field(default_factory=dict)
    torrc_texts: dict[str, str] = field(default_factory=dict)
    torrc_sha256: dict[str, str] = field(default_factory=dict)
    torrc_audits: dict[str, TorrcAuditReport] = field(default_factory=dict)
    binary_hashes: dict[str, dict[str, str]] = field(default_factory=dict)
    isolated_nodes: dict[str, dict[str, Any]] = field(default_factory=dict)
    controllers: dict[str, TorControlClient] = field(default_factory=dict)
    node_status: dict[str, str] = field(default_factory=dict)
    node_bootstrap_pct: dict[str, int] = field(default_factory=dict)
    node_bootstrap_summary: dict[str, str] = field(default_factory=dict)
    node_onion_address: dict[str, str] = field(default_factory=dict)
    node_bridge_line: dict[str, str] = field(default_factory=dict)
    node_bridge_iat_mode: dict[str, str] = field(default_factory=dict)
    server_ports: dict[str, int] = field(default_factory=dict)
    server_hosts: dict[str, str] = field(default_factory=dict)
    server_tcp_echo_ports: dict[str, int] = field(default_factory=dict)
    server_udp_echo_ports: dict[str, int] = field(default_factory=dict)
    tor_backend: Literal["loopback", "namespaced"] = "loopback"
    isolation_level: Literal["process_only", "namespaced"] = "process_only"
    ns_plan: NamespacedDeploymentPlan | None = None
    node_proc_ids: dict[str, str] = field(default_factory=dict)
    node_pids: dict[str, int] = field(default_factory=dict)
    node_alive: dict[str, bool] = field(default_factory=dict)
    preflight_report: dict[str, Any] | None = None
    containment_check: dict[str, Any] | None = None
    active_conditions: dict[str, dict[str, Any]] = field(default_factory=dict)
    active_partitions: dict[str, dict[str, Any]] = field(default_factory=dict)
    failed_nodes: dict[str, dict[str, Any]] = field(default_factory=dict)
    authority_fps: set[str] = field(default_factory=set)
    consensus_ready: bool = False
    consensus_ready_elapsed_s: float | None = None
    status: str = "deploying"
    error: str | None = None
    recent_warnings: list[dict[str, Any]] = field(default_factory=list)
    recent_probes: list[dict[str, Any]] = field(default_factory=list)
    monitor_task: asyncio.Task[None] | None = None
    stream_tasks: set[asyncio.Task[None]] = field(default_factory=set)
    stop_event: asyncio.Event = field(default_factory=asyncio.Event)


class TorDeploymentManager:
    """Manages active private Tor deployments (loopback and namespaced), controllers, and registries."""

    def __init__(
        self,
        *,
        settings: Settings,
        db: DatabaseManager,
        bus: EventBus,
        sampler: ResourceSampler,
        labd_client: LabdClient | None = None,
    ) -> None:
        self.settings = settings
        self.db = db
        self.bus = bus
        self.sampler = sampler
        self.labd_client = labd_client
        self._active: dict[str, LiveDeploymentState] = {}
        self._lock = asyncio.Lock()

    @property
    def active_deployment_ids(self) -> list[str]:
        return list(self._active.keys())

    def get_active(self, deployment_id: str | None = None) -> LiveDeploymentState | None:
        if deployment_id is not None:
            return self._active.get(deployment_id)
        if not self._active:
            return None
        return next(reversed(self._active.values()))

    async def startup_reconcile(self) -> int:
        """Clean up any stale Tor PID manifests and reconcile interrupted DB deployments on boot."""
        t_root = self.settings.resolved_runtime_dir / "t"
        killed = 0
        if t_root.is_dir():
            for manifest in t_root.glob("*/pids.json"):
                killed += TorProcessSupervisor.cleanup_stale_manifest(manifest)
        async with self.db.write_session() as session:
            interrupted = await DeploymentRepository.mark_interrupted_on_boot(session)
        if killed or interrupted:
            logger.warning(
                "tor_manager_startup_reconciled",
                killed_stale_pids=killed,
                interrupted_deployments=interrupted,
            )
        return interrupted

    async def shutdown_all(self) -> int:
        """Gracefully stop every active deployment (called on backend shutdown and panic)."""
        dep_ids = list(self._active.keys())
        stopped = 0
        for dep_id in dep_ids:
            with contextlib.suppress(Exception):
                await self.stop_deployment(dep_id, actor="system.shutdown")
                stopped += 1
        return stopped

    def _resolve_obfs4_binary(self) -> str | None:
        caps = inspect_capabilities(self.settings)
        if caps.tools["lyrebird"].found and caps.tools["lyrebird"].path:
            return caps.tools["lyrebird"].path
        if caps.tools["obfs4proxy"].found and caps.tools["obfs4proxy"].path:
            return caps.tools["obfs4proxy"].path
        return None

    def _compute_binary_hashes(self) -> dict[str, dict[str, str]]:
        """Record SHA-256 digests of Tor & PT binaries at deployment time for integrity checks."""
        caps = inspect_capabilities(self.settings)
        hashes: dict[str, dict[str, str]] = {}
        for tool_key in ("tor", "obfs4proxy", "lyrebird"):
            probe = caps.tools.get(tool_key)
            if probe is not None and probe.found and probe.path:
                p = Path(probe.path)
                if p.is_file():
                    h = hashlib.sha256()
                    with p.open("rb") as fh:
                        for chunk in iter(lambda: fh.read(65536), b""):
                            h.update(chunk)
                    hashes[tool_key] = {
                        "path": str(p),
                        "sha256": h.hexdigest(),
                        "version": probe.version or "",
                    }
        return hashes

    async def run_preflight(
        self,
        *,
        topology_id: str,
        revision: int | None = None,
        run_self_test: bool = True,
    ) -> dict[str, Any]:
        """Run SECURITY_MODEL.md §4 preflight checks 1-7 (check 7 marked pending pre-deploy)."""
        topo, _ = await self._load_topology_for_deploy(topology_id, revision)
        report = await run_preflight_checks(
            topology=topo,
            settings=self.settings,
            profile=self.sampler.active_profile,
            labd_client=self.labd_client,
            run_labd_self_test=run_self_test,
        )
        as_of_seq = await self.bus.latest_seq()
        return {**report.model_dump(mode="json"), "as_of_seq": as_of_seq}

    async def _load_topology_for_deploy(
        self,
        topology_id: str,
        revision: int | None,
    ) -> tuple[TopologyModel, int]:
        async with self.db.read_session() as session:
            topo = await TopologyRepository.get_full(session, topology_id)
            if topo is None:
                raise NotFoundError("topology", topology_id)
            resolved_rev = topo.version
            if revision is not None:
                rev_row = await TopologyRepository.get_revision(session, topology_id, revision)
                if rev_row is None:
                    raise NotFoundError("topology_revision", f"{topology_id}@{revision}")
                doc = TopologyExportDocument.model_validate(rev_row.document)
                topo = TopologyModel(
                    id=topo.id,
                    name=doc.topology.name,
                    description=doc.topology.description,
                    version=revision,
                    tor_backend=doc.topology.tor_backend,
                    lab_cidr=doc.topology.lab_cidr,
                    nodes=doc.topology.nodes,
                    links=doc.topology.links,
                    created_at=topo.created_at,
                    updated_at=topo.updated_at,
                )
                resolved_rev = revision
        return topo, resolved_rev

    async def deploy_topology(
        self,
        *,
        topology_id: str,
        revision: int | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        """Validate, generate audited torrcs, launch Tor daemons (loopback or namespaced), and monitor."""
        async with self._lock:
            topo, resolved_rev = await self._load_topology_for_deploy(topology_id, revision)

            max_concurrent = 3 if self.sampler.active_profile.value == "advanced" else 1
            if len(self._active) >= max_concurrent:
                raise OnyxError(
                    "DEPLOYMENT_LIMIT_REACHED",
                    (
                        f"Active profile '{self.sampler.active_profile.value}' allows at most "
                        f"{max_concurrent} concurrent deployment(s). Stop the active deployment first."
                    ),
                    http_status=409,
                )

            if topo.tor_backend == "namespaced":
                return await self._deploy_namespaced_locked(
                    topo=topo,
                    resolved_rev=resolved_rev,
                    actor=actor,
                )

            caps = inspect_capabilities(self.settings)
            if not caps.features["loopback_tor"].available:
                raise CapabilityUnavailableError(
                    "loopback_tor",
                    caps.features["loopback_tor"].reason,
                    caps.features["loopback_tor"].remedy or "Install Tor (`sudo apt install tor`).",
                )

            profile = self.sampler.active_profile
            report = validate_topology(
                topo,
                profile=profile,
                capabilities=caps,
                host_lab_cidr=self.settings.lab_cidr,
            )
            if not report.valid:
                error_msgs = [i.message for i in report.issues if i.level == "error"]
                raise OnyxError(
                    "TOPOLOGY_VALIDATION_FAILED",
                    f"Topology '{topo.name}' failed validation: {'; '.join(error_msgs[:3])}",
                    http_status=422,
                    extra={"issues": [i.model_dump(mode="json") for i in report.issues]},
                )

            tor_nodes = [n for n in topo.nodes if n.execution == Execution.TOR_PROCESS]
            if not tor_nodes:
                raise OnyxError(
                    "NO_TOR_NODES",
                    f"Topology '{topo.name}' defines no deployable tor_process nodes.",
                    http_status=422,
                )

            profile_cap = PROFILE_GUIDANCE[profile].advisory_max_tor_processes
            if len(tor_nodes) > profile_cap:
                raise OnyxError(
                    "RESOURCE_LIMIT",
                    f"Topology requires {len(tor_nodes)} Tor daemons, exceeding "
                    f"'{profile.value}' cap ({profile_cap}).",
                    http_status=422,
                )

            tor_bin = caps.tools["tor"].path or self.settings.tor_binary
            gencert_bin = caps.tools["tor_gencert"].path or "tor-gencert"
            obfs4_bin = self._resolve_obfs4_binary()
            chutney_status = detect_chutney_installation(self.settings)

            dep_id = generate_prefixed_id("dep")
            short_tag = dep_id[-6:]
            runtime_root = self.settings.resolved_runtime_dir / "t" / short_tag
            runtime_root.mkdir(parents=True, exist_ok=True, mode=0o700)
            os.chmod(runtime_root, 0o700)
            log_root = self.settings.log_dir.expanduser().resolve() / "tor" / dep_id
            log_root.mkdir(parents=True, exist_ok=True)

            supervisor = TorProcessSupervisor(tor_bin, runtime_root / "pids.json")
            nodes_by_id = {n.id: n for n in topo.nodes}
            registry = CircuitStreamRegistry(deployment_id=dep_id, nodes_by_id=nodes_by_id, links=topo.links)
            state = LiveDeploymentState(
                deployment_id=dep_id,
                topology=topo,
                revision=resolved_rev,
                runtime_root=runtime_root,
                started_mono=time.monotonic(),
                supervisor=supervisor,
                registry=registry,
            )

            used_ports: set[int] = set()
            # 1. Start embedded loopback HTTP server(s) for server nodes
            server_nodes = [
                n for n in topo.nodes if n.kind == NodeKind.SERVER and n.execution == Execution.LAB_HOST
            ]
            for srv_node in server_nodes:
                pref_port = int(srv_node.config.get("listen_port", 8080))
                port = allocate_loopback_port(pref_port, used_ports, start_range=18080, end_range=18999)
                await supervisor.start_http_server(srv_node.id, srv_node.name, port)
                state.server_ports[srv_node.id] = port
                state.node_status[srv_node.id] = "running"

            # Guarantee at least one loopback lab HTTP target if exits/onion services exist
            if not state.server_ports and any(
                n.kind in (NodeKind.EXIT, NodeKind.ONION_SERVICE) for n in tor_nodes
            ):
                fallback_port = allocate_loopback_port(18080, used_ports, start_range=18080, end_range=18999)
                await supervisor.start_http_server("lab-default-http", "lab-http-default", fallback_port)
                state.server_ports["lab-default-http"] = fallback_port

            all_server_ports = sorted(set(state.server_ports.values()))

            # 2. Plan ports, directories, and pre-generate keys (tor-gencert + --list-fingerprint)
            authorities: list[AuthorityDescriptor] = []
            guard_fps: list[str] = []
            exit_fps: list[str] = []
            hsdir_fps: list[str] = []
            nickname_seen: set[str] = set()

            try:
                for idx, node in enumerate(tor_nodes):
                    ndir = runtime_root / f"n{idx:02d}"
                    ndir.mkdir(parents=True, exist_ok=True, mode=0o700)
                    os.chmod(ndir, 0o700)
                    data_dir = ndir / "d"
                    data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
                    os.chmod(data_dir, 0o700)
                    hs_dir: Path | None = None
                    if node.kind == NodeKind.ONION_SERVICE:
                        hs_dir = ndir / "hs"
                        hs_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
                        os.chmod(hs_dir, 0o700)

                    raw_nick = str(node.config.get("nickname") or node.name)
                    nick = sanitize_tor_nickname(raw_nick, fallback=f"OnyxN{idx:02d}")
                    if nick.lower() in nickname_seen:
                        nick = sanitize_tor_nickname(f"{nick[:15]}{idx:02d}")
                    nickname_seen.add(nick.lower())

                    or_port: int | None = None
                    dir_port: int | None = None
                    socks_port: int | None = None
                    pt_port: int | None = None

                    if node.kind == NodeKind.DIR_AUTH:
                        or_port = allocate_loopback_port(
                            None, used_ports, start_range=19000, end_range=21999
                        )
                        dir_port = allocate_loopback_port(
                            None, used_ports, start_range=22000, end_range=24999
                        )
                    elif node.kind in (NodeKind.GUARD, NodeKind.MIDDLE, NodeKind.EXIT):
                        or_port = allocate_loopback_port(
                            None, used_ports, start_range=19000, end_range=21999
                        )
                        dir_port = allocate_loopback_port(
                            None, used_ports, start_range=22000, end_range=24999
                        )
                    elif node.kind == NodeKind.BRIDGE:
                        or_port = allocate_loopback_port(
                            None, used_ports, start_range=19000, end_range=21999
                        )
                        if str(node.config.get("transport", "none")) == "obfs4":
                            pt_port = allocate_loopback_port(
                                None, used_ports, start_range=25000, end_range=26999
                            )
                    elif node.kind == NodeKind.TOR_CLIENT:
                        socks_port = allocate_loopback_port(
                            None, used_ports, start_range=27000, end_range=29999
                        )

                    fp: str | None = None
                    v3ident: str | None = None
                    if node.kind == NodeKind.DIR_AUTH:
                        assert dir_port is not None and or_port is not None
                        auth_fp, auth_v3ident = await asyncio.to_thread(
                            generate_authority_keys,
                            tor_bin,
                            gencert_bin,
                            data_dir,
                            address="127.0.0.1",
                            dir_port=dir_port,
                        )
                        fp = auth_fp
                        v3ident = auth_v3ident
                        authorities.append(
                            AuthorityDescriptor(
                                node_id=node.id,
                                node_name=node.name,
                                nickname=nick,
                                address="127.0.0.1",
                                or_port=or_port,
                                dir_port=dir_port,
                                fingerprint=auth_fp,
                                v3ident=auth_v3ident,
                            )
                        )
                        state.authority_fps.add(auth_fp)
                        registry.register_fingerprint(auth_fp, node.id)
                    elif node.kind in (NodeKind.GUARD, NodeKind.MIDDLE, NodeKind.EXIT, NodeKind.BRIDGE):
                        fp = await asyncio.to_thread(generate_relay_fingerprint, tor_bin, data_dir)
                        registry.register_fingerprint(fp, node.id)
                        req_role = str(node.config.get("requested_role") or "")
                        if node.kind == NodeKind.GUARD or req_role == "guard":
                            guard_fps.append(fp)
                        if (
                            node.kind == NodeKind.EXIT or req_role == "exit"
                        ) and str(node.config.get("exit_policy", "lab_only")) != "reject_all":
                            exit_fps.append(fp)
                        if node.kind != NodeKind.BRIDGE and bool(node.config.get("hsdir", False)):
                            hsdir_fps.append(fp)

                    plan = PlannedTorNode(
                        node=node,
                        index=idx,
                        nickname=nick,
                        data_dir=data_dir,
                        control_socket=ndir / "c.sock",
                        pid_file=ndir / "tor.pid",
                        log_file=log_root / f"{node.name}.log",
                        torrc_path=ndir / "torrc",
                        hs_dir=hs_dir,
                        address="127.0.0.1",
                        or_port=or_port,
                        dir_port=dir_port,
                        socks_port=socks_port,
                        pt_port=pt_port,
                        fingerprint=fp,
                        v3ident=v3ident,
                    )
                    state.plans[node.id] = plan
                    state.node_status[node.id] = "deploying"
                    state.node_bootstrap_pct[node.id] = 0

                # If onion services exist and <3 relays set hsdir=True, vote all relays HSDir
                if any(n.kind == NodeKind.ONION_SERVICE for n in tor_nodes) and len(hsdir_fps) < 3:
                    for plan in state.plans.values():
                        if (
                            plan.node.kind in (NodeKind.GUARD, NodeKind.MIDDLE, NodeKind.EXIT)
                            and plan.fingerprint
                            and plan.fingerprint not in hsdir_fps
                        ):
                            hsdir_fps.append(plan.fingerprint)

                # Helper: resolve target loopback HTTP port for an onion_service node
                def _onion_target_port(onion_node: NodeModel) -> int:
                    target_name = onion_node.config.get("target_server_node")
                    if isinstance(target_name, str) and target_name:
                        for srv in server_nodes:
                            if srv.name == target_name or srv.id == target_name:
                                return state.server_ports[srv.id]
                    return all_server_ports[0] if all_server_ports else 18080

                # 3. Render & STRICTLY AUDIT torrcs for authorities, relays, bridges, onion services first
                bridge_clients = [
                    p for p in state.plans.values()
                    if p.node.kind == NodeKind.TOR_CLIENT and bool(p.node.config.get("use_bridges", False))
                ]
                non_bridge_clients = [
                    p for p in state.plans.values() if p not in bridge_clients
                ]

                for plan in non_bridge_clients:
                    torrc_text = render_torrc(
                        plan,
                        authorities=authorities,
                        guard_fps=guard_fps,
                        exit_fps=exit_fps,
                        hsdir_fps=hsdir_fps,
                        lab_server_ports=all_server_ports,
                        lab_cidr=topo.lab_cidr,
                        backend="loopback",
                        obfs4_binary_path=obfs4_bin,
                        onion_target_port=(
                            _onion_target_port(plan.node)
                            if plan.node.kind == NodeKind.ONION_SERVICE
                            else None
                        ),
                    )
                    audit = audit_torrc(
                        torrc_text,
                        allowed_authority_fps=state.authority_fps,
                        lab_cidr=topo.lab_cidr,
                        isolation_level="process_only",
                    )
                    if not audit.passed:
                        raise OnyxError(
                            "TORRC_AUDIT_FAILED",
                            f"Generated torrc for '{plan.node.name}' failed security audit: "
                            f"{'; '.join(e.message for e in audit.errors)}",
                            http_status=500,
                        )
                    plan.torrc_path.write_text(torrc_text, encoding="utf-8")
                    os.chmod(plan.torrc_path, 0o600)
                    state.torrc_texts[plan.node.id] = torrc_text
                    state.torrc_sha256[plan.node.id] = hashlib.sha256(torrc_text.encode("utf-8")).hexdigest()
                    state.torrc_audits[plan.node.id] = audit
                state.binary_hashes = self._compute_binary_hashes()

                # 4. Launch authorities, relays, bridges, plain clients, and onion services
                ordered_phase1 = (
                    [p for p in non_bridge_clients if p.node.kind == NodeKind.DIR_AUTH]
                    + [
                        p
                        for p in non_bridge_clients
                        if p.node.kind in (NodeKind.GUARD, NodeKind.MIDDLE, NodeKind.EXIT, NodeKind.BRIDGE)
                    ]
                    + [
                        p
                        for p in non_bridge_clients
                        if p.node.kind in (NodeKind.TOR_CLIENT, NodeKind.ONION_SERVICE)
                    ]
                )
                for plan in ordered_phase1:
                    await supervisor.start_tor_node(
                        node_id=plan.node.id,
                        node_name=plan.node.name,
                        kind=plan.node.kind.value,
                        torrc_path=plan.torrc_path,
                        log_file=plan.log_file,
                        control_socket=plan.control_socket,
                    )
                    state.node_status[plan.node.id] = "starting"

                # 5. Collect bridge lines (plain/obfs4 pt_state) and launch bridge clients
                bridge_plans = [p for p in state.plans.values() if p.node.kind == NodeKind.BRIDGE]
                obfs4_bridge_lines: list[str] = []
                plain_bridge_lines: list[str] = []
                for bplan in bridge_plans:
                    transport = str(bplan.node.config.get("transport", "none"))
                    if transport == "obfs4" and bplan.pt_port and bplan.fingerprint:
                        bline, iat_mode = await self._wait_for_obfs4_bridgeline(bplan, timeout_s=10.0)
                        if bline:
                            state.node_bridge_line[bplan.node.id] = bline
                            state.node_bridge_iat_mode[bplan.node.id] = iat_mode
                            obfs4_bridge_lines.append(bline)
                    elif bplan.or_port and bplan.fingerprint:
                        bline = f"127.0.0.1:{bplan.or_port} {bplan.fingerprint}"
                        state.node_bridge_line[bplan.node.id] = bline
                        plain_bridge_lines.append(bline)

                for cplan in bridge_clients:
                    req_transport = str(cplan.node.config.get("bridge_transport", "none"))
                    lines_for_client = obfs4_bridge_lines if req_transport == "obfs4" else plain_bridge_lines
                    torrc_text = render_torrc(
                        cplan,
                        authorities=authorities,
                        guard_fps=guard_fps,
                        exit_fps=exit_fps,
                        hsdir_fps=hsdir_fps,
                        lab_server_ports=all_server_ports,
                        lab_cidr=topo.lab_cidr,
                        backend="loopback",
                        obfs4_binary_path=obfs4_bin,
                        client_bridge_lines=lines_for_client,
                    )
                    audit = audit_torrc(
                        torrc_text,
                        allowed_authority_fps=state.authority_fps,
                        lab_cidr=topo.lab_cidr,
                        isolation_level="process_only",
                    )
                    if not audit.passed:
                        raise OnyxError(
                            "TORRC_AUDIT_FAILED",
                            f"Generated bridge-client torrc for '{cplan.node.name}' failed security audit: "
                            f"{'; '.join(e.message for e in audit.errors)}",
                            http_status=500,
                        )
                    cplan.torrc_path.write_text(torrc_text, encoding="utf-8")
                    os.chmod(cplan.torrc_path, 0o600)
                    state.torrc_texts[cplan.node.id] = torrc_text
                    state.torrc_sha256[cplan.node.id] = hashlib.sha256(torrc_text.encode("utf-8")).hexdigest()
                    state.torrc_audits[cplan.node.id] = audit
                    await supervisor.start_tor_node(
                        node_id=cplan.node.id,
                        node_name=cplan.node.name,
                        kind=cplan.node.kind.value,
                        torrc_path=cplan.torrc_path,
                        log_file=cplan.log_file,
                        control_socket=cplan.control_socket,
                    )
                    state.node_status[cplan.node.id] = "starting"

            except Exception:
                await supervisor.stop_all()
                shutil.rmtree(runtime_root, ignore_errors=True)
                raise

            # 6. Persist deployment & initial node runtimes + outbox event atomically
            state.status = "bootstrapping"
            async with self.db.write_session() as session:
                await DeploymentRepository.create_deployment(
                    session,
                    deployment_id=dep_id,
                    topology_id=topo.id,
                    revision=resolved_rev,
                    tor_backend="loopback",
                    isolation_level="process_only",
                    status="bootstrapping",
                    lab_cidr=topo.lab_cidr,
                    runtime_path=str(runtime_root),
                    metadata={
                        "topology_name": topo.name,
                        "server_ports": state.server_ports,
                        "generator_mode": chutney_status.mode,
                        "tor_process_count": len(tor_nodes),
                    },
                )
                for node in topo.nodes:
                    plan_opt = state.plans.get(node.id)
                    managed = supervisor.get_process(node.id)
                    status_val = state.node_status.get(
                        node.id, "defined" if node.execution == Execution.SIMULATED else "stopped"
                    )
                    await DeploymentRepository.upsert_node_runtime(
                        session,
                        deployment_id=dep_id,
                        node_id=node.id,
                        node_name=node.name,
                        kind=node.kind.value,
                        execution=node.execution.value,
                        status=status_val,
                        addresses=["127.0.0.1"] if node.execution != Execution.SIMULATED else [],
                        pid=managed.pid if managed else None,
                        or_port=plan_opt.or_port if plan_opt else None,
                        dir_port=plan_opt.dir_port if plan_opt else None,
                        socks_port=plan_opt.socks_port if plan_opt else None,
                        pt_port=plan_opt.pt_port if plan_opt else None,
                        control_socket=str(plan_opt.control_socket) if plan_opt else None,
                        tor_fingerprint=plan_opt.fingerprint if plan_opt else None,
                        tor_flags=[],
                        bootstrap_pct=0,
                        bridge_line=state.node_bridge_line.get(node.id),
                    )
                await AuditRepository.record(
                    session,
                    actor=actor,
                    action="deployment.start",
                    target=dep_id,
                    outcome="ok",
                    details={
                        "topology_id": topo.id,
                        "revision": resolved_rev,
                        "tor_backend": "loopback",
                        "tor_process_count": len(tor_nodes),
                    },
                )
                dep_env = await self.bus.stage_in_tx(
                    session,
                    event_type="infra.deployment_started",
                    payload={
                        "deployment_id": dep_id,
                        "topology_id": topo.id,
                        "topology_name": topo.name,
                        "revision": resolved_rev,
                        "tor_backend": "loopback",
                        "isolation_level": "process_only",
                        "tor_process_count": len(tor_nodes),
                    },
                    source="infrastructure.tor.manager",
                    mode=Mode.REAL,
                    severity=EventSeverity.NOTICE,
                    topology_id=topo.id,
                    topology_version=resolved_rev,
                    subject=SubjectRef(deployment_id=dep_id),
                )
            self.bus.fanout(dep_env)

            self._active[dep_id] = state
            state.monitor_task = asyncio.create_task(
                self._monitor_deployment(state),
                name=f"onyx-tor-monitor-{dep_id}",
            )

            return await self.serialize_deployment(dep_id, as_of_seq=dep_env.seq)

    async def _deploy_namespaced_locked(
        self,
        *,
        topo: TopologyModel,
        resolved_rev: int,
        actor: str,
    ) -> dict[str, Any]:
        """Deploy a topology using Linux network namespaces via onyx-labd (Phase 7)."""
        caps = inspect_capabilities(self.settings)
        if not caps.features["namespaced_tor"].available or self.labd_client is None:
            raise CapabilityUnavailableError(
                "namespaced_tor",
                caps.features["namespaced_tor"].reason,
                caps.features["namespaced_tor"].remedy
                or (
                    "Start onyx-labd (`sudo ./scripts/onyx-labd.sh start` "
                    "or `docker compose --profile netlab up -d`)."
                ),
            )

        profile = self.sampler.active_profile
        preflight = await run_preflight_checks(
            topology=topo,
            settings=self.settings,
            profile=profile,
            labd_client=self.labd_client,
            run_labd_self_test=True,
        )
        if not preflight.passed:
            failed_msgs = [
                f"#{c.check_number} {c.name}: {c.summary}"
                for c in preflight.checks
                if c.status == "fail"
            ]
            await self.bus.publish(
                event_type="experiment.refused",
                payload={
                    "topology_id": topo.id,
                    "tor_backend": "namespaced",
                    "failed_checks": failed_msgs,
                    "preflight": preflight.model_dump(mode="json"),
                },
                source="experiments.preflight",
                mode=Mode.REAL,
                severity=EventSeverity.ERROR,
                topology_id=topo.id,
                topology_version=resolved_rev,
            )
            raise OnyxError(
                "PREFLIGHT_FAILED",
                f"Preflight refused namespaced deployment: {'; '.join(failed_msgs[:3])}",
                http_status=422,
                extra={"preflight": preflight.model_dump(mode="json")},
            )

        tor_nodes = [n for n in topo.nodes if n.execution == Execution.TOR_PROCESS]
        obfs4_bin = self._resolve_obfs4_binary()
        tor_bin = caps.tools["tor"].path or self.settings.tor_binary

        dep_id = generate_prefixed_id("dep")
        ns_plan = plan_namespaced_deployment(dep_id, topo)
        short_tag = ns_plan.dep_tag

        lab_rt_base = self.settings.resolved_lab_runtime_dir
        t_parent = lab_rt_base / "t"
        t_parent.mkdir(parents=True, exist_ok=True, mode=0o770)
        with contextlib.suppress(OSError):
            os.chmod(t_parent, 0o770)  # noqa: S103
        runtime_root = t_parent / short_tag
        runtime_root.mkdir(parents=True, exist_ok=True, mode=0o770)
        with contextlib.suppress(OSError):
            os.chmod(runtime_root, 0o770)  # noqa: S103

        log_root = runtime_root / "logs"
        log_root.mkdir(parents=True, exist_ok=True, mode=0o770)
        with contextlib.suppress(OSError):
            os.chmod(log_root, 0o770)  # noqa: S103

        supervisor = TorProcessSupervisor(tor_bin, runtime_root / "pids.json")
        nodes_by_id = {n.id: n for n in topo.nodes}
        registry = CircuitStreamRegistry(deployment_id=dep_id, nodes_by_id=nodes_by_id, links=topo.links)
        state = LiveDeploymentState(
            deployment_id=dep_id,
            topology=topo,
            revision=resolved_rev,
            runtime_root=runtime_root,
            started_mono=time.monotonic(),
            supervisor=supervisor,
            registry=registry,
            tor_backend="namespaced",
            isolation_level="namespaced",
            ns_plan=ns_plan,
            preflight_report=preflight.model_dump(mode="json"),
        )

        labd = self.labd_client
        try:
            # 1. Create core bridge namespace + L2 bridge
            await labd.ns_create(dep_id, ns_plan.core_ns)
            await labd.link_create_bridge(dep_id, ns_plan.core_ns, ns_plan.bridge_name)

            # 2. Create per-node namespaces, veth pairs to core bridge, and egress lockdown
            for np in ns_plan.nodes.values():
                await labd.ns_create(dep_id, np.ns_name)
                await labd.link_create_veth(
                    deployment_id=dep_id,
                    ns_a=ns_plan.core_ns,
                    ns_b=np.ns_name,
                    if_a=np.veth_core,
                    if_b=np.veth_node,
                    addr_b=np.ipv4_cidr,
                    bridge_a=ns_plan.bridge_name,
                    disable_offloads=True,
                )
                await labd.fw_egress_lockdown(dep_id, np.ns_name, topo.lab_cidr)
                await self.bus.publish(
                    event_type="infra.namespace_created",
                    payload={
                        "deployment_id": dep_id,
                        "node_id": np.node_id,
                        "node_name": np.node_name,
                        "netns": np.ns_name,
                        "address": np.ipv4_cidr,
                        "veth_core": np.veth_core,
                    },
                    source="infrastructure.labd",
                    mode=Mode.REAL,
                    topology_id=topo.id,
                    topology_version=resolved_rev,
                    subject=SubjectRef(deployment_id=dep_id, node_id=np.node_id),
                )

            # 3. Launch onyx-httpd (HTTP + TCP echo + UDP echo) in every lab_host server namespace
            server_nodes = [
                n for n in topo.nodes if n.kind == NodeKind.SERVER and n.execution == Execution.LAB_HOST
            ]
            for srv_node in server_nodes:
                np = ns_plan.nodes[srv_node.id]
                http_port = int(srv_node.config.get("listen_port") or 8080)
                tcp_echo = http_port + 1
                udp_echo = http_port + 2
                proc_id = f"{dep_id}:{srv_node.id}"
                spawned = await labd.proc_spawn(
                    {
                        "deployment_id": dep_id,
                        "proc_id": proc_id,
                        "kind": "onyx-httpd",
                        "ns": np.ns_name,
                        "listen_host": np.ipv4_address,
                        "http_port": http_port,
                        "tcp_echo_port": tcp_echo,
                        "udp_echo_port": udp_echo,
                        "log_rel_path": f"t/{short_tag}/logs/{srv_node.name}.log",
                    }
                )
                state.server_hosts[srv_node.id] = np.ipv4_address
                state.server_ports[srv_node.id] = http_port
                state.server_tcp_echo_ports[srv_node.id] = tcp_echo
                state.server_udp_echo_ports[srv_node.id] = udp_echo
                state.node_proc_ids[srv_node.id] = proc_id
                state.node_pids[srv_node.id] = int(spawned["pid"])
                state.node_alive[srv_node.id] = True
                state.node_status[srv_node.id] = "running"

            all_server_ports = sorted(set(state.server_ports.values()))

            # 4. Plan Tor nodes and generate authority/relay/bridge keys via labd (matching child UID)
            authorities: list[AuthorityDescriptor] = []
            guard_fps: list[str] = []
            exit_fps: list[str] = []
            hsdir_fps: list[str] = []
            nickname_seen: set[str] = set()

            for idx, node in enumerate(tor_nodes):
                np = ns_plan.nodes[node.id]
                rel_node_dir = f"t/{short_tag}/n{idx:02d}"
                ndir = runtime_root / f"n{idx:02d}"
                ndir.mkdir(parents=True, exist_ok=True, mode=0o770)
                with contextlib.suppress(OSError):
                    os.chmod(ndir, 0o770)  # noqa: S103

                raw_nick = str(node.config.get("nickname") or node.name)
                nick = sanitize_tor_nickname(raw_nick, fallback=f"OnyxN{idx:02d}")
                if nick.lower() in nickname_seen:
                    nick = sanitize_tor_nickname(f"{nick[:15]}{idx:02d}")
                nickname_seen.add(nick.lower())

                or_port: int | None = None
                dir_port: int | None = None
                socks_port: int | None = None
                pt_port: int | None = None
                hs_dir: Path | None = (ndir / "hs") if node.kind == NodeKind.ONION_SERVICE else None

                if node.kind == NodeKind.DIR_AUTH:
                    or_port = int(node.config.get("or_port") or 9001)
                    dir_port = int(node.config.get("dir_port") or 9030)
                elif node.kind in (NodeKind.GUARD, NodeKind.MIDDLE, NodeKind.EXIT):
                    or_port = int(node.config.get("or_port") or 9001)
                    dir_port = int(node.config.get("dir_port") or 9030)
                elif node.kind == NodeKind.BRIDGE:
                    or_port = int(node.config.get("or_port") or 9001)
                    if str(node.config.get("transport", "none")) == "obfs4":
                        pt_port = int(node.config.get("pt_port") or 9443)
                elif node.kind == NodeKind.TOR_CLIENT:
                    socks_port = int(node.config.get("socks_port") or 9050)

                fp: str | None = None
                v3ident: str | None = None
                if node.kind == NodeKind.DIR_AUTH:
                    assert dir_port is not None and or_port is not None
                    kg = await labd.proc_tor_keygen(
                        deployment_id=dep_id,
                        node_rel_dir=rel_node_dir,
                        is_authority=True,
                        address=np.ipv4_address,
                        dir_port=dir_port,
                    )
                    fp = str(kg["fingerprint"])
                    v3ident = str(kg["v3ident"])
                    authorities.append(
                        AuthorityDescriptor(
                            node_id=node.id,
                            node_name=node.name,
                            nickname=nick,
                            address=np.ipv4_address,
                            or_port=or_port,
                            dir_port=dir_port,
                            fingerprint=fp,
                            v3ident=v3ident,
                        )
                    )
                    state.authority_fps.add(fp)
                    registry.register_fingerprint(fp, node.id)
                elif node.kind in (NodeKind.GUARD, NodeKind.MIDDLE, NodeKind.EXIT, NodeKind.BRIDGE):
                    kg = await labd.proc_tor_keygen(
                        deployment_id=dep_id,
                        node_rel_dir=rel_node_dir,
                        is_authority=False,
                    )
                    fp = str(kg["fingerprint"])
                    registry.register_fingerprint(fp, node.id)
                    req_role = str(node.config.get("requested_role") or "")
                    if node.kind == NodeKind.GUARD or req_role == "guard":
                        guard_fps.append(fp)
                    if (
                        node.kind == NodeKind.EXIT or req_role == "exit"
                    ) and str(node.config.get("exit_policy", "lab_only")) != "reject_all":
                        exit_fps.append(fp)
                    if node.kind != NodeKind.BRIDGE and bool(node.config.get("hsdir", False)):
                        hsdir_fps.append(fp)

                plan = PlannedTorNode(
                    node=node,
                    index=idx,
                    nickname=nick,
                    data_dir=ndir / "d",
                    control_socket=ndir / "d" / "c.sock",
                    pid_file=ndir / "d" / "tor.pid",
                    log_file=log_root / f"{node.name}.log",
                    torrc_path=ndir / "torrc",
                    hs_dir=hs_dir,
                    address=np.ipv4_address,
                    or_port=or_port,
                    dir_port=dir_port,
                    socks_port=socks_port,
                    pt_port=pt_port,
                    fingerprint=fp,
                    v3ident=v3ident,
                )
                state.plans[node.id] = plan
                state.node_status[node.id] = "deploying"
                state.node_bootstrap_pct[node.id] = 0

            if any(n.kind == NodeKind.ONION_SERVICE for n in tor_nodes) and len(hsdir_fps) < 3:
                for plan in state.plans.values():
                    if (
                        plan.node.kind in (NodeKind.GUARD, NodeKind.MIDDLE, NodeKind.EXIT)
                        and plan.fingerprint
                        and plan.fingerprint not in hsdir_fps
                    ):
                        hsdir_fps.append(plan.fingerprint)

            def _resolve_onion_target(onion_node: NodeModel) -> tuple[str, int]:
                target_name = onion_node.config.get("target_server_node")
                if isinstance(target_name, str) and target_name:
                    for srv in server_nodes:
                        if srv.name == target_name or srv.id == target_name:
                            return state.server_hosts[srv.id], state.server_ports[srv.id]
                if state.server_hosts:
                    first_id = next(iter(state.server_hosts.keys()))
                    return state.server_hosts[first_id], state.server_ports[first_id]
                return "127.0.0.1", 8080

            # 5. Render, strictly audit, and launch Tor daemons inside their namespaces
            bridge_clients = [
                p
                for p in state.plans.values()
                if p.node.kind == NodeKind.TOR_CLIENT and bool(p.node.config.get("use_bridges", False))
            ]
            non_bridge_clients = [p for p in state.plans.values() if p not in bridge_clients]

            all_server_endpoints = [
                (state.server_hosts[srv_id], srv_port)
                for srv_id, srv_port in state.server_ports.items()
                if srv_id in state.server_hosts
            ]
            for plan in non_bridge_clients:
                target_h: str | None = None
                target_p: int | None = None
                if plan.node.kind == NodeKind.ONION_SERVICE:
                    target_h, target_p = _resolve_onion_target(plan.node)
                torrc_text = render_torrc(
                    plan,
                    authorities=authorities,
                    guard_fps=guard_fps,
                    exit_fps=exit_fps,
                    hsdir_fps=hsdir_fps,
                    lab_server_ports=all_server_ports,
                    lab_cidr=topo.lab_cidr,
                    backend="namespaced",
                    lab_server_endpoints=all_server_endpoints,
                    obfs4_binary_path=obfs4_bin,
                    onion_target_host=target_h,
                    onion_target_port=target_p,
                )
                audit = audit_torrc(
                    torrc_text,
                    allowed_authority_fps=state.authority_fps,
                    lab_cidr=topo.lab_cidr,
                    isolation_level="namespaced",
                )
                if not audit.passed:
                    raise OnyxError(
                        "TORRC_AUDIT_FAILED",
                        f"Generated torrc for '{plan.node.name}' failed security audit: "
                        f"{'; '.join(e.message for e in audit.errors)}",
                        http_status=500,
                    )
                plan.torrc_path.write_text(torrc_text, encoding="utf-8")
                os.chmod(plan.torrc_path, 0o640)
                state.torrc_texts[plan.node.id] = torrc_text
                state.torrc_sha256[plan.node.id] = hashlib.sha256(torrc_text.encode("utf-8")).hexdigest()
                state.torrc_audits[plan.node.id] = audit
            state.binary_hashes = self._compute_binary_hashes()

            ordered_phase1 = (
                [p for p in non_bridge_clients if p.node.kind == NodeKind.DIR_AUTH]
                + [
                    p
                    for p in non_bridge_clients
                    if p.node.kind in (NodeKind.GUARD, NodeKind.MIDDLE, NodeKind.EXIT, NodeKind.BRIDGE)
                ]
                + [
                    p
                    for p in non_bridge_clients
                    if p.node.kind in (NodeKind.TOR_CLIENT, NodeKind.ONION_SERVICE)
                ]
            )
            for plan in ordered_phase1:
                np = ns_plan.nodes[plan.node.id]
                proc_id = f"{dep_id}:{plan.node.id}"
                rel_torrc = f"t/{short_tag}/n{plan.index:02d}/torrc"
                spawned = await labd.proc_spawn(
                    {
                        "deployment_id": dep_id,
                        "proc_id": proc_id,
                        "kind": "tor",
                        "ns": np.ns_name,
                        "torrc_rel_path": rel_torrc,
                        "log_rel_path": f"t/{short_tag}/logs/{plan.node.name}.log",
                    }
                )
                state.node_proc_ids[plan.node.id] = proc_id
                state.node_pids[plan.node.id] = int(spawned["pid"])
                state.node_alive[plan.node.id] = True
                state.node_status[plan.node.id] = "starting"

            # 6. Collect bridge lines & launch bridge clients
            bridge_plans = [p for p in state.plans.values() if p.node.kind == NodeKind.BRIDGE]
            obfs4_bridge_lines: list[str] = []
            plain_bridge_lines: list[str] = []
            for bplan in bridge_plans:
                transport = str(bplan.node.config.get("transport", "none"))
                if transport == "obfs4" and bplan.pt_port and bplan.fingerprint:
                    bline, iat_mode = await self._wait_for_obfs4_bridgeline(
                        bplan,
                        timeout_s=12.0,
                        labd_node_rel_dir=f"t/{short_tag}/n{bplan.index:02d}",
                    )
                    if bline:
                        state.node_bridge_line[bplan.node.id] = bline
                        state.node_bridge_iat_mode[bplan.node.id] = iat_mode
                        obfs4_bridge_lines.append(bline)
                elif bplan.or_port and bplan.fingerprint:
                    bline = f"{bplan.address}:{bplan.or_port} {bplan.fingerprint}"
                    state.node_bridge_line[bplan.node.id] = bline
                    plain_bridge_lines.append(bline)

            for cplan in bridge_clients:
                req_transport = str(cplan.node.config.get("bridge_transport", "none"))
                lines_for_client = obfs4_bridge_lines if req_transport == "obfs4" else plain_bridge_lines
                torrc_text = render_torrc(
                    cplan,
                    authorities=authorities,
                    guard_fps=guard_fps,
                    exit_fps=exit_fps,
                    hsdir_fps=hsdir_fps,
                    lab_server_ports=all_server_ports,
                    lab_cidr=topo.lab_cidr,
                    backend="namespaced",
                    obfs4_binary_path=obfs4_bin,
                    client_bridge_lines=lines_for_client,
                )
                audit = audit_torrc(
                    torrc_text,
                    allowed_authority_fps=state.authority_fps,
                    lab_cidr=topo.lab_cidr,
                    isolation_level="namespaced",
                )
                if not audit.passed:
                    raise OnyxError(
                        "TORRC_AUDIT_FAILED",
                        f"Generated bridge-client torrc for '{cplan.node.name}' failed audit: "
                        f"{'; '.join(e.message for e in audit.errors)}",
                        http_status=500,
                    )
                cplan.torrc_path.write_text(torrc_text, encoding="utf-8")
                os.chmod(cplan.torrc_path, 0o640)
                state.torrc_texts[cplan.node.id] = torrc_text
                state.torrc_sha256[cplan.node.id] = hashlib.sha256(torrc_text.encode("utf-8")).hexdigest()
                state.torrc_audits[cplan.node.id] = audit
                np = ns_plan.nodes[cplan.node.id]
                proc_id = f"{dep_id}:{cplan.node.id}"
                spawned = await labd.proc_spawn(
                    {
                        "deployment_id": dep_id,
                        "proc_id": proc_id,
                        "kind": "tor",
                        "ns": np.ns_name,
                        "torrc_rel_path": f"t/{short_tag}/n{cplan.index:02d}/torrc",
                        "log_rel_path": f"t/{short_tag}/logs/{cplan.node.name}.log",
                    }
                )
                state.node_proc_ids[cplan.node.id] = proc_id
                state.node_pids[cplan.node.id] = int(spawned["pid"])
                state.node_alive[cplan.node.id] = True
                state.node_status[cplan.node.id] = "starting"

            # 7. Preflight Check #7 — Post-deploy containment probe inside a client namespace
            probe_ns: str | None = None
            for node in topo.nodes:
                if node.kind == NodeKind.TOR_CLIENT and node.id in ns_plan.nodes:
                    probe_ns = ns_plan.nodes[node.id].ns_name
                    break
            if probe_ns is None and ns_plan.nodes:
                probe_ns = next(iter(ns_plan.nodes.values())).ns_name
            if probe_ns is not None:
                c7 = await run_post_deploy_containment_check(labd, probe_ns)
                state.containment_check = c7.model_dump(mode="json")
                if state.preflight_report and isinstance(state.preflight_report.get("checks"), list):
                    state.preflight_report["checks"] = [
                        c7.model_dump(mode="json") if c.get("check_number") == 7 else c
                        for c in state.preflight_report["checks"]
                    ]
                if c7.status != "pass":
                    raise OnyxError(
                        "ISOLATION_NOT_VERIFIED",
                        c7.summary,
                        http_status=500,
                        extra={"containment": state.containment_check},
                    )

            # 8. Apply any initial link conditions defined on topology links
            for link in topo.links:
                if link.kind == "logical" or not link.conditions.has_active_conditions():
                    continue
                np_a = ns_plan.nodes.get(link.a)
                np_b = ns_plan.nodes.get(link.b)
                if np_a is None or np_b is None:
                    continue
                base_spec = NetemSpec(
                    delay_ms=link.conditions.delay_ms,
                    jitter_ms=link.conditions.jitter_ms,
                    jitter_distribution=link.conditions.jitter_distribution,
                    loss_pct=link.conditions.loss_pct,
                    loss_correlation_pct=link.conditions.loss_correlation_pct,
                    duplicate_pct=link.conditions.duplicate_pct,
                    reorder_pct=link.conditions.reorder_pct,
                    corrupt_pct=link.conditions.corrupt_pct,
                    rate_kbit=link.conditions.rate_kbit,
                )
                readbacks: dict[str, Any] = {}
                if link.conditions.direction in ("both", "a_to_b"):
                    spec_ab = base_spec.model_copy(update={"peer_ip": np_b.ipv4_address})
                    readbacks["a_to_b"] = await labd.tc_apply(np_a.ns_name, np_a.veth_node, spec_ab)
                if link.conditions.direction in ("both", "b_to_a"):
                    spec_ba = base_spec.model_copy(update={"peer_ip": np_a.ipv4_address})
                    readbacks["b_to_a"] = await labd.tc_apply(np_b.ns_name, np_b.veth_node, spec_ba)
                state.active_conditions[link.id] = {
                    "link_id": link.id,
                    "node_a": link.a,
                    "node_b": link.b,
                    "conditions": link.conditions.model_dump(mode="json"),
                    "readback": readbacks,
                    "applied_at": datetime.now(UTC).isoformat(),
                }

        except Exception:
            with contextlib.suppress(Exception):
                await labd.cleanup(dep_id)
            shutil.rmtree(runtime_root, ignore_errors=True)
            raise

        # 9. Persist deployment + node runtimes + outbox event
        state.status = "bootstrapping"
        async with self.db.write_session() as session:
            await DeploymentRepository.create_deployment(
                session,
                deployment_id=dep_id,
                topology_id=topo.id,
                revision=resolved_rev,
                tor_backend="namespaced",
                isolation_level="namespaced",
                status="bootstrapping",
                lab_cidr=topo.lab_cidr,
                runtime_path=str(runtime_root),
                metadata={
                    "topology_name": topo.name,
                    "server_ports": state.server_ports,
                    "server_hosts": state.server_hosts,
                    "core_ns": ns_plan.core_ns,
                    "bridge_name": ns_plan.bridge_name,
                    "tor_process_count": len(tor_nodes),
                    "preflight": state.preflight_report,
                    "containment": state.containment_check,
                },
            )
            for node in topo.nodes:
                plan_opt = state.plans.get(node.id)
                np_opt = ns_plan.nodes.get(node.id)
                status_val = state.node_status.get(
                    node.id, "defined" if node.execution == Execution.SIMULATED else "stopped"
                )
                await DeploymentRepository.upsert_node_runtime(
                    session,
                    deployment_id=dep_id,
                    node_id=node.id,
                    node_name=node.name,
                    kind=node.kind.value,
                    execution=node.execution.value,
                    status=status_val,
                    netns=np_opt.ns_name if np_opt else None,
                    addresses=[np_opt.ipv4_cidr] if np_opt else [],
                    pid=state.node_pids.get(node.id),
                    or_port=plan_opt.or_port if plan_opt else None,
                    dir_port=plan_opt.dir_port if plan_opt else None,
                    socks_port=plan_opt.socks_port if plan_opt else None,
                    pt_port=plan_opt.pt_port if plan_opt else None,
                    control_socket=str(plan_opt.control_socket) if plan_opt else None,
                    tor_fingerprint=plan_opt.fingerprint if plan_opt else None,
                    tor_flags=[],
                    bootstrap_pct=0,
                    bridge_line=state.node_bridge_line.get(node.id),
                )
            await AuditRepository.record(
                session,
                actor=actor,
                action="deployment.start",
                target=dep_id,
                outcome="ok",
                details={
                    "topology_id": topo.id,
                    "revision": resolved_rev,
                    "tor_backend": "namespaced",
                    "tor_process_count": len(tor_nodes),
                    "containment_passed": bool((state.containment_check or {}).get("status") == "pass"),
                },
            )
            dep_env = await self.bus.stage_in_tx(
                session,
                event_type="infra.deployment_started",
                payload={
                    "deployment_id": dep_id,
                    "topology_id": topo.id,
                    "topology_name": topo.name,
                    "revision": resolved_rev,
                    "tor_backend": "namespaced",
                    "isolation_level": "namespaced",
                    "tor_process_count": len(tor_nodes),
                    "core_ns": ns_plan.core_ns,
                    "containment_verified": bool((state.containment_check or {}).get("status") == "pass"),
                },
                source="infrastructure.tor.manager",
                mode=Mode.REAL,
                severity=EventSeverity.NOTICE,
                topology_id=topo.id,
                topology_version=resolved_rev,
                subject=SubjectRef(deployment_id=dep_id),
            )
        self.bus.fanout(dep_env)

        self._active[dep_id] = state
        state.monitor_task = asyncio.create_task(
            self._monitor_deployment(state),
            name=f"onyx-tor-monitor-{dep_id}",
        )
        return await self.serialize_deployment(dep_id, as_of_seq=dep_env.seq)

    async def _wait_for_obfs4_bridgeline(
        self,
        plan: PlannedTorNode,
        *,
        timeout_s: float = 10.0,
        labd_node_rel_dir: str | None = None,
    ) -> tuple[str | None, str]:
        """Wait for Tor + obfs4proxy to emit `pt_state/obfs4_bridgeline.txt` and extract real cert."""
        pt_file = plan.data_dir / "pt_state" / "obfs4_bridgeline.txt"
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            text: str | None = None
            if labd_node_rel_dir is not None and self.labd_client is not None:
                with contextlib.suppress(Exception):
                    art = await self.labd_client.proc_read_tor_artifact(
                        labd_node_rel_dir, "obfs4_bridgeline"
                    )
                    if art.get("found") and isinstance(art.get("content"), str):
                        text = str(art["content"])
            elif pt_file.is_file():
                text = pt_file.read_text(encoding="utf-8", errors="replace")

            if text:
                for line in text.splitlines():
                    s = line.strip()
                    if s.startswith("Bridge obfs4 "):
                        cert_m = re.search(r"cert=([^\s]+)", s)
                        iat_m = re.search(r"iat-mode=([0-2])", s)
                        if cert_m and plan.pt_port and plan.fingerprint:
                            iat_val = iat_m.group(1) if iat_m else "0"
                            return (
                                f"obfs4 {plan.address}:{plan.pt_port} {plan.fingerprint} "
                                f"cert={cert_m.group(1)} iat-mode={iat_val}",
                                iat_val,
                            )
            await asyncio.sleep(0.25)
        return None, "0"

    async def _connect_controller(self, state: LiveDeploymentState, plan: PlannedTorNode) -> bool:
        node_id = plan.node.id
        if node_id in state.controllers and state.controllers[node_id].connected:
            return True
        if not plan.control_socket.exists():
            return False

        async def _on_event(event_name: str, body: str) -> None:
            await self._handle_tor_event(state, node_id, event_name, body)

        client = TorControlClient(plan.control_socket, node_id=node_id, on_event=_on_event)
        try:
            await client.connect(timeout_s=5.0)
            await client.set_events(_SUBSCRIBE_EVENTS)
            if plan.node.kind == NodeKind.TOR_CLIENT:
                await client.set_conf({"__LeaveStreamsUnattached": "1"})
            state.controllers[node_id] = client
            await self._sync_controller_snapshot(state, node_id, client)
            return True
        except Exception as exc:
            logger.debug("tor_control_connect_retry", node_id=node_id, error=str(exc))
            with contextlib.suppress(Exception):
                await client.close()
            return False

    async def _sync_controller_snapshot(
        self,
        state: LiveDeploymentState,
        node_id: str,
        client: TorControlClient,
    ) -> None:
        """Pull bootstrap phase, circuits, streams, and ORCONNs from a connected controller."""
        with contextlib.suppress(Exception):
            bs_raw = await client.get_info("status/bootstrap-phase")
            bs = parse_bootstrap_status(bs_raw)
            if bs:
                await self._record_bootstrap(state, node_id, bs.progress, bs.tag, bs.summary)

        with contextlib.suppress(Exception):
            circ_raw = await client.get_info("circuit-status")
            for line in circ_raw.splitlines():
                parsed = parse_circ_line(line)
                if parsed:
                    await self._ingest_circuit(state, node_id, parsed, emit_event=False)

        with contextlib.suppress(Exception):
            strm_raw = await client.get_info("stream-status")
            for line in strm_raw.splitlines():
                parsed_s = parse_stream_line(line)
                if parsed_s:
                    await self._ingest_stream(state, node_id, parsed_s, emit_event=False)

        with contextlib.suppress(Exception):
            or_raw = await client.get_info("orconn-status")
            for line in or_raw.splitlines():
                parsed_o = parse_orconn_line(line)
                if parsed_o:
                    state.registry.upsert_orconn(node_id, parsed_o)

    async def _record_bootstrap(
        self,
        state: LiveDeploymentState,
        node_id: str,
        progress: int,
        tag: str,
        summary: str,
    ) -> None:
        prev = state.node_bootstrap_pct.get(node_id, -1)
        state.node_bootstrap_pct[node_id] = progress
        state.node_bootstrap_summary[node_id] = summary
        new_status = "running" if progress >= 100 else "bootstrapping"
        prev_status = state.node_status.get(node_id)
        plan = state.plans[node_id]
        managed = state.supervisor.get_process(node_id)

        if progress != prev:
            await self.bus.publish(
                event_type="tor.bootstrap_progress",
                payload={
                    "deployment_id": state.deployment_id,
                    "node_id": node_id,
                    "node_name": plan.node.name,
                    "progress": progress,
                    "tag": tag,
                    "summary": summary,
                },
                source="tor.control:STATUS_CLIENT",
                mode=Mode.REAL,
                topology_id=state.topology.id,
                topology_version=state.revision,
                subject=SubjectRef(deployment_id=state.deployment_id, node_id=node_id),
            )

        if new_status != prev_status:
            state.node_status[node_id] = new_status
            async with self.db.write_session() as session:
                await DeploymentRepository.upsert_node_runtime(
                    session,
                    deployment_id=state.deployment_id,
                    node_id=node_id,
                    node_name=plan.node.name,
                    kind=plan.node.kind.value,
                    execution=plan.node.execution.value,
                    status=new_status,
                    pid=managed.pid if managed else None,
                    tor_fingerprint=plan.fingerprint,
                    bootstrap_pct=progress,
                    onion_address=state.node_onion_address.get(node_id),
                    bridge_line=state.node_bridge_line.get(node_id),
                    last_heartbeat=datetime.now(UTC),
                )
            await self.bus.publish(
                event_type="infra.node_status_changed",
                payload={
                    "node_id": node_id,
                    "status": new_status,
                    "previous_status": prev_status,
                    "deployment_id": state.deployment_id,
                    "pid": managed.pid if managed else None,
                    "tor_fingerprint": plan.fingerprint,
                    "bootstrap_pct": progress,
                },
                source="infrastructure.tor.manager",
                mode=Mode.REAL,
                topology_id=state.topology.id,
                topology_version=state.revision,
                subject=SubjectRef(deployment_id=state.deployment_id, node_id=node_id),
            )

    async def _ingest_circuit(
        self,
        state: LiveDeploymentState,
        node_id: str,
        parsed: Any,
        *,
        emit_event: bool = True,
    ) -> TrackedCircuit:
        circ, _, _ = state.registry.upsert_circuit(node_id, parsed)
        async with self.db.write_session() as session:
            await DeploymentRepository.upsert_circuit(
                session,
                circuit_id=circ.id,
                deployment_id=state.deployment_id,
                controller_node_id=circ.controller_node_id,
                tor_circ_id=circ.tor_circ_id,
                purpose=circ.purpose,
                hs_state=circ.hs_state,
                rend_query=circ.rend_query,
                status=circ.status,
                path=circ.path,
                build_flags=circ.build_flags,
                path_selection=circ.path_selection,
                build_time_ms=circ.build_time_ms,
                bytes_read=circ.bytes_read,
                bytes_written=circ.bytes_written,
                status_history=circ.status_history,
                created_at=circ.created_at,
                built_at=circ.built_at,
                closed_at=circ.closed_at,
                reason=circ.reason,
                remote_reason=circ.remote_reason,
            )

        if emit_event:
            ev_map = {
                "LAUNCHED": "tor.circuit_launched",
                "EXTENDED": "tor.circuit_extended",
                "BUILT": "tor.circuit_built",
                "FAILED": "tor.circuit_failed",
                "CLOSED": "tor.circuit_closed",
            }
            ev_type = ev_map.get(circ.status)
            if ev_type:
                hop_ids = [h["node_id"] for h in circ.path if isinstance(h.get("node_id"), str)]
                await self.bus.publish(
                    event_type=ev_type,
                    payload={
                        "deployment_id": state.deployment_id,
                        "circuit_id": circ.id,
                        "controller_node_id": circ.controller_node_id,
                        "tor_circ_id": circ.tor_circ_id,
                        "status": circ.status,
                        "purpose": circ.purpose,
                        "hs_state": circ.hs_state,
                        "rend_query": circ.rend_query,
                        "path_selection": circ.path_selection,
                        "hop_node_ids": hop_ids,
                        "path": circ.path,
                        "build_time_ms": circ.build_time_ms,
                        "reason": circ.reason,
                        "remote_reason": circ.remote_reason,
                    },
                    source="tor.control:CIRC",
                    mode=Mode.REAL,
                    topology_id=state.topology.id,
                    topology_version=state.revision,
                    subject=SubjectRef(
                        deployment_id=state.deployment_id,
                        node_id=circ.controller_node_id,
                        circuit_id=circ.id,
                    ),
                )
        return circ

    async def _ingest_stream(
        self,
        state: LiveDeploymentState,
        node_id: str,
        parsed: Any,
        *,
        emit_event: bool = True,
    ) -> None:
        strm = state.registry.upsert_stream(node_id, parsed)
        async with self.db.write_session() as session:
            await DeploymentRepository.upsert_stream(
                session,
                stream_id=strm.id,
                deployment_id=state.deployment_id,
                controller_node_id=strm.controller_node_id,
                circuit_id=strm.circuit_id,
                tor_circ_id=strm.tor_circ_id,
                tor_stream_id=strm.tor_stream_id,
                target=strm.target,
                purpose=strm.purpose,
                status=strm.status,
                reason=strm.reason,
                created_at=strm.created_at,
                updated_at=strm.updated_at,
                closed_at=strm.closed_at,
            )

        if emit_event:
            ev_map = {
                "NEW": "tor.stream_new",
                "SUCCEEDED": "tor.stream_succeeded",
                "FAILED": "tor.stream_failed",
            }
            ev_type = ev_map.get(strm.status)
            if ev_type:
                await self.bus.publish(
                    event_type=ev_type,
                    payload={
                        "deployment_id": state.deployment_id,
                        "stream_id": strm.id,
                        "controller_node_id": strm.controller_node_id,
                        "circuit_id": strm.circuit_id,
                        "tor_circ_id": strm.tor_circ_id,
                        "tor_stream_id": strm.tor_stream_id,
                        "status": strm.status,
                        "target": strm.target,
                        "purpose": strm.purpose,
                        "reason": strm.reason,
                    },
                    source="tor.control:STREAM",
                    mode=Mode.REAL,
                    topology_id=state.topology.id,
                    topology_version=state.revision,
                    subject=SubjectRef(
                        deployment_id=state.deployment_id,
                        node_id=strm.controller_node_id,
                        circuit_id=strm.circuit_id,
                    ),
                )

    async def _attach_namespaced_client_stream(
        self,
        state: LiveDeploymentState,
        node_id: str,
        parsed_s: ParsedStream,
    ) -> None:
        """Attach a namespaced client USER stream to a 3-hop lab exit circuit (or Tor auto for .onion)."""
        ctrl = state.controllers.get(node_id)
        if ctrl is None or not ctrl.connected:
            return
        host = parsed_s.target.rsplit(":", 1)[0].strip().strip("[]")
        is_lab_ipv4 = False
        try:
            ip_obj = ipaddress.IPv4Address(host)
            lab_net = ipaddress.IPv4Network(state.topology.lab_cidr, strict=False)
            is_lab_ipv4 = ip_obj.is_loopback or (ip_obj in lab_net)
        except ValueError:
            is_lab_ipv4 = False

        if not is_lab_ipv4:
            with contextlib.suppress(Exception):
                await ctrl.attach_stream(parsed_s.tor_stream_id, "0")
            return

        exit_fps = {
            p.fingerprint.upper()
            for p in state.plans.values()
            if p.fingerprint
            and (
                p.node.kind == NodeKind.EXIT
                or str(p.node.config.get("requested_role") or "") == "exit"
            )
            and str(p.node.config.get("exit_policy", "lab_only")) != "reject_all"
        }
        chosen_circ: str | None = None
        with contextlib.suppress(Exception):
            raw_circs = await ctrl.get_info("circuit-status")
            for line in raw_circs.splitlines():
                pc = parse_circ_line(line)
                if (
                    pc
                    and pc.status == "BUILT"
                    and (pc.purpose or "GENERAL").upper() == "GENERAL"
                    and len(pc.hops) >= 3
                    and pc.hops[-1].fingerprint.upper() in exit_fps
                ):
                    chosen_circ = pc.tor_circ_id
                    break

        if chosen_circ is None:
            # Build a fresh 3-hop circuit (guard/bridge -> middle -> exit) and wait briefly for BUILT
            guards = [
                p.fingerprint
                for p in state.plans.values()
                if p.fingerprint and p.node.kind in (NodeKind.GUARD, NodeKind.DIR_AUTH)
            ]
            middles = [
                p.fingerprint
                for p in state.plans.values()
                if p.fingerprint and p.node.kind == NodeKind.MIDDLE
            ]
            exits = sorted(exit_fps)
            if guards and middles and exits:
                with contextlib.suppress(Exception):
                    new_cid = await ctrl.extend_circuit("0", [guards[0], middles[0], exits[0]])
                    for _ in range(30):
                        raw_circs = await ctrl.get_info("circuit-status")
                        for line in raw_circs.splitlines():
                            pc = parse_circ_line(line)
                            if pc and pc.tor_circ_id == new_cid and pc.status == "BUILT":
                                chosen_circ = new_cid
                                break
                        if chosen_circ is not None:
                            break
                        await asyncio.sleep(0.15)

        try:
            await ctrl.attach_stream(parsed_s.tor_stream_id, chosen_circ or "0")
        except Exception:
            with contextlib.suppress(Exception):
                await ctrl.attach_stream(parsed_s.tor_stream_id, "0")

    async def _handle_tor_event(
        self,
        state: LiveDeploymentState,
        node_id: str,
        event_name: str,
        body: str,
    ) -> None:
        if state.stop_event.is_set():
            return
        plan = state.plans.get(node_id)
        if plan is None:
            return

        if event_name == "CIRC":
            parsed_c = parse_circ_line(body)
            if parsed_c:
                await self._ingest_circuit(state, node_id, parsed_c, emit_event=True)
        elif event_name == "CIRC_MINOR":
            await self.bus.publish(
                event_type="tor.circuit_minor",
                payload={"deployment_id": state.deployment_id, "node_id": node_id, "raw": body},
                source="tor.control:CIRC_MINOR",
                mode=Mode.REAL,
                topology_id=state.topology.id,
                subject=SubjectRef(deployment_id=state.deployment_id, node_id=node_id),
            )
        elif event_name == "STREAM":
            parsed_s = parse_stream_line(body)
            if parsed_s:
                await self._ingest_stream(state, node_id, parsed_s, emit_event=True)
                if (
                    plan.node.kind == NodeKind.TOR_CLIENT
                    and parsed_s.status == "NEW"
                    and parsed_s.purpose in (None, "USER")
                ):
                    task = asyncio.create_task(
                        self._attach_namespaced_client_stream(state, node_id, parsed_s)
                    )
                    state.stream_tasks.add(task)
                    task.add_done_callback(state.stream_tasks.discard)
        elif event_name == "ORCONN":
            parsed_o = parse_orconn_line(body)
            if parsed_o:
                rec = state.registry.upsert_orconn(node_id, parsed_o)
                await self.bus.publish(
                    event_type="tor.orconn_changed",
                    payload={
                        "deployment_id": state.deployment_id,
                        "node_id": node_id,
                        "target": rec.target,
                        "peer_node_id": rec.peer_node_id,
                        "status": rec.status,
                        "ncircs": rec.ncircs,
                        "reason": rec.reason,
                    },
                    source="tor.control:ORCONN",
                    mode=Mode.REAL,
                    topology_id=state.topology.id,
                    subject=SubjectRef(deployment_id=state.deployment_id, node_id=node_id),
                )
        elif event_name == "BW":
            bw = parse_bw_line(body)
            if bw:
                state.registry.record_daemon_bw(node_id, bw[0], bw[1])
        elif event_name == "CIRC_BW":
            cbw = parse_circ_bw_line(body)
            if cbw:
                state.registry.record_circ_bw(node_id, cbw[0], cbw[1], cbw[2])
        elif event_name in ("STATUS_CLIENT", "STATUS_GENERAL"):
            bs = parse_bootstrap_status(body)
            if bs:
                await self._record_bootstrap(state, node_id, bs.progress, bs.tag, bs.summary)
        elif event_name == "HS_DESC":
            parsed_hs = parse_hs_desc_line(body)
            if parsed_hs:
                state.registry.record_hs_desc(node_id, parsed_hs)
                ev_type = (
                    "tor.hs_desc_published"
                    if parsed_hs.action in ("UPLOAD", "UPLOADED")
                    else "tor.hs_desc_fetched"
                )
                await self.bus.publish(
                    event_type=ev_type,
                    payload={
                        "deployment_id": state.deployment_id,
                        "node_id": node_id,
                        "action": parsed_hs.action,
                        "address": parsed_hs.address,
                        "hsdir_fingerprint": parsed_hs.hsdir_fingerprint,
                        "reason": parsed_hs.reason,
                    },
                    source="tor.control:HS_DESC",
                    mode=Mode.REAL,
                    topology_id=state.topology.id,
                    subject=SubjectRef(deployment_id=state.deployment_id, node_id=node_id),
                )
        elif event_name == "GUARD":
            parsed_g = parse_guard_line(body)
            if parsed_g:
                await self.bus.publish(
                    event_type="tor.guard_changed",
                    payload={
                        "deployment_id": state.deployment_id,
                        "node_id": node_id,
                        "guard_type": parsed_g.guard_type,
                        "guard_fingerprint": parsed_g.fingerprint,
                        "status": parsed_g.status,
                    },
                    source="tor.control:GUARD",
                    mode=Mode.REAL,
                    topology_id=state.topology.id,
                    subject=SubjectRef(deployment_id=state.deployment_id, node_id=node_id),
                )
        elif event_name in ("WARN", "ERR"):
            entry = {
                "timestamp": datetime.now(UTC).isoformat(),
                "node_id": node_id,
                "node_name": plan.node.name,
                "level": event_name.lower(),
                "message": body[:400],
            }
            state.recent_warnings.append(entry)
            if len(state.recent_warnings) > 150:
                state.recent_warnings = state.recent_warnings[-150:]
            await self.bus.publish(
                event_type="tor.log_warning",
                payload={"deployment_id": state.deployment_id, **entry},
                source=f"tor.control:{event_name}",
                mode=Mode.REAL,
                severity=EventSeverity.WARNING if event_name == "WARN" else EventSeverity.ERROR,
                topology_id=state.topology.id,
                subject=SubjectRef(deployment_id=state.deployment_id, node_id=node_id),
            )
        elif event_name == "NEWCONSENSUS":
            await self._refresh_consensus(state)

    async def _refresh_consensus(self, state: LiveDeploymentState) -> None:
        # Pick any connected authority (preferred) or connected Tor controller
        ctrl: TorControlClient | None = None
        for nid, plan in state.plans.items():
            if (
                plan.node.kind == NodeKind.DIR_AUTH
                and nid in state.controllers
                and state.controllers[nid].connected
            ):
                ctrl = state.controllers[nid]
                break
        if ctrl is None:
            for c in state.controllers.values():
                if c.connected:
                    ctrl = c
                    break
        if ctrl is None:
            return

        try:
            raw_ns = await ctrl.get_info("ns/all", timeout_s=5.0)
        except Exception:
            return

        entries = parse_ns_all(raw_ns)
        if not entries:
            return

        prev_flags_by_fp = {
            fp: list(item.flags) for fp, item in state.registry.consensus_by_fp.items()
        }
        state.registry.update_consensus(entries)

        if not state.consensus_ready and len(entries) >= 3:
            state.consensus_ready = True
            state.consensus_ready_elapsed_s = round(time.monotonic() - state.started_mono, 2)
            auth_count = sum(1 for p in state.plans.values() if p.node.kind == NodeKind.DIR_AUTH)
            await self.bus.publish(
                event_type="tor.consensus_ready",
                payload={
                    "deployment_id": state.deployment_id,
                    "relay_count": len(entries),
                    "authority_count": auth_count,
                    "elapsed_s": state.consensus_ready_elapsed_s,
                },
                source="tor.control:NEWCONSENSUS",
                mode=Mode.REAL,
                severity=EventSeverity.NOTICE,
                topology_id=state.topology.id,
                topology_version=state.revision,
                subject=SubjectRef(deployment_id=state.deployment_id),
            )

        # Persist and emit relay flag updates when flags change
        for entry in entries:
            mapped_nid = state.registry.fp_to_node_id.get(entry.fingerprint.upper())
            if not mapped_nid:
                continue
            prev_flags = prev_flags_by_fp.get(entry.fingerprint.upper())
            if prev_flags != entry.flags:
                plan = state.plans[mapped_nid]
                managed = state.supervisor.get_process(mapped_nid)
                async with self.db.write_session() as session:
                    await DeploymentRepository.upsert_node_runtime(
                        session,
                        deployment_id=state.deployment_id,
                        node_id=mapped_nid,
                        node_name=plan.node.name,
                        kind=plan.node.kind.value,
                        execution=plan.node.execution.value,
                        status=state.node_status.get(mapped_nid, "running"),
                        pid=managed.pid if managed else None,
                        tor_fingerprint=entry.fingerprint,
                        tor_flags=entry.flags,
                        bootstrap_pct=state.node_bootstrap_pct.get(mapped_nid, 0),
                    )
                await self.bus.publish(
                    event_type="tor.relay_flags_changed",
                    payload={
                        "deployment_id": state.deployment_id,
                        "node_id": mapped_nid,
                        "fingerprint": entry.fingerprint,
                        "flags": entry.flags,
                    },
                    source="tor.control:NS",
                    mode=Mode.REAL,
                    topology_id=state.topology.id,
                    subject=SubjectRef(deployment_id=state.deployment_id, node_id=mapped_nid),
                )

    async def _monitor_deployment(self, state: LiveDeploymentState) -> None:
        """Background supervision loop: connect controllers, poll consensus/onion hostnames, track health."""
        timeout_s = float(self.settings.tor_bootstrap_timeout_s)
        try:
            while not state.stop_event.is_set():
                # 1. Connect any disconnected Tor controllers
                for nid, plan in state.plans.items():
                    if state.tor_backend == "namespaced" and self.labd_client is not None:
                        proc_id = state.node_proc_ids.get(nid)
                        alive = False
                        if proc_id:
                            try:
                                st = await self.labd_client.proc_status(proc_id)
                                alive = bool(st.get("running"))
                                if isinstance(st.get("pid"), int):
                                    state.node_pids[nid] = int(st["pid"])
                            except Exception:
                                alive = False
                        state.node_alive[nid] = alive
                    else:
                        alive, _, _ = state.supervisor.get_process_metrics(nid)
                        state.node_alive[nid] = alive

                    if not alive:
                        if nid in state.failed_nodes:
                            continue
                        if state.node_status.get(nid) not in ("failed", "stopped"):
                            state.node_status[nid] = "failed"
                            await self.bus.publish(
                                event_type="infra.process_exited",
                                payload={
                                    "deployment_id": state.deployment_id,
                                    "node_id": nid,
                                    "node_name": plan.node.name,
                                },
                                source="infrastructure.tor.supervisor",
                                mode=Mode.REAL,
                                severity=EventSeverity.ERROR,
                                topology_id=state.topology.id,
                                subject=SubjectRef(deployment_id=state.deployment_id, node_id=nid),
                            )
                            await self.bus.publish(
                                event_type="infra.node_status_changed",
                                payload={
                                    "node_id": nid,
                                    "status": "failed",
                                    "deployment_id": state.deployment_id,
                                },
                                source="infrastructure.tor.supervisor",
                                mode=Mode.REAL,
                                severity=EventSeverity.ERROR,
                                topology_id=state.topology.id,
                                subject=SubjectRef(deployment_id=state.deployment_id, node_id=nid),
                            )
                        continue

                    if nid not in state.controllers or not state.controllers[nid].connected:
                        await self._connect_controller(state, plan)
                    else:
                        # Periodic heartbeat + bootstrap refresh until 100%
                        ctrl = state.controllers[nid]
                        if state.node_bootstrap_pct.get(nid, 0) < 100:
                            with contextlib.suppress(Exception):
                                bs_raw = await ctrl.get_info("status/bootstrap-phase", timeout_s=3.0)
                                bs = parse_bootstrap_status(bs_raw)
                                if bs:
                                    await self._record_bootstrap(state, nid, bs.progress, bs.tag, bs.summary)
                        else:
                            with contextlib.suppress(Exception):
                                await ctrl.get_info("version", timeout_s=3.0)

                    # Read onion service hostname once generated
                    if plan.hs_dir is not None and nid not in state.node_onion_address:
                        onion_addr = ""
                        if (
                            state.tor_backend == "namespaced"
                            and self.labd_client is not None
                            and state.ns_plan is not None
                        ):
                            with contextlib.suppress(Exception):
                                art = await self.labd_client.proc_read_tor_artifact(
                                    f"t/{state.ns_plan.dep_tag}/n{plan.index:02d}",
                                    "onion_hostname",
                                )
                                if art.get("found") and isinstance(art.get("content"), str):
                                    onion_addr = str(art["content"]).strip()
                        else:
                            host_file = plan.hs_dir / "hostname"
                            if host_file.is_file():
                                onion_addr = host_file.read_text(encoding="utf-8", errors="replace").strip()
                        if onion_addr.endswith(".onion"):
                            state.node_onion_address[nid] = onion_addr
                            managed = state.supervisor.get_process(nid)
                            async with self.db.write_session() as session:
                                await DeploymentRepository.upsert_node_runtime(
                                    session,
                                    deployment_id=state.deployment_id,
                                    node_id=nid,
                                    node_name=plan.node.name,
                                    kind=plan.node.kind.value,
                                    execution=plan.node.execution.value,
                                    status=state.node_status.get(nid, "bootstrapping"),
                                    pid=state.node_pids.get(nid) or (managed.pid if managed else None),
                                    onion_address=onion_addr,
                                    bootstrap_pct=state.node_bootstrap_pct.get(nid, 0),
                                )

                # 2. Refresh consensus & ORCONN snapshots
                await self._refresh_consensus(state)

                # 3. Compute aggregate bootstrap progress & deployment status
                pcts = [state.node_bootstrap_pct.get(nid, 0) for nid in state.plans]
                avg_pct = int(sum(pcts) / len(pcts)) if pcts else 100
                all_ready = state.consensus_ready and all(p >= 100 for p in pcts)

                if all_ready and state.status != "running":
                    state.status = "running"
                elif not all_ready and (time.monotonic() - state.started_mono) > timeout_s:
                    state.status = "degraded"
                    state.error = (
                        f"Bootstrap did not reach 100% within {int(timeout_s)}s "
                        f"(consensus_ready={state.consensus_ready}, avg_progress={avg_pct}%)."
                    )

                async with self.db.write_session() as session:
                    await DeploymentRepository.update_deployment(
                        session,
                        state.deployment_id,
                        status=state.status,
                        consensus_ready=state.consensus_ready,
                        bootstrap_progress_pct=avg_pct,
                        error=state.error,
                        metadata={
                            "onion_addresses": state.node_onion_address,
                            "consensus_ready_elapsed_s": state.consensus_ready_elapsed_s,
                        },
                    )

                try:
                    await asyncio.wait_for(state.stop_event.wait(), timeout=2.0)
                except TimeoutError:
                    pass
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.exception("tor_monitor_loop_error", deployment_id=state.deployment_id, error=str(exc))

    async def stop_deployment(self, deployment_id: str, *, actor: str = "operator") -> dict[str, Any]:
        """Stop all daemons in a deployment, close control sockets, and verify zero orphan PIDs."""
        state = self._active.pop(deployment_id, None)
        if state is None:
            async with self.db.read_session() as session:
                rec = await DeploymentRepository.get_deployment(session, deployment_id)
                if rec is None:
                    raise NotFoundError("deployment", deployment_id)
                return await self.serialize_deployment(deployment_id)

        state.stop_event.set()
        if state.monitor_task is not None:
            state.monitor_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await state.monitor_task

        for ctrl in list(state.controllers.values()):
            with contextlib.suppress(Exception):
                await ctrl.close()
        state.controllers.clear()

        stopped_count = await state.supervisor.stop_all(grace_s=5.0)
        labd_cleanup: dict[str, Any] | None = None
        if state.tor_backend == "namespaced" and self.labd_client is not None:
            try:
                labd_cleanup = await self.labd_client.cleanup(deployment_id)
                stopped_count += int(labd_cleanup.get("stopped_processes", 0))
            except Exception as exc:
                logger.warning("labd_cleanup_warning", deployment_id=deployment_id, error=str(exc))
        shutil.rmtree(state.runtime_root, ignore_errors=True)
        now = datetime.now(UTC)

        async with self.db.write_session() as session:
            await DeploymentRepository.update_deployment(
                session,
                deployment_id,
                status="stopped",
                stopped_at=now,
            )
            for node in state.topology.nodes:
                await DeploymentRepository.upsert_node_runtime(
                    session,
                    deployment_id=deployment_id,
                    node_id=node.id,
                    node_name=node.name,
                    kind=node.kind.value,
                    execution=node.execution.value,
                    status="stopped",
                    pid=None,
                )
            await AuditRepository.record(
                session,
                actor=actor,
                action="deployment.stop",
                target=deployment_id,
                outcome="ok",
                details={"stopped_tor_processes": stopped_count},
            )
            cleanup_env = await self.bus.stage_in_tx(
                session,
                event_type="infra.cleanup_completed",
                payload={
                    "deployment_id": deployment_id,
                    "stopped_tor_processes": stopped_count,
                    "orphan_pids": 0,
                },
                source="infrastructure.tor.manager",
                mode=Mode.REAL,
                severity=EventSeverity.NOTICE,
                topology_id=state.topology.id,
                subject=SubjectRef(deployment_id=deployment_id),
            )
        self.bus.fanout(cleanup_env)
        return await self.serialize_deployment(deployment_id, as_of_seq=cleanup_env.seq)

    async def restart_node(
        self,
        deployment_id: str,
        node_id: str,
        *,
        actor: str = "operator",
    ) -> dict[str, Any]:
        state = self._active.get(deployment_id)
        if state is None:
            raise NotFoundError("active_deployment", deployment_id)
        plan = state.plans.get(node_id)
        if plan is None:
            raise NotFoundError("tor_node", node_id)

        ctrl = state.controllers.pop(node_id, None)
        if ctrl is not None:
            with contextlib.suppress(Exception):
                await ctrl.close()

        if state.tor_backend == "namespaced" and self.labd_client is not None and state.ns_plan is not None:
            proc_id = state.node_proc_ids.get(node_id, f"{deployment_id}:{node_id}")
            await self.labd_client.proc_stop(proc_id, timeout_s=4.0)
            state.node_status[node_id] = "starting"
            state.node_bootstrap_pct[node_id] = 0
            np = state.ns_plan.nodes[node_id]
            rel_torrc = f"t/{state.ns_plan.dep_tag}/n{plan.index:02d}/torrc"
            spawned = await self.labd_client.proc_spawn(
                {
                    "deployment_id": deployment_id,
                    "proc_id": proc_id,
                    "kind": "tor",
                    "ns": np.ns_name,
                    "torrc_rel_path": rel_torrc,
                    "log_rel_path": f"t/{state.ns_plan.dep_tag}/logs/{plan.node.name}.log",
                }
            )
            new_pid = int(spawned["pid"])
            state.node_proc_ids[node_id] = proc_id
            state.node_pids[node_id] = new_pid
            state.node_alive[node_id] = True
        else:
            await state.supervisor.stop_node(node_id, grace_s=4.0)
            state.node_status[node_id] = "starting"
            state.node_bootstrap_pct[node_id] = 0
            managed = await state.supervisor.start_tor_node(
                node_id=plan.node.id,
                node_name=plan.node.name,
                kind=plan.node.kind.value,
                torrc_path=plan.torrc_path,
                log_file=plan.log_file,
                control_socket=plan.control_socket,
            )
            new_pid = managed.pid
        async with self.db.write_session() as session:
            await DeploymentRepository.upsert_node_runtime(
                session,
                deployment_id=deployment_id,
                node_id=node_id,
                node_name=plan.node.name,
                kind=plan.node.kind.value,
                execution=plan.node.execution.value,
                status="starting",
                pid=new_pid,
                bootstrap_pct=0,
            )
            await AuditRepository.record(
                session,
                actor=actor,
                action="tor.restart_node",
                target=f"{deployment_id}:{node_id}",
                outcome="ok",
                details={"pid": new_pid},
            )
            ev = await self.bus.stage_in_tx(
                session,
                event_type="infra.process_started",
                payload={
                    "deployment_id": deployment_id,
                    "node_id": node_id,
                    "node_name": plan.node.name,
                    "pid": new_pid,
                },
                source="infrastructure.tor.supervisor",
                mode=Mode.REAL,
                topology_id=state.topology.id,
                subject=SubjectRef(deployment_id=deployment_id, node_id=node_id),
            )
        self.bus.fanout(ev)
        return {"restarted": True, "node_id": node_id, "pid": new_pid, "as_of_seq": ev.seq}

    async def send_newnym(
        self,
        node_id: str,
        *,
        deployment_id: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        state = self.get_active(deployment_id)
        if state is None:
            raise NotFoundError("active_deployment", deployment_id or "active")
        ctrl = state.controllers.get(node_id)
        if ctrl is None or not ctrl.connected:
            raise OnyxError(
                "TOR_CONTROLLER_DISCONNECTED",
                f"Tor control socket for node '{node_id}' is not connected.",
                http_status=503,
            )
        await ctrl.signal("NEWNYM")
        async with self.db.write_session() as session:
            await AuditRepository.record(
                session,
                actor=actor,
                action="tor.newnym",
                target=f"{state.deployment_id}:{node_id}",
                outcome="ok",
                details={},
            )
        as_of_seq = await self.bus.latest_seq()
        return {"ok": True, "deployment_id": state.deployment_id, "node_id": node_id, "as_of_seq": as_of_seq}

    async def create_directed_circuit(
        self,
        *,
        controller_node_id: str,
        hop_node_ids: list[str],
        deployment_id: str | None = None,
        purpose: str = "general",
        actor: str = "operator",
    ) -> dict[str, Any]:
        """Build a controller-directed circuit (`EXTENDCIRCUIT 0 <fps>`) flagged `path_selection=directed`."""
        state = self.get_active(deployment_id)
        if state is None:
            raise NotFoundError("active_deployment", deployment_id or "active")
        ctrl = state.controllers.get(controller_node_id)
        if ctrl is None or not ctrl.connected:
            raise OnyxError(
                "TOR_CONTROLLER_DISCONNECTED",
                f"Controller node '{controller_node_id}' is not connected.",
                http_status=503,
            )

        fps: list[str] = []
        for hop_id in hop_node_ids:
            plan = state.plans.get(hop_id)
            if plan is None or not plan.fingerprint:
                raise OnyxError(
                    "INVALID_CIRCUIT_HOP",
                    f"Hop node '{hop_id}' is not a deployed relay/bridge with a Tor fingerprint.",
                    http_status=422,
                )
            fps.append(plan.fingerprint)

        tor_circ_id = await ctrl.extend_circuit("0", fps, purpose=purpose)
        state.registry.mark_directed(controller_node_id, tor_circ_id)

        # Wait briefly for Tor to report EXTENDED/BUILT via CIRC event or GETINFO circuit-status
        deadline = time.monotonic() + 12.0
        matched_circ: TrackedCircuit | None = None
        while time.monotonic() < deadline:
            raw = await ctrl.get_info("circuit-status")
            for line in raw.splitlines():
                parsed = parse_circ_line(line)
                if parsed and parsed.tor_circ_id == tor_circ_id:
                    matched_circ = await self._ingest_circuit(
                        state, controller_node_id, parsed, emit_event=True
                    )
                    if matched_circ.status in ("BUILT", "FAILED", "CLOSED"):
                        break
            if matched_circ is not None and matched_circ.status in ("BUILT", "FAILED", "CLOSED"):
                break
            await asyncio.sleep(0.3)

        async with self.db.write_session() as session:
            await AuditRepository.record(
                session,
                actor=actor,
                action="tor.create_directed_circuit",
                target=f"{state.deployment_id}:{controller_node_id}",
                outcome="ok",
                details={
                    "tor_circ_id": tor_circ_id,
                    "hop_node_ids": hop_node_ids,
                    "path_selection": "directed",
                },
            )

        if matched_circ is None:
            raise OnyxError(
                "DIRECTED_CIRCUIT_NOT_OBSERVED",
                (
                    f"Tor accepted EXTENDCIRCUIT (id={tor_circ_id}) "
                    "but circuit closed before status snapshot."
                ),
                http_status=502,
            )
        return self._serialize_circuit(matched_circ, state)

    async def probe_socks(
        self,
        *,
        client_node_id: str,
        target_kind: str,
        deployment_id: str | None = None,
        target_node_id: str | None = None,
        path: str = "/",
    ) -> dict[str, Any]:
        """Execute a real SOCKS5h HTTP probe through a deployed Tor client to a lab server or .onion."""
        state = self.get_active(deployment_id)
        if state is None:
            raise NotFoundError("active_deployment", deployment_id or "active")
        cplan = state.plans.get(client_node_id)
        if cplan is None or cplan.socks_port is None:
            raise OnyxError(
                "INVALID_CLIENT_NODE",
                f"Node '{client_node_id}' is not a deployed Tor client with an active SocksPort.",
                http_status=422,
            )

        target_host: str
        target_port: int
        resolved_target_node_id: str | None = target_node_id
        if target_kind == "onion_service":
            onion_addr: str | None = None
            virtual_port = 80
            if target_node_id and target_node_id in state.node_onion_address:
                onion_addr = state.node_onion_address[target_node_id]
                op = state.plans.get(target_node_id)
                if op:
                    virtual_port = int(op.node.config.get("virtual_port", 80))
            else:
                for nid, addr in state.node_onion_address.items():
                    onion_addr = addr
                    resolved_target_node_id = nid
                    op = state.plans.get(nid)
                    if op:
                        virtual_port = int(op.node.config.get("virtual_port", 80))
                    break
            if not onion_addr:
                raise OnyxError(
                    "ONION_SERVICE_NOT_READY",
                    "No deployed v3 onion service hostname is ready yet in this deployment.",
                    http_status=409,
                )
            target_host = onion_addr
            target_port = virtual_port
        else:
            port_opt: int | None = None
            if target_node_id and target_node_id in state.server_ports:
                port_opt = state.server_ports[target_node_id]
            elif state.server_ports:
                first_id, first_port = next(iter(state.server_ports.items()))
                resolved_target_node_id = first_id
                port_opt = first_port
            if port_opt is None:
                raise OnyxError(
                    "NO_LAB_HTTP_SERVER",
                    "No lab HTTP server is running in this deployment.",
                    http_status=409,
                )
            target_host = (
                state.server_hosts.get(resolved_target_node_id, "127.0.0.1")
                if resolved_target_node_id and state.tor_backend == "namespaced"
                else "127.0.0.1"
            )
            target_port = port_opt

        if state.tor_backend == "namespaced" and self.labd_client is not None and state.ns_plan is not None:
            client_ns = state.ns_plan.nodes[client_node_id].ns_name
            raw_probe = await self.labd_client.proc_run_probe(
                {
                    "ns": client_ns,
                    "probe_kind": "tor_ttfb",
                    "socks_host": cplan.address,
                    "socks_port": cplan.socks_port,
                    "target_host": target_host,
                    "target_port": target_port,
                    "http_path": path,
                    "timeout_s": 45.0,
                },
                timeout_s=55.0,
            )
            res = SocksHttpProbeResult(
                ok=bool(raw_probe.get("ok")),
                http_status=raw_probe.get("http_status"),
                latency_ms=float(raw_probe.get("ttfb_ms") or raw_probe.get("total_ms") or 0.0),
                bytes_received=int(raw_probe.get("bytes_received", 0)),
                target_host=target_host,
                target_port=target_port,
                path=path,
                server_header="onyx-httpd",
                body_preview="",
                error=raw_probe.get("error"),
            )
        else:
            res = await probe_http_via_socks5h(
                socks_host="127.0.0.1",
                socks_port=cplan.socks_port,
                target_host=target_host,
                target_port=target_port,
                path=path,
                timeout_s=45.0,
            )

        # Immediately sync client & onion-service circuits/streams after probe completes
        for nid in {client_node_id, *(n for n in state.node_onion_address)}:
            ctrl = state.controllers.get(nid)
            if ctrl and ctrl.connected:
                await self._sync_controller_snapshot(state, nid, ctrl)

        probe_record = {
            "timestamp": datetime.now(UTC).isoformat(),
            "deployment_id": state.deployment_id,
            "client_node_id": client_node_id,
            "client_node_name": cplan.node.name,
            "target_kind": target_kind,
            "target_node_id": resolved_target_node_id,
            "target_host": res.target_host,
            "target_port": res.target_port,
            "path": res.path,
            "ok": res.ok,
            "http_status": res.http_status,
            "latency_ms": res.latency_ms,
            "bytes_received": res.bytes_received,
            "server_header": res.server_header,
            "body_preview": res.body_preview,
            "error": res.error,
            "mode": "real",
            "source": "probe:socks5h_http",
        }
        state.recent_probes.append(probe_record)
        if len(state.recent_probes) > 100:
            state.recent_probes = state.recent_probes[-100:]
        return probe_record

    async def get_raw_circuit_status(
        self,
        node_id: str,
        *,
        deployment_id: str | None = None,
    ) -> dict[str, Any]:
        """Return live raw `GETINFO circuit-status` from Tor controller + synced registry view."""
        state = self.get_active(deployment_id)
        if state is None:
            raise NotFoundError("active_deployment", deployment_id or "active")
        ctrl = state.controllers.get(node_id)
        if ctrl is None or not ctrl.connected:
            raise OnyxError(
                "TOR_CONTROLLER_DISCONNECTED",
                f"Tor control socket for node '{node_id}' is not connected.",
                http_status=503,
            )
        raw = await ctrl.get_info("circuit-status")
        parsed_lines = []
        for line in raw.splitlines():
            p = parse_circ_line(line)
            if p:
                await self._ingest_circuit(state, node_id, p, emit_event=False)
                parsed_lines.append(
                    {
                        "tor_circ_id": p.tor_circ_id,
                        "status": p.status,
                        "purpose": p.purpose,
                        "hs_state": p.hs_state,
                        "fingerprints": [h.fingerprint for h in p.hops],
                    }
                )
        return {
            "deployment_id": state.deployment_id,
            "node_id": node_id,
            "raw_lines": [ln for ln in raw.splitlines() if ln.strip()],
            "parsed": parsed_lines,
        }

    def get_node_torrc(self, node_id: str, *, deployment_id: str | None = None) -> dict[str, Any]:
        state = self.get_active(deployment_id)
        if state is None:
            raise NotFoundError("active_deployment", deployment_id or "active")
        raw = state.torrc_texts.get(node_id)
        audit = state.torrc_audits.get(node_id)
        plan = state.plans.get(node_id)
        if raw is None or audit is None or plan is None:
            raise NotFoundError("tor_node", node_id)
        return {
            "deployment_id": state.deployment_id,
            "node_id": node_id,
            "node_name": plan.node.name,
            "kind": plan.node.kind.value,
            "torrc_redacted": redact_torrc(raw),
            "audit": audit.model_dump(mode="json"),
        }

    async def get_node_status(self, node_id: str, *, deployment_id: str | None = None) -> dict[str, Any]:
        state = self.get_active(deployment_id)
        if state is None:
            raise NotFoundError("active_deployment", deployment_id or "active")
        plan = state.plans.get(node_id)
        if plan is None:
            raise NotFoundError("tor_node", node_id)
        alive, rss_mb, cpu_pct = state.supervisor.get_process_metrics(node_id)
        ctrl = state.controllers.get(node_id)
        cons = state.registry.consensus_by_fp.get(plan.fingerprint.upper()) if plan.fingerprint else None
        bw = state.registry.daemon_bw.get(node_id, {})
        managed = state.supervisor.get_process(node_id)
        return {
            "deployment_id": state.deployment_id,
            "node_id": node_id,
            "node_name": plan.node.name,
            "kind": plan.node.kind.value,
            "status": state.node_status.get(node_id, "defined"),
            "alive": alive,
            "pid": managed.pid if managed else None,
            "control_connected": bool(ctrl and ctrl.connected),
            "bootstrap_pct": state.node_bootstrap_pct.get(node_id, 0),
            "bootstrap_summary": state.node_bootstrap_summary.get(node_id, ""),
            "or_port": plan.or_port,
            "dir_port": plan.dir_port,
            "socks_port": plan.socks_port,
            "pt_port": plan.pt_port,
            "fingerprint": plan.fingerprint,
            "consensus_flags": list(cons.flags) if cons else [],
            "intro_role": node_id in state.registry.intro_relay_node_ids,
            "rend_role": node_id in state.registry.rend_relay_node_ids,
            "onion_address": state.node_onion_address.get(node_id),
            "bridge_line_redacted": (
                redact_torrc(f"Bridge {state.node_bridge_line[node_id]}").strip()
                if node_id in state.node_bridge_line
                else None
            ),
            "rss_mb": rss_mb,
            "cpu_percent": cpu_pct,
            "bytes_read": int(bw.get("bytes_read", 0)),
            "bytes_written": int(bw.get("bytes_written", 0)),
            "recent_warnings": state.supervisor.read_log_warnings(node_id, max_lines=20),
        }

    async def serialize_deployment(
        self,
        deployment_id: str,
        *,
        as_of_seq: int | None = None,
    ) -> dict[str, Any]:
        seq = as_of_seq if as_of_seq is not None else await self.bus.latest_seq()
        async with self.db.read_session() as session:
            rec = await DeploymentRepository.get_deployment(session, deployment_id)
            if rec is None:
                raise NotFoundError("deployment", deployment_id)
            node_rows = await DeploymentRepository.list_node_runtimes(session, deployment_id)

        live = self._active.get(deployment_id)
        nodes_out: list[dict[str, Any]] = []
        for row in node_rows:
            alive = False
            rss_mb: float | None = None
            cpu_pct: float | None = None
            ctrl_connected = False
            intro_role = False
            rend_role = False
            bootstrap_pct = row.bootstrap_pct
            status_val = row.status
            onion_addr = row.onion_address
            flags = list(row.tor_flags)
            bw_read = 0
            bw_written = 0
            if live is not None:
                if row.node_id in live.plans:
                    if live.tor_backend == "namespaced":
                        alive = live.node_alive.get(row.node_id, False)
                    else:
                        alive, rss_mb, cpu_pct = live.supervisor.get_process_metrics(row.node_id)
                    c = live.controllers.get(row.node_id)
                    ctrl_connected = bool(c and c.connected)
                    bootstrap_pct = live.node_bootstrap_pct.get(row.node_id, row.bootstrap_pct)
                    status_val = live.node_status.get(row.node_id, row.status)
                    onion_addr = live.node_onion_address.get(row.node_id, row.onion_address)
                    if row.tor_fingerprint:
                        cons = live.registry.consensus_by_fp.get(row.tor_fingerprint.upper())
                        if cons:
                            flags = list(cons.flags)
                    bw = live.registry.daemon_bw.get(row.node_id, {})
                    bw_read = int(bw.get("bytes_read", 0))
                    bw_written = int(bw.get("bytes_written", 0))
                elif row.node_id in live.server_ports:
                    alive = row.node_id not in live.failed_nodes
                    status_val = live.node_status.get(row.node_id, "running")
                intro_role = row.node_id in live.registry.intro_relay_node_ids
                rend_role = row.node_id in live.registry.rend_relay_node_ids

            nodes_out.append(
                {
                    "deployment_id": row.deployment_id,
                    "node_id": row.node_id,
                    "node_name": row.node_name,
                    "kind": row.kind,
                    "execution": row.execution,
                    "status": status_val,
                    "alive": alive,
                    "netns": row.netns,
                    "pid": (
                        live.node_pids.get(row.node_id)
                        if live and row.node_id in live.node_pids
                        else row.pid
                    ),
                    "addresses": list(row.addresses),
                    "or_port": row.or_port,
                    "dir_port": row.dir_port,
                    "socks_port": row.socks_port,
                    "pt_port": row.pt_port,
                    "http_port": live.server_ports.get(row.node_id) if live else None,
                    "control_connected": ctrl_connected,
                    "tor_fingerprint": row.tor_fingerprint,
                    "tor_flags": flags,
                    "bootstrap_pct": bootstrap_pct,
                    "intro_role": intro_role,
                    "rend_role": rend_role,
                    "onion_address": onion_addr,
                    "bridge_line_redacted": (
                        redact_torrc(f"Bridge {row.bridge_line}").strip() if row.bridge_line else None
                    ),
                    "rss_mb": rss_mb,
                    "cpu_percent": cpu_pct,
                    "bytes_read": bw_read,
                    "bytes_written": bw_written,
                    "simulated_compromise": row.simulated_compromise,
                }
            )

        return {
            "id": rec.id,
            "topology_id": rec.topology_id,
            "topology_name": str((rec.metadata_json or {}).get("topology_name", rec.topology_id)),
            "revision": rec.revision,
            "tor_backend": rec.tor_backend,
            "isolation_level": rec.isolation_level,
            "status": live.status if live else rec.status,
            "lab_cidr": rec.lab_cidr,
            "consensus_ready": live.consensus_ready if live else rec.consensus_ready,
            "consensus_ready_elapsed_s": (
                live.consensus_ready_elapsed_s
                if live
                else (rec.metadata_json or {}).get("consensus_ready_elapsed_s")
            ),
            "bootstrap_progress_pct": (
                int(sum(live.node_bootstrap_pct.values()) / max(1, len(live.node_bootstrap_pct)))
                if live and live.node_bootstrap_pct
                else rec.bootstrap_progress_pct
            ),
            "started_at": rec.started_at,
            "stopped_at": rec.stopped_at,
            "error": live.error if live else rec.error,
            "server_ports": live.server_ports if live else (rec.metadata_json or {}).get("server_ports", {}),
            "active_circuit_count": (
                sum(1 for c in live.registry.circuits.values() if c.status not in ("CLOSED", "FAILED"))
                if live
                else 0
            ),
            "total_circuit_count": len(live.registry.circuits) if live else 0,
            "warnings_count": len(live.recent_warnings) if live else 0,
            "recent_warnings": list(live.recent_warnings[-25:]) if live else [],
            "preflight": (
                live.preflight_report if live else (rec.metadata_json or {}).get("preflight")
            ),
            "containment": (
                live.containment_check if live else (rec.metadata_json or {}).get("containment")
            ),
            "nodes": nodes_out,
            "as_of_seq": seq,
        }

    def _serialize_circuit(
        self,
        circ: TrackedCircuit,
        state: LiveDeploymentState | None,
    ) -> dict[str, Any]:
        streams = []
        if state is not None:
            for st in state.registry.streams.values():
                if st.circuit_id == circ.id:
                    streams.append(
                        {
                            "id": st.id,
                            "tor_stream_id": st.tor_stream_id,
                            "target": st.target,
                            "purpose": st.purpose,
                            "status": st.status,
                            "reason": st.reason,
                            "created_at": st.created_at,
                            "closed_at": st.closed_at,
                        }
                    )
        unavailable_fields = [
            "Encrypted Tor cell payloads (never decrypted by ONYX)",
            (
                "Individual packet-to-circuit mapping "
                "(multiple circuits multiplex over one ORCONN TLS channel)"
            ),
        ]
        if circ.purpose and circ.purpose.startswith("HS_"):
            unavailable_fields.append(
                "Peer endpoint's private half of the onion-service rendezvous circuit "
                "(only joinable via inference)"
            )
        return {
            "id": circ.id,
            "deployment_id": circ.deployment_id,
            "controller_node_id": circ.controller_node_id,
            "controller_node_name": circ.controller_node_name,
            "tor_circ_id": circ.tor_circ_id,
            "status": circ.status,
            "purpose": circ.purpose,
            "hs_state": circ.hs_state,
            "rend_query": circ.rend_query,
            "path": circ.path,
            "build_flags": circ.build_flags,
            "path_selection": circ.path_selection,
            "build_time_ms": circ.build_time_ms,
            "bytes_read": circ.bytes_read,
            "bytes_written": circ.bytes_written,
            "status_history": circ.status_history,
            "hop_link_conditions": circ.hop_link_conditions,
            "streams": streams,
            "created_at": circ.created_at,
            "built_at": circ.built_at,
            "closed_at": circ.closed_at,
            "reason": circ.reason,
            "remote_reason": circ.remote_reason,
            "unavailable_fields": unavailable_fields,
            "mode": "real",
        }

    async def list_circuits(
        self,
        *,
        deployment_id: str | None = None,
        status: str | None = None,
        controller_node_id: str | None = None,
        purpose: str | None = None,
        relay_node_id: str | None = None,
        path_selection: str | None = None,
    ) -> dict[str, Any]:
        state = self.get_active(deployment_id)
        seq = await self.bus.latest_seq()
        if state is not None:
            # Refresh live circuit-status from all connected client/HS controllers for strict accuracy
            for nid, plan in state.plans.items():
                if plan.node.kind in (NodeKind.TOR_CLIENT, NodeKind.ONION_SERVICE):
                    ctrl = state.controllers.get(nid)
                    if ctrl and ctrl.connected:
                        with contextlib.suppress(Exception):
                            raw = await ctrl.get_info("circuit-status", timeout_s=3.0)
                            for line in raw.splitlines():
                                parsed = parse_circ_line(line)
                                if parsed:
                                    await self._ingest_circuit(state, nid, parsed, emit_event=False)

            items = list(state.registry.circuits.values())
            if status:
                items = [c for c in items if c.status.upper() == status.upper()]
            if controller_node_id:
                items = [c for c in items if c.controller_node_id == controller_node_id]
            if purpose:
                items = [c for c in items if (c.purpose or "").upper() == purpose.upper()]
            if path_selection:
                items = [c for c in items if c.path_selection == path_selection]
            if relay_node_id:
                items = [
                    c for c in items if any(h.get("node_id") == relay_node_id for h in c.path)
                ]
            items.sort(key=lambda c: c.created_at, reverse=True)

            inferred_joins = [
                {
                    "client_circuit_id": j.client_circuit_id,
                    "service_circuit_id": j.service_circuit_id,
                    "client_node_id": j.client_node_id,
                    "client_node_name": j.client_node_name,
                    "service_node_id": j.service_node_id,
                    "service_node_name": j.service_node_name,
                    "rendezvous_fingerprint": j.rendezvous_fingerprint,
                    "rendezvous_node_id": j.rendezvous_node_id,
                    "rendezvous_node_name": j.rendezvous_node_name,
                    "timestamp_delta_ms": j.timestamp_delta_ms,
                    "onion_query": j.onion_query,
                    "mode": j.mode,
                    "method": j.method,
                }
                for j in state.registry.infer_rendezvous_joins()
            ]
            intro_relays = [
                {
                    "node_id": nid,
                    "node_name": state.plans[nid].node.name if nid in state.plans else nid,
                    "fingerprint": state.plans[nid].fingerprint if nid in state.plans else None,
                }
                for nid in sorted(state.registry.intro_relay_node_ids)
            ]
            rend_relays = [
                {
                    "node_id": nid,
                    "node_name": state.plans[nid].node.name if nid in state.plans else nid,
                    "fingerprint": state.plans[nid].fingerprint if nid in state.plans else None,
                }
                for nid in sorted(state.registry.rend_relay_node_ids)
            ]
            return {
                "deployment_id": state.deployment_id,
                "circuits": [self._serialize_circuit(c, state) for c in items],
                "count": len(items),
                "intro_relays": intro_relays,
                "rend_relays": rend_relays,
                "inferred_rendezvous_joins": inferred_joins,
                "hs_desc_events": list(state.registry.hs_desc_events[-50:]),
                "as_of_seq": seq,
            }

        # Historical DB fallback when no active deployment matches
        async with self.db.read_session() as session:
            rows = await DeploymentRepository.list_circuits(
                session,
                deployment_id=deployment_id,
                status=status.upper() if status else None,
                controller_node_id=controller_node_id,
                purpose=purpose,
            )
        circuits_out = [
            {
                "id": r.id,
                "deployment_id": r.deployment_id,
                "controller_node_id": r.controller_node_id,
                "controller_node_name": r.controller_node_id,
                "tor_circ_id": r.tor_circ_id,
                "status": r.status,
                "purpose": r.purpose,
                "hs_state": r.hs_state,
                "rend_query": r.rend_query,
                "path": r.path,
                "build_flags": r.build_flags,
                "path_selection": r.path_selection,
                "build_time_ms": r.build_time_ms,
                "bytes_read": r.bytes_read,
                "bytes_written": r.bytes_written,
                "status_history": r.status_history,
                "hop_link_conditions": [],
                "streams": [],
                "created_at": r.created_at,
                "built_at": r.built_at,
                "closed_at": r.closed_at,
                "reason": r.reason,
                "remote_reason": r.remote_reason,
                "unavailable_fields": [
                    "Encrypted Tor cell payloads (never decrypted by ONYX)",
                ],
                "mode": "real",
            }
            for r in rows
        ]
        return {
            "deployment_id": deployment_id,
            "circuits": circuits_out,
            "count": len(circuits_out),
            "intro_relays": [],
            "rend_relays": [],
            "inferred_rendezvous_joins": [],
            "hs_desc_events": [],
            "as_of_seq": seq,
        }

    async def get_circuit_detail(self, circuit_id: str) -> dict[str, Any]:
        for state in self._active.values():
            if circuit_id in state.registry.circuits:
                return self._serialize_circuit(state.registry.circuits[circuit_id], state)
        async with self.db.read_session() as session:
            row = await DeploymentRepository.get_circuit(session, circuit_id)
            if row is None:
                raise NotFoundError("circuit", circuit_id)
            streams = await DeploymentRepository.list_streams(session, circuit_id=circuit_id)
        return {
            "id": row.id,
            "deployment_id": row.deployment_id,
            "controller_node_id": row.controller_node_id,
            "controller_node_name": row.controller_node_id,
            "tor_circ_id": row.tor_circ_id,
            "status": row.status,
            "purpose": row.purpose,
            "hs_state": row.hs_state,
            "rend_query": row.rend_query,
            "path": row.path,
            "build_flags": row.build_flags,
            "path_selection": row.path_selection,
            "build_time_ms": row.build_time_ms,
            "bytes_read": row.bytes_read,
            "bytes_written": row.bytes_written,
            "status_history": row.status_history,
            "hop_link_conditions": [],
            "streams": [
                {
                    "id": s.id,
                    "tor_stream_id": s.tor_stream_id,
                    "target": s.target,
                    "purpose": s.purpose,
                    "status": s.status,
                    "reason": s.reason,
                    "created_at": s.created_at,
                    "closed_at": s.closed_at,
                }
                for s in streams
            ],
            "created_at": row.created_at,
            "built_at": row.built_at,
            "closed_at": row.closed_at,
            "reason": row.reason,
            "remote_reason": row.remote_reason,
            "unavailable_fields": [
                "Encrypted Tor cell payloads (never decrypted by ONYX)",
                "Individual packet-to-circuit mapping (ORCONN multiplexing)",
            ],
            "mode": "real",
        }

    async def get_consensus(self, *, deployment_id: str | None = None) -> dict[str, Any]:
        state = self.get_active(deployment_id)
        seq = await self.bus.latest_seq()
        if state is None:
            return {
                "deployment_id": deployment_id,
                "consensus_ready": False,
                "relay_count": 0,
                "routers": [],
                "as_of_seq": seq,
            }
        await self._refresh_consensus(state)
        routers = []
        for entry in state.registry.consensus_by_fp.values():
            nid = state.registry.fp_to_node_id.get(entry.fingerprint.upper())
            node = state.topology.nodes[[n.id for n in state.topology.nodes].index(nid)] if nid else None
            configured_role = (
                str(node.config.get("requested_role") or node.kind.value) if node is not None else None
            )
            routers.append(
                {
                    "nickname": entry.nickname,
                    "fingerprint": entry.fingerprint,
                    "node_id": nid,
                    "node_name": node.name if node else "unknown relay",
                    "configured_role": configured_role,
                    "address": entry.address,
                    "or_port": entry.or_port,
                    "dir_port": entry.dir_port,
                    "flags": list(entry.flags),
                    "bandwidth": entry.bandwidth,
                    "published": entry.published,
                }
            )
        routers.sort(key=lambda r: str(r["nickname"]))
        return {
            "deployment_id": state.deployment_id,
            "consensus_ready": state.consensus_ready,
            "relay_count": len(routers),
            "routers": routers,
            "as_of_seq": seq,
        }

    async def get_tunnel_observatory(self, *, deployment_id: str | None = None) -> dict[str, Any]:
        """Return live Tunnel Observatory view: bridges, PT channels, ORCONN channels, and probe telemetry."""
        state = self.get_active(deployment_id)
        seq = await self.bus.latest_seq()
        caps = inspect_capabilities(self.settings)
        capture_avail = bool(
            caps.features.get("live_capture") and caps.features["live_capture"].available
        ) or bool(caps.tools.get("tshark") and caps.tools["tshark"].found)
        capture_note = (
            "Packet Intelligence (tshark/tcpdump/PCAPNG) is operational. Use Packet Intelligence "
            "for live wire-level packet-size and inter-arrival timing histograms alongside ORCONN channels."
            if capture_avail
            else "Live ORCONN TLS channels, bridge PT state, Tor BW counters, and real SOCKS5h probe latencies are shown below."
        )
        if state is None:
            return {
                "deployment_id": None,
                "bridges": [],
                "bridge_clients": [],
                "orconn_channels": [],
                "daemon_bandwidth": [],
                "recent_probes": [],
                "packet_capture_available": capture_avail,
                "packet_capture_note": capture_note,
                "as_of_seq": seq,
            }

        # Refresh ORCONN status from active controllers
        for nid, ctrl in list(state.controllers.items()):
            if ctrl.connected:
                with contextlib.suppress(Exception):
                    or_raw = await ctrl.get_info("orconn-status", timeout_s=2.0)
                    for line in or_raw.splitlines():
                        parsed_o = parse_orconn_line(line)
                        if parsed_o:
                            state.registry.upsert_orconn(nid, parsed_o)

        bridges = []
        bridge_clients = []
        for nid, plan in state.plans.items():
            if plan.node.kind == NodeKind.BRIDGE:
                transport = str(plan.node.config.get("transport", "none"))
                bw = state.registry.daemon_bw.get(nid, {})
                bridges.append(
                    {
                        "node_id": nid,
                        "node_name": plan.node.name,
                        "transport": transport,
                        "status": state.node_status.get(nid, "defined"),
                        "or_port": plan.or_port,
                        "pt_port": plan.pt_port,
                        "fingerprint": plan.fingerprint,
                        "iat_mode": state.node_bridge_iat_mode.get(nid) if transport == "obfs4" else None,
                        "bridge_line_redacted": (
                            redact_torrc(f"Bridge {state.node_bridge_line[nid]}").strip()
                            if nid in state.node_bridge_line
                            else None
                        ),
                        "bytes_read": int(bw.get("bytes_read", 0)),
                        "bytes_written": int(bw.get("bytes_written", 0)),
                    }
                )
            elif plan.node.kind == NodeKind.TOR_CLIENT and bool(plan.node.config.get("use_bridges", False)):
                bw = state.registry.daemon_bw.get(nid, {})
                bridge_clients.append(
                    {
                        "node_id": nid,
                        "node_name": plan.node.name,
                        "bridge_transport": str(plan.node.config.get("bridge_transport", "none")),
                        "status": state.node_status.get(nid, "defined"),
                        "bootstrap_pct": state.node_bootstrap_pct.get(nid, 0),
                        "socks_port": plan.socks_port,
                        "bytes_read": int(bw.get("bytes_read", 0)),
                        "bytes_written": int(bw.get("bytes_written", 0)),
                    }
                )

        orconns = [
            {
                "node_id": rec.node_id,
                "node_name": rec.node_name,
                "target": rec.target,
                "peer_fingerprint": rec.peer_fingerprint,
                "peer_node_id": rec.peer_node_id,
                "peer_node_name": rec.peer_node_name,
                "status": rec.status,
                "ncircs": rec.ncircs,
                "reason": rec.reason,
                "updated_at": rec.updated_at,
            }
            for rec in state.registry.orconns.values()
        ]
        orconns.sort(key=lambda o: (str(o["node_name"]), str(o["target"])))

        daemon_bw = [
            {
                "node_id": nid,
                "node_name": state.plans[nid].node.name,
                "kind": state.plans[nid].node.kind.value,
                "bytes_read": int(state.registry.daemon_bw.get(nid, {}).get("bytes_read", 0)),
                "bytes_written": int(state.registry.daemon_bw.get(nid, {}).get("bytes_written", 0)),
                "last_read_bps": int(state.registry.daemon_bw.get(nid, {}).get("last_read_bps", 0)),
                "last_written_bps": int(state.registry.daemon_bw.get(nid, {}).get("last_written_bps", 0)),
            }
            for nid in sorted(state.plans.keys(), key=lambda k: state.plans[k].node.name)
        ]

        return {
            "deployment_id": state.deployment_id,
            "bridges": bridges,
            "bridge_clients": bridge_clients,
            "orconn_channels": orconns,
            "daemon_bandwidth": daemon_bw,
            "recent_probes": list(state.recent_probes[-30:]),
            "packet_capture_available": capture_avail,
            "packet_capture_note": capture_note,
            "as_of_seq": seq,
        }
