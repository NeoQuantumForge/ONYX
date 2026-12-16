"""Canonical Pydantic response schemas for OpenAPI contract generation."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.core.config import ResourceProfile
from app.core.event_types import EventEnvelope
from app.experiments.preflight import PreflightCheckResult
from app.infrastructure.capabilities import CapabilityReport, ToolProbe
from app.infrastructure.chutney.adapter import ChutneyStatus
from app.infrastructure.tor.torrc import TorrcAuditReport
from app.monitoring.resources import AdmissionBudget, ResourceSnapshot
from app.network.links import LinkConditions, LinkKind, LinkModel
from app.network.nodes import GeoPosition, NodeLayout, NodeModel
from app.network.topology import TopologyExportDocument, TopologyModel, TorBackend
from app.network.validation import TopologyValidationReport, ValidationIssue
from app.protocols.registry import Execution, NodeKind
from app.protocols.transports import PluggableTransportSpec
from app.protocols.validation import (
    BridgeLineValidationReport,
    TorOptionSpec,
    TorOptionsValidationReport,
)
from app.protocols.webtunnel import LabCaSummary, WebTunnelOfflinePlan


class DatabaseHealthResponse(BaseModel):
    ok: bool
    dialect: str
    journal_mode: str | None = None
    latency_ms: float


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    timestamp: datetime
    uptime_s: float
    runtime_fstype: str
    active_profile: ResourceProfile
    database: DatabaseHealthResponse
    as_of_seq: int


class CapabilityReportResponse(CapabilityReport):
    as_of_seq: int


class ResourceSnapshotResponse(ResourceSnapshot):
    as_of_seq: int


class EnvironmentSnapshotResponse(BaseModel):
    os: str
    kernel: str
    platform: str
    architecture: str
    python_version: str
    deployment: str
    env: str
    profile: ResourceProfile
    lab_cidr: str
    chutney_configured: bool
    capture_default_snaplen: int
    analysis_workers: int
    analysis_threads: int
    as_of_seq: int


class EventBusDiagnostics(BaseModel):
    stored_events: int
    published_since_boot: int
    active_event_subscribers: int
    active_metric_subscribers: int
    overflow_disconnects: int
    metrics_batches_sent: int


class DatabaseDiagnosticsResponse(BaseModel):
    dialect: str
    write_count: int
    avg_write_ms: float
    max_write_ms: float


class JobRunnerDiagnostics(BaseModel):
    max_workers: int
    threads_per_worker: int
    active_jobs: int
    reconciled_orphans_on_boot: int


class SamplerDiagnostics(BaseModel):
    active_profile: ResourceProfile
    interval_s: float
    running: bool


class DiagnosticsSnapshotResponse(BaseModel):
    as_of_seq: int
    event_bus: EventBusDiagnostics
    database: DatabaseDiagnosticsResponse
    jobs: JobRunnerDiagnostics
    sampler: SamplerDiagnostics


class ProfileUpdateResponse(BaseModel):
    profile: ResourceProfile
    admission: AdmissionBudget
    as_of_seq: int


class PanicResponse(BaseModel):
    status: Literal["halted"]
    stopped_jobs: int
    labd_notified: bool
    event_seq: int
    as_of_seq: int


class TokenExchangeResponse(BaseModel):
    authenticated: bool
    actor: str
    csrf_token: str


class TokenRotateResponse(BaseModel):
    rotated: bool
    authenticated: bool
    actor: str
    csrf_token: str
    token_file_hint: str


class LogoutResponse(BaseModel):
    authenticated: bool


class EventsListResponse(BaseModel):
    events: list[EventEnvelope]
    count: int
    as_of_seq: int


# --- Phase 4: Network Architect / Topology API Schemas ---


class TopologySummaryResponse(BaseModel):
    id: str
    name: str
    description: str
    version: int
    tor_backend: TorBackend
    lab_cidr: str
    node_count: int
    link_count: int
    latest_revision: int | None = None
    created_at: datetime
    updated_at: datetime


class TopologyListResponse(BaseModel):
    topologies: list[TopologySummaryResponse]
    count: int
    as_of_seq: int


class TopologyRevisionSummary(BaseModel):
    revision: int
    label: str | None = None
    sha256: str
    created_at: datetime


class TopologyRevisionDetailResponse(BaseModel):
    topology_id: str
    revision: int
    label: str | None = None
    sha256: str
    document: TopologyExportDocument
    created_at: datetime
    as_of_seq: int


class TopologyRevisionListResponse(BaseModel):
    topology_id: str
    revisions: list[TopologyRevisionSummary]
    count: int
    as_of_seq: int


class TopologyResponse(BaseModel):
    topology: TopologyModel
    revisions: list[TopologyRevisionSummary] = Field(default_factory=list)
    document_sha256: str
    as_of_seq: int


class TopologyDeleteResponse(BaseModel):
    deleted: bool
    topology_id: str
    as_of_seq: int


class NodeMutationResponse(BaseModel):
    topology_id: str
    version: int
    node: NodeModel
    as_of_seq: int


class NodeDeleteResponse(BaseModel):
    topology_id: str
    version: int
    deleted_node_id: str
    deleted_link_ids: list[str]
    as_of_seq: int


class LinkMutationResponse(BaseModel):
    topology_id: str
    version: int
    link: LinkModel
    as_of_seq: int


class LinkDeleteResponse(BaseModel):
    topology_id: str
    version: int
    deleted_link_id: str
    as_of_seq: int


class TopologyValidationResponse(TopologyValidationReport):
    as_of_seq: int


class TopologyImportResponse(BaseModel):
    topology: TopologyModel
    document_sha256: str
    as_of_seq: int


class NodeCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    kind: NodeKind
    execution: Execution | None = None
    config: dict[str, Any] = Field(default_factory=dict)
    layout: NodeLayout = Field(default_factory=NodeLayout)
    tags: list[str] = Field(default_factory=list)
    adversary_profile_id: str | None = None


class NodeUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    kind: NodeKind | None = None
    execution: Execution | None = None
    config: dict[str, Any] | None = None
    layout: NodeLayout | None = None
    tags: list[str] | None = None
    adversary_profile_id: str | None = None


class LinkCreateRequest(BaseModel):
    a: str = Field(min_length=1)
    b: str = Field(min_length=1)
    kind: LinkKind = "wan"
    conditions: LinkConditions = Field(default_factory=LinkConditions)


class LinkUpdateRequest(BaseModel):
    kind: LinkKind | None = None
    conditions: LinkConditions | None = None


class InitialNodeInput(NodeCreateRequest):
    id: str | None = None


class TopologyCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    description: str = Field(default="", max_length=2000)
    tor_backend: TorBackend = "namespaced"
    lab_cidr: str | None = None
    nodes: list[InitialNodeInput] = Field(default_factory=list)
    links: list[LinkCreateRequest] = Field(default_factory=list)


class TopologyUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=2000)
    tor_backend: TorBackend | None = None
    lab_cidr: str | None = None


class TopologyRevisionCreateRequest(BaseModel):
    label: str | None = Field(default=None, max_length=128)


class TopologyDuplicateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)


class TopologyImportRequest(BaseModel):
    format: Literal["json", "yaml"] = "json"
    content: str = Field(min_length=2)
    name: str | None = Field(default=None, min_length=1, max_length=128)


# --- Phase 6: Deployments, Tor Infrastructure, Circuit Explorer, Protocol Lab & Tunnel Observatory ---


class DeploymentCreateRequest(BaseModel):
    topology_id: str = Field(min_length=1, max_length=64)
    revision: int | None = Field(default=None, ge=1)


class DeploymentNodeRuntimeResponse(BaseModel):
    deployment_id: str
    node_id: str
    node_name: str
    kind: str
    execution: str
    status: str
    alive: bool
    netns: str | None = None
    pid: int | None = None
    addresses: list[str] = Field(default_factory=list)
    or_port: int | None = None
    dir_port: int | None = None
    socks_port: int | None = None
    pt_port: int | None = None
    http_port: int | None = None
    control_connected: bool = False
    tor_fingerprint: str | None = None
    tor_flags: list[str] = Field(default_factory=list)
    bootstrap_pct: int = 0
    intro_role: bool = False
    rend_role: bool = False
    onion_address: str | None = None
    bridge_line_redacted: str | None = None
    rss_mb: float | None = None
    cpu_percent: float | None = None
    bytes_read: int = 0
    bytes_written: int = 0
    simulated_compromise: bool = False


class TorLogWarningEntry(BaseModel):
    timestamp: str
    node_id: str
    node_name: str
    level: str
    message: str


class DeploymentDetailResponse(BaseModel):
    id: str
    topology_id: str
    topology_name: str
    revision: int
    tor_backend: str
    isolation_level: str
    status: str
    lab_cidr: str
    consensus_ready: bool
    consensus_ready_elapsed_s: float | None = None
    bootstrap_progress_pct: int
    started_at: datetime
    stopped_at: datetime | None = None
    error: str | None = None
    server_ports: dict[str, int] = Field(default_factory=dict)
    active_circuit_count: int = 0
    total_circuit_count: int = 0
    warnings_count: int = 0
    recent_warnings: list[TorLogWarningEntry] = Field(default_factory=list)
    preflight: dict[str, Any] | None = None
    containment: dict[str, Any] | None = None
    nodes: list[DeploymentNodeRuntimeResponse] = Field(default_factory=list)
    as_of_seq: int


class DeploymentSummaryResponse(BaseModel):
    id: str
    topology_id: str
    topology_name: str
    revision: int
    tor_backend: str
    isolation_level: str
    status: str
    consensus_ready: bool
    bootstrap_progress_pct: int
    started_at: datetime
    stopped_at: datetime | None = None
    error: str | None = None


class DeploymentListResponse(BaseModel):
    deployments: list[DeploymentSummaryResponse]
    active_deployment_id: str | None = None
    count: int
    as_of_seq: int


class DeploymentNodesListResponse(BaseModel):
    deployment_id: str
    nodes: list[DeploymentNodeRuntimeResponse]
    count: int
    as_of_seq: int


class NodeRestartResponse(BaseModel):
    restarted: bool
    node_id: str
    pid: int
    as_of_seq: int


class TorInstallationResponse(BaseModel):
    tor: ToolProbe
    tor_gencert: ToolProbe
    obfs4proxy: ToolProbe
    lyrebird: ToolProbe
    webtunnel: ToolProbe
    snowflake_client: ToolProbe
    chutney: ChutneyStatus
    control_client: str
    stem_installed: bool
    stem_version: str | None = None
    runtime_posix_ok: bool
    as_of_seq: int


class TorNodeStatusResponse(BaseModel):
    deployment_id: str
    node_id: str
    node_name: str
    kind: str
    status: str
    alive: bool
    netns: str | None = None
    pid: int | None = None
    control_connected: bool
    bootstrap_pct: int
    bootstrap_summary: str
    or_port: int | None = None
    dir_port: int | None = None
    socks_port: int | None = None
    pt_port: int | None = None
    fingerprint: str | None = None
    consensus_flags: list[str] = Field(default_factory=list)
    intro_role: bool = False
    rend_role: bool = False
    onion_address: str | None = None
    bridge_line_redacted: str | None = None
    rss_mb: float | None = None
    cpu_percent: float | None = None
    bytes_read: int = 0
    bytes_written: int = 0
    recent_warnings: list[str] = Field(default_factory=list)
    as_of_seq: int


class TorNodeTorrcResponse(BaseModel):
    deployment_id: str
    node_id: str
    node_name: str
    kind: str
    torrc_redacted: str
    audit: TorrcAuditReport
    as_of_seq: int


class CircuitHopResponse(BaseModel):
    fingerprint: str
    node_id: str | None = None
    node_name: str
    nickname: str | None = None
    kind: str | None = None
    configured_role: str | None = None
    flags: list[str] = Field(default_factory=list)
    unknown_relay: bool = False


class CircuitStatusHistoryEntry(BaseModel):
    status: str
    ts: str
    reason: str | None = None


class CircuitStreamSummary(BaseModel):
    id: str
    tor_stream_id: str
    target: str
    purpose: str | None = None
    status: str
    reason: str | None = None
    created_at: datetime
    closed_at: datetime | None = None


class CircuitDetailResponse(BaseModel):
    id: str
    deployment_id: str
    controller_node_id: str
    controller_node_name: str
    tor_circ_id: str
    status: str
    purpose: str | None = None
    hs_state: str | None = None
    rend_query: str | None = None
    path: list[CircuitHopResponse] = Field(default_factory=list)
    build_flags: list[str] = Field(default_factory=list)
    path_selection: str = "default"
    build_time_ms: float | None = None
    bytes_read: int = 0
    bytes_written: int = 0
    status_history: list[CircuitStatusHistoryEntry] = Field(default_factory=list)
    hop_link_conditions: list[dict[str, Any]] = Field(default_factory=list)
    streams: list[CircuitStreamSummary] = Field(default_factory=list)
    created_at: datetime
    built_at: datetime | None = None
    closed_at: datetime | None = None
    reason: str | None = None
    remote_reason: str | None = None
    unavailable_fields: list[str] = Field(default_factory=list)
    mode: Literal["real"] = "real"


class OnionRoleRelaySummary(BaseModel):
    node_id: str
    node_name: str
    fingerprint: str | None = None


class InferredRendezvousJoinResponse(BaseModel):
    client_circuit_id: str
    service_circuit_id: str
    client_node_id: str
    client_node_name: str
    service_node_id: str
    service_node_name: str
    rendezvous_fingerprint: str
    rendezvous_node_id: str | None = None
    rendezvous_node_name: str
    timestamp_delta_ms: float
    onion_query: str | None = None
    mode: Literal["inferred"] = "inferred"
    method: str


class CircuitListResponse(BaseModel):
    deployment_id: str | None = None
    circuits: list[CircuitDetailResponse] = Field(default_factory=list)
    count: int = 0
    intro_relays: list[OnionRoleRelaySummary] = Field(default_factory=list)
    rend_relays: list[OnionRoleRelaySummary] = Field(default_factory=list)
    inferred_rendezvous_joins: list[InferredRendezvousJoinResponse] = Field(default_factory=list)
    hs_desc_events: list[dict[str, Any]] = Field(default_factory=list)
    as_of_seq: int


class DirectedCircuitCreateRequest(BaseModel):
    deployment_id: str | None = None
    controller_node_id: str = Field(min_length=1, max_length=64)
    hop_node_ids: list[str] = Field(min_length=1, max_length=8)
    purpose: Literal["general", "controller"] = "general"


class StreamItemResponse(BaseModel):
    id: str
    deployment_id: str
    controller_node_id: str
    controller_node_name: str
    circuit_id: str | None = None
    tor_circ_id: str | None = None
    tor_stream_id: str
    target: str
    purpose: str | None = None
    status: str
    reason: str | None = None
    created_at: datetime
    updated_at: datetime
    closed_at: datetime | None = None


class StreamListResponse(BaseModel):
    deployment_id: str | None = None
    streams: list[StreamItemResponse] = Field(default_factory=list)
    count: int = 0
    as_of_seq: int


class ConsensusRouterResponse(BaseModel):
    nickname: str
    fingerprint: str
    node_id: str | None = None
    node_name: str
    configured_role: str | None = None
    address: str
    or_port: int
    dir_port: int
    flags: list[str] = Field(default_factory=list)
    bandwidth: int | None = None
    published: str


class ConsensusResponse(BaseModel):
    deployment_id: str | None = None
    consensus_ready: bool
    relay_count: int
    routers: list[ConsensusRouterResponse] = Field(default_factory=list)
    as_of_seq: int


class TorNewnymResponse(BaseModel):
    ok: bool
    deployment_id: str
    node_id: str
    as_of_seq: int


class SocksProbeRequest(BaseModel):
    deployment_id: str | None = None
    client_node_id: str = Field(min_length=1, max_length=64)
    target_kind: Literal["exit_http", "onion_service"] = "exit_http"
    target_node_id: str | None = None
    path: str = Field(default="/", max_length=256)


class SocksProbeResponse(BaseModel):
    timestamp: str
    deployment_id: str
    client_node_id: str
    client_node_name: str
    target_kind: str
    target_node_id: str | None = None
    target_host: str
    target_port: int
    path: str
    ok: bool
    http_status: int | None = None
    latency_ms: float
    bytes_received: int
    server_header: str | None = None
    body_preview: str
    error: str | None = None
    mode: Literal["real"] = "real"
    source: str
    as_of_seq: int


class RawCircuitStatusResponse(BaseModel):
    deployment_id: str
    node_id: str
    raw_lines: list[str] = Field(default_factory=list)
    parsed: list[dict[str, Any]] = Field(default_factory=list)
    as_of_seq: int


class TunnelBridgeEntry(BaseModel):
    node_id: str
    node_name: str
    transport: str
    status: str
    or_port: int | None = None
    pt_port: int | None = None
    fingerprint: str | None = None
    iat_mode: str | None = None
    bridge_line_redacted: str | None = None
    bytes_read: int = 0
    bytes_written: int = 0


class TunnelBridgeClientEntry(BaseModel):
    node_id: str
    node_name: str
    bridge_transport: str
    status: str
    bootstrap_pct: int
    socks_port: int | None = None
    bytes_read: int = 0
    bytes_written: int = 0


class TunnelOrconnEntry(BaseModel):
    node_id: str
    node_name: str
    target: str
    peer_fingerprint: str | None = None
    peer_node_id: str | None = None
    peer_node_name: str | None = None
    status: str
    ncircs: int | None = None
    reason: str | None = None
    updated_at: datetime


class DaemonBandwidthEntry(BaseModel):
    node_id: str
    node_name: str
    kind: str
    bytes_read: int
    bytes_written: int
    last_read_bps: int
    last_written_bps: int


class TunnelObservatoryResponse(BaseModel):
    deployment_id: str | None = None
    bridges: list[TunnelBridgeEntry] = Field(default_factory=list)
    bridge_clients: list[TunnelBridgeClientEntry] = Field(default_factory=list)
    orconn_channels: list[TunnelOrconnEntry] = Field(default_factory=list)
    daemon_bandwidth: list[DaemonBandwidthEntry] = Field(default_factory=list)
    recent_probes: list[dict[str, Any]] = Field(default_factory=list)
    packet_capture_available: bool = False
    packet_capture_note: str
    honesty_notice: str
    as_of_seq: int


class TransportCatalogueResponse(BaseModel):
    transports: list[PluggableTransportSpec]
    honesty_notice: str
    as_of_seq: int


class TorOptionAllowlistResponse(BaseModel):
    options: list[TorOptionSpec]
    count: int
    as_of_seq: int


class ValidateTorOptionsRequest(BaseModel):
    options: dict[str, str]


class ValidateBridgeLineRequest(BaseModel):
    bridge_line: str = Field(min_length=1, max_length=1024)
    lab_cidr: str | None = None


class AuditTorrcRequest(BaseModel):
    torrc: str = Field(min_length=1, max_length=32_768)
    lab_cidr: str | None = None


# --- Phase 7: Preflight, labd Diagnostics, Emulation, Traffic Generators & Measurements ---


class PreflightRequest(BaseModel):
    topology_id: str = Field(min_length=1, max_length=64)
    revision: int | None = Field(default=None, ge=1)
    run_self_test: bool = True


class PreflightResponse(BaseModel):
    topology_id: str
    tor_backend: Literal["loopback", "namespaced"]
    isolation_level: Literal["process_only", "namespaced"]
    passed: bool
    checked_at: datetime
    checks: list[PreflightCheckResult]
    as_of_seq: int


class LabdStatusResponse(BaseModel):
    reachable: bool
    socket: str
    info: dict[str, Any] | None = None
    inventory: dict[str, Any] | None = None
    error: str | None = None
    as_of_seq: int


class LabdSelfTestResponse(BaseModel):
    passed: bool
    checks: list[dict[str, Any]] = Field(default_factory=list)
    capabilities: dict[str, Any] = Field(default_factory=dict)
    timestamp: str
    as_of_seq: int


class EmulationLinkConditionRequest(BaseModel):
    deployment_id: str | None = None
    scope: Literal["link", "uplink"] = "link"
    conditions: LinkConditions


class EmulationLinkConditionResponse(BaseModel):
    deployment_id: str
    link_id: str
    node_a: str
    node_b: str
    node_a_name: str
    node_b_name: str
    scope: str
    conditions: dict[str, Any]
    per_direction: dict[str, Any]
    readback: dict[str, Any]
    applied_at: str
    mode: Literal["real"] = "real"
    conditions_emulated: bool = True
    as_of_seq: int


class EmulationLinkClearResponse(BaseModel):
    deployment_id: str
    link_id: str
    node_a: str
    node_b: str
    cleared: bool
    readback: dict[str, Any]
    as_of_seq: int


class EmulationPartitionRequest(BaseModel):
    deployment_id: str | None = None
    set_a: list[str] = Field(min_length=1, max_length=64)
    set_b: list[str] = Field(min_length=1, max_length=64)


class EmulationPartitionResponse(BaseModel):
    partition_id: str
    deployment_id: str
    set_a: list[str]
    set_b: list[str]
    ips_a: list[str]
    ips_b: list[str]
    link_ids: list[str] = Field(default_factory=list)
    rules_added: int
    applied_at: str
    mode: Literal["real"] = "real"
    as_of_seq: int


class EmulationPartitionHealResponse(BaseModel):
    partition_id: str
    deployment_id: str
    rules_removed: int
    healed: bool
    link_ids: list[str] = Field(default_factory=list)
    as_of_seq: int


class EmulationNodeFailRequest(BaseModel):
    deployment_id: str | None = None
    method: Literal["link_down", "sigkill", "sigterm"] = "link_down"


class EmulationNodeFailResponse(BaseModel):
    deployment_id: str
    node_id: str
    node_name: str
    method: str
    status: str
    as_of_seq: int


class EmulationNodeRecoverRequest(BaseModel):
    deployment_id: str | None = None


class EmulationNodeRecoverResponse(BaseModel):
    deployment_id: str
    node_id: str
    node_name: str
    status: str
    recovery_ms: float
    as_of_seq: int


class EmulationStateResponse(BaseModel):
    deployment_id: str | None = None
    tor_backend: str | None = None
    emulation_supported: bool
    reason: str
    conditions: list[dict[str, Any]] = Field(default_factory=list)
    partitions: list[dict[str, Any]] = Field(default_factory=list)
    failed_nodes: list[dict[str, Any]] = Field(default_factory=list)
    as_of_seq: int


class TrafficProbeRequest(BaseModel):
    deployment_id: str | None = None
    probe_kind: Literal["tcp_rtt", "udp_seq", "http_download", "tor_ttfb"]
    source_node_id: str = Field(min_length=1, max_length=64)
    target_node_id: str | None = None
    count: int = Field(default=10, ge=1, le=5000)
    rate_pps: int = Field(default=1000, ge=1, le=5000)
    download_bytes: int = Field(default=524_288, ge=1024, le=33_554_432)
    http_path: str = Field(default="/", max_length=128)


class TrafficProbeResponse(BaseModel):
    deployment_id: str
    source_node_id: str
    target_node_id: str | None = None
    conditions_emulated: bool
    mode: Literal["real"] = "real"
    result: dict[str, Any]
    measurements: list[dict[str, Any]] = Field(default_factory=list)
    as_of_seq: int


class TrafficGeneratorCreateRequest(BaseModel):
    deployment_id: str | None = None
    source_node_id: str = Field(min_length=1, max_length=64)
    target_node_id: str | None = None
    transport: Literal["tcp", "udp", "http"] = "http"
    path: Literal["direct", "tor_socks", "onion"] = "direct"
    pattern: Literal["continuous", "bursty", "poisson"] = "continuous"
    rate_rps: float = Field(default=1.0, ge=0.1, le=50.0)
    payload_bytes: int = Field(default=65536, ge=64, le=8_388_608)
    duration_s: float = Field(default=120.0, ge=5.0, le=3600.0)
    seed: int = Field(default=42, ge=0, le=2_147_483_647)


class TrafficGeneratorItem(BaseModel):
    id: str
    deployment_id: str
    source_node_id: str
    target_node_id: str | None = None
    transport: str
    path: str
    pattern: str
    rate_rps: float
    payload_bytes: int
    seed: int
    started_at: datetime
    samples_recorded: int = 0
    last_sample: dict[str, Any] | None = None
    running: bool = True


class TrafficGeneratorCreateResponse(TrafficGeneratorItem):
    as_of_seq: int


class TrafficGeneratorListResponse(BaseModel):
    generators: list[TrafficGeneratorItem] = Field(default_factory=list)
    count: int = 0
    as_of_seq: int


class TrafficGeneratorStopResponse(BaseModel):
    stopped: bool
    generator_id: str
    samples_recorded: int
    as_of_seq: int


class MeasurementItemResponse(BaseModel):
    id: str
    deployment_id: str | None = None
    metric: str
    value: float
    unit: str
    ts: str
    mono_ns: int
    subject: dict[str, Any] = Field(default_factory=dict)
    mode: str
    conditions_emulated: bool
    source: str
    method: str


class EmulationMarkerItem(BaseModel):
    seq: int
    event_type: str
    timestamp: str
    link_id: str | None = None
    node_id: str | None = None
    label: str


class MeasurementsListResponse(BaseModel):
    deployment_id: str | None = None
    measurements: list[MeasurementItemResponse] = Field(default_factory=list)
    count: int = 0
    emulation_markers: list[EmulationMarkerItem] = Field(default_factory=list)
    circuit_build_times: list[dict[str, Any]] = Field(default_factory=list)
    as_of_seq: int


class InterfaceCounterItem(BaseModel):
    node_id: str
    node_name: str
    kind: str
    netns: str
    iface: str
    address: str
    operstate: str
    rx_bytes: int
    rx_packets: int
    rx_dropped: int
    tx_bytes: int
    tx_packets: int
    tx_dropped: int
    mode: Literal["real"] = "real"
    source: str


class InterfaceCountersResponse(BaseModel):
    deployment_id: str | None = None
    supported: bool
    interfaces: list[InterfaceCounterItem] = Field(default_factory=list)
    as_of_seq: int


# --- Phase 8: Packet Intelligence (Captures, TShark Analysis, Flows, Packets & Timeline) ---


class CaptureStartRequest(BaseModel):
    deployment_id: str | None = None
    node_id: str
    vantage: Literal[
        "client_uplink",
        "relay_interfaces",
        "server_uplink",
        "exit_egress",
        "bridge_port",
        "link",
        "loopback",
    ] = "client_uplink"
    run_id: str | None = None
    phase: str | None = None
    bpf_filter: str = Field(default="", max_length=512)
    snaplen: int = Field(default=65535, ge=64, le=262_144)
    max_bytes: int | None = Field(default=None, ge=65_536, le=4_294_967_296)
    max_seconds: int | None = Field(default=None, ge=1, le=86_400)
    rotate_bytes: int | None = Field(default=None, ge=1_048_576, le=1_073_741_824)
    ring_files: int = Field(default=5, ge=1, le=50)


class CaptureValidateFilterRequest(BaseModel):
    bpf_filter: str = Field(default="", max_length=512)


class CaptureValidateFilterResponse(BaseModel):
    valid: bool
    bpf_filter: str
    instructions: int = 0


class CaptureSegmentInfo(BaseModel):
    rel_path: str
    filename: str
    size_bytes: int
    sha256: str | None = None


class CaptureRecordResponse(BaseModel):
    id: str
    deployment_id: str | None = None
    run_id: str | None = None
    phase: str | None = None
    node_id: str | None = None
    node_name: str | None = None
    node_ip: str | None = None
    netns: str | None = None
    interface: str | None = None
    vantage: str
    source: Literal["live", "imported"]
    mode: Literal["real", "simulated", "inferred"]
    bpf_filter: str = ""
    snaplen: int
    max_bytes: int
    max_seconds: int
    rotate_bytes: int | None = None
    ring_files: int = 5
    format: str
    size_bytes: int = 0
    packets: int = 0
    wire_bytes: int = 0
    sha256: str | None = None
    ring_paths: list[CaptureSegmentInfo] = Field(default_factory=list)
    parquet_cached: bool = False
    wall_start: datetime | None = None
    wall_end: datetime | None = None
    mono_start: int | None = None
    mono_end: int | None = None
    status: str
    conditions_emulated: bool = False
    offloads_disabled: bool = True
    original_filename: str | None = None
    live_elapsed_s: float | None = None
    error: str | None = None
    created_at: datetime
    updated_at: datetime
    as_of_seq: int | None = None


class CaptureListResponse(BaseModel):
    captures: list[CaptureRecordResponse] = Field(default_factory=list)
    count: int = 0
    total_stored_bytes: int = 0
    quota_cap_bytes: int = 0
    as_of_seq: int


class CaptureDeleteResponse(BaseModel):
    capture_id: str
    deleted: bool
    as_of_seq: int


class ProtocolHierarchyItem(BaseModel):
    protocol: str
    depth: int
    frames: int
    bytes: int
    pct_frames: float
    pct_bytes: float


class SizeHistogramBin(BaseModel):
    range_label: str
    min_bytes: int
    max_bytes: int
    count: int


class SizeHistogramLayer(BaseModel):
    layer: str
    count: int
    min: int | None = None
    max: int | None = None
    mean: float | None = None
    median: float | None = None
    p95: float | None = None
    total_bytes: int = 0
    bins: list[SizeHistogramBin] = Field(default_factory=list)
    layer_note: str = ""


class LatencyDistributionStats(BaseModel):
    count: int = 0
    min: float | None = None
    median: float | None = None
    mean: float | None = None
    p95: float | None = None
    max: float | None = None


class CaptureTcpStats(BaseModel):
    retransmissions: int = 0
    duplicate_acks: int = 0
    zero_windows: int = 0
    ack_rtt_ms: LatencyDistributionStats = Field(default_factory=LatencyDistributionStats)


class CaptureVolumeBin(BaseModel):
    bin_index: int
    start_epoch: float
    end_epoch: float
    timestamp: str
    total_bytes: int
    ingress_bytes: int
    egress_bytes: int
    packets: int
    bps: float


class CaptureBurstItem(BaseModel):
    start_epoch: float
    end_epoch: float
    duration_ms: float
    packets: int
    bytes: int


class CaptureTimingStats(BaseModel):
    duration_s: float = 0.0
    iat_ms: LatencyDistributionStats = Field(default_factory=LatencyDistributionStats)
    burst_gap_ms: float = 50.0
    burst_count: int = 0
    mean_burst_packets: float = 0.0
    mean_burst_bytes: float = 0.0
    mean_burst_duration_ms: float = 0.0
    max_burst_bytes: int = 0
    bursts: list[CaptureBurstItem] = Field(default_factory=list)


class CaptureCellCountEstimate(BaseModel):
    mode: Literal["inferred"] = "inferred"
    cell_size_bytes: int = 514
    tls_app_data_bytes: int = 0
    tls_app_data_records: int = 0
    tls_handshake_records: int = 0
    estimated_cells: float = 0.0
    estimated_cells_floor: int = 0
    error_discussion: str = ""


class CaptureCounterComparison(BaseModel):
    captured_wire_bytes: int
    captured_packets: int
    iface_rx_bytes_delta: int
    iface_tx_bytes_delta: int
    iface_total_bytes_delta: int
    iface_total_packets_delta: int
    abs_diff_bytes: int
    pct_diff: float
    within_2pct: bool
    bpf_filtered: bool
    note: str


class TorChannelMatch(BaseModel):
    node_id: str
    node_name: str
    node_kind: str
    port: int | None = None
    port_role: str
    label: str
    mode: Literal["real"] = "real"


class TorChannelAggregate(TorChannelMatch):
    packets: int = 0
    bytes: int = 0
    tls_record_count: int = 0
    tls_app_data_bytes: int = 0


class CaptureFlowItem(BaseModel):
    flow_id: str
    protocol: str
    src_ip: str
    src_port: int | None = None
    dst_ip: str
    dst_port: int | None = None
    direction: str
    packets: int
    bytes: int
    tcp_payload_bytes: int = 0
    tls_record_count: int = 0
    tls_app_data_bytes: int = 0
    retransmissions: int = 0
    start_epoch: float
    end_epoch: float
    duration_s: float
    ws_protocols: list[str] = Field(default_factory=list)
    tor_channel: TorChannelMatch | None = None


class TsharkTcpConversation(BaseModel):
    endpoint_a: str
    endpoint_b: str
    frames_b_to_a: int
    bytes_b_to_a: int
    frames_a_to_b: int
    bytes_a_to_b: int
    total_frames: int
    total_bytes: int
    rel_start_s: float
    duration_s: float


class CaptureSummaryResponse(BaseModel):
    capture_id: str
    source: Literal["live", "imported"]
    vantage: str
    format: str
    status: str
    mode: Literal["real", "simulated", "inferred"]
    conditions_emulated: bool = False
    offloads_disabled: bool = True
    sha256: str | None = None
    packet_count: int = 0
    wire_bytes: int = 0
    first_epoch: float | None = None
    last_epoch: float | None = None
    duration_s: float = 0.0
    parquet_path: str | None = None
    parquet_rows: int = 0
    pcapng_comments: list[str] = Field(default_factory=list)
    input_hashes: list[CaptureSegmentInfo] = Field(default_factory=list)
    protocol_hierarchy: list[ProtocolHierarchyItem] = Field(default_factory=list)
    tcp_conversations: list[TsharkTcpConversation] = Field(default_factory=list)
    flows: list[CaptureFlowItem] = Field(default_factory=list)
    tor_channels: list[TorChannelAggregate] = Field(default_factory=list)
    size_histograms: dict[str, SizeHistogramLayer] = Field(default_factory=dict)
    tcp_stats: CaptureTcpStats = Field(default_factory=CaptureTcpStats)
    volume_bin_width_s: float = 1.0
    volume_bins: list[CaptureVolumeBin] = Field(default_factory=list)
    timing: CaptureTimingStats = Field(default_factory=CaptureTimingStats)
    cell_count_estimate: CaptureCellCountEstimate = Field(default_factory=CaptureCellCountEstimate)
    counter_comparison: CaptureCounterComparison | None = None
    observability_note: str = ""
    as_of_seq: int


class CaptureFlowsResponse(BaseModel):
    capture_id: str
    flows: list[CaptureFlowItem] = Field(default_factory=list)
    tcp_conversations: list[TsharkTcpConversation] = Field(default_factory=list)
    tor_channels: list[TorChannelAggregate] = Field(default_factory=list)
    flow_count: int = 0
    channel_count: int = 0
    as_of_seq: int


class CapturePacketRow(BaseModel):
    frame_number: int
    time_epoch: float
    frame_len: int
    cap_len: int
    frame_protocols: str = ""
    ip_src: str = ""
    ip_dst: str = ""
    ip_proto: str = ""
    ip_len: int | None = None
    tcp_srcport: int | None = None
    tcp_dstport: int | None = None
    udp_srcport: int | None = None
    udp_dstport: int | None = None
    tcp_len: int | None = None
    tcp_flags: str = ""
    tcp_retransmission: bool = False
    tcp_duplicate_ack: bool = False
    tcp_zero_window: bool = False
    tcp_ack_rtt_ms: float | None = None
    tls_record_lengths: list[int] = Field(default_factory=list)
    tls_record_types: list[int] = Field(default_factory=list)
    tls_record_count: int = 0
    tls_app_data_bytes: int = 0
    protocol: str = ""
    info: str = ""


class CapturePacketsResponse(BaseModel):
    capture_id: str
    offset: int
    limit: int
    total: int
    filtered: bool = False
    display_filter: str = ""
    source: str
    packets: list[CapturePacketRow] = Field(default_factory=list)
    as_of_seq: int


class CaptureTimelineOverlayEvent(BaseModel):
    seq: int
    event_id: str
    event_type: str
    category: str
    severity: str
    mode: str
    timestamp: str
    mono_ns: int
    subject: dict[str, Any] = Field(default_factory=dict)
    payload: dict[str, Any] = Field(default_factory=dict)


class CaptureTimelineResponse(BaseModel):
    capture_id: str
    deployment_id: str | None = None
    vantage: str
    bin_width_s: float
    wall_start: str | None = None
    wall_end: str | None = None
    mono_start: int | None = None
    mono_end: int | None = None
    host_clock_synchronized: bool = False
    sync_note: str = ""
    volume_bins: list[CaptureVolumeBin] = Field(default_factory=list)
    overlay_events: list[CaptureTimelineOverlayEvent] = Field(default_factory=list)
    as_of_seq: int


# --- Phase 9: Attack Laboratory & Adversary Model Engine schemas ---


class AdversaryObservationPointSchema(BaseModel):
    node: str = Field(min_length=1, max_length=128)
    vantage: Literal[
        "client_uplink",
        "relay_interfaces",
        "server_uplink",
        "exit_egress",
        "bridge_port",
        "link",
        "loopback",
    ]
    data_sources: list[
        Literal["pcap_metadata", "own_control_events", "own_logs", "interface_counters"]
    ] = Field(min_length=1)


class AdversaryProfileResponse(BaseModel):
    id: str
    name: str
    description: str = ""
    builtin: bool = False
    controlled_nodes: list[str] = Field(default_factory=list)
    observation_points: list[AdversaryObservationPointSchema] = Field(default_factory=list)
    metadata_available: list[str] = Field(default_factory=list)
    network_knowledge: Literal["none", "consensus", "full_topology"] = "consensus"
    computational_resources: Literal["commodity", "cluster", "unbounded"] = "commodity"
    observation_duration_s: int = 1800
    capabilities: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    expected_observations: list[str] = Field(default_factory=list)
    can_see: list[str] = Field(default_factory=list)
    cannot_see: list[str] = Field(default_factory=list)


class AdversaryProfileListResponse(BaseModel):
    profiles: list[AdversaryProfileResponse]
    count: int
    as_of_seq: int


class AdversaryProfileDetailResponse(BaseModel):
    profile: AdversaryProfileResponse
    as_of_seq: int


class AdversaryProfileDeleteResponse(BaseModel):
    deleted: bool
    profile_id: str
    as_of_seq: int


class VisibilityCheckRequest(BaseModel):
    deployment_id: str | None = None
    capture_id: str | None = None
    node: str | None = None
    vantage: str | None = None
    data_source: str = "pcap_metadata"
    step: Literal["inference", "evaluation"] = "inference"
    request_ground_truth: bool = False


class VisibilityCheckResponse(BaseModel):
    allowed: bool
    profile_id: str
    requested_source: str
    reason: str
    capture_id: str | None = None
    node: str | None = None
    node_id: str | None = None
    node_name: str | None = None
    vantage: str | None = None
    step: str | None = None
    as_of_seq: int


class AdversaryObservationsResponse(BaseModel):
    profile_id: str
    deployment_id: str | None = None
    permitted_observation_points: list[AdversaryObservationPointSchema] = Field(default_factory=list)
    visible_captures: list[dict[str, Any]] = Field(default_factory=list)
    excluded_capture_count: int = 0
    visible_events: list[dict[str, Any]] = Field(default_factory=list)
    excluded_event_count: int = 0
    as_of_seq: int


class AttackCatalogueItem(BaseModel):
    scenario_id: str
    slug: str
    name: str
    category: str
    kind: str
    objective: str
    description: str
    default_profile_id: str
    prerequisites: list[str] = Field(default_factory=list)
    required_backend: str
    mode: str
    measurements: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    default_config: dict[str, Any] = Field(default_factory=dict)


class AttackCatalogueResponse(BaseModel):
    scenarios: list[AttackCatalogueItem]
    count: int
    as_of_seq: int


class AttackWatchdogLimits(BaseModel):
    max_connections: int
    max_rate_per_s: float
    max_duration_s: int
    watchdog_cpu_pct: float
    watchdog_cpu_sustain_s: float
    watchdog_min_ram_bytes: int


class AttackWatchdogHostTelemetry(BaseModel):
    cpu_percent: float
    ram_available_bytes: int
    ram_available_mib: float
    timing_experiment_safe: bool


class AttackWatchdogStatusResponse(BaseModel):
    active_profile: str
    limits: AttackWatchdogLimits
    host_telemetry: AttackWatchdogHostTelemetry
    active_attack_ids: list[str] = Field(default_factory=list)
    as_of_seq: int


class AttackStartRequest(BaseModel):
    scenario_id: str = Field(min_length=2, max_length=32)
    deployment_id: str | None = None
    adversary_profile_id: str | None = None
    target_node_ids: list[str] = Field(default_factory=list)
    config: dict[str, Any] = Field(default_factory=dict)
    run_id: str | None = None
    phase: str = Field(default="attack", max_length=48)


class AttackStopRequest(BaseModel):
    reason: str = Field(default="operator_stopped", max_length=256)


class AttackRecordResponse(BaseModel):
    id: str
    deployment_id: str | None = None
    run_id: str | None = None
    phase: str
    scenario_id: str
    kind: str
    name: str
    objective: str
    adversary_profile_id: str | None = None
    config: dict[str, Any] = Field(default_factory=dict)
    safety_validation: dict[str, Any] = Field(default_factory=dict)
    status: str
    mode: str
    observations: dict[str, Any] = Field(default_factory=dict)
    measurements: dict[str, Any] = Field(default_factory=dict)
    results: dict[str, Any] = Field(default_factory=dict)
    limitations: list[str] = Field(default_factory=list)
    watchdog_tripped: bool = False
    watchdog_reason: str | None = None
    started_at: datetime
    ended_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    as_of_seq: int | None = None


class AttackListResponse(BaseModel):
    attacks: list[AttackRecordResponse]
    count: int
    as_of_seq: int


class SybilModelPerCircuitResponse(BaseModel):
    simulated_guard_prob: float
    simulated_guard_ci_95: list[float]
    analytic_guard_prob: float
    guard_matches_analytic_within_ci: bool
    simulated_exit_prob: float
    simulated_exit_ci_95: list[float]
    analytic_exit_prob: float
    simulated_e2e_prob: float
    simulated_e2e_ci_95: list[float]
    analytic_e2e_prob: float
    analytic_e2e_effective_prob: float
    e2e_matches_analytic_within_ci: bool


class SybilModelTimelinePoint(BaseModel):
    rotation: int
    day: float
    simulated_guard_compromise_prob: float
    simulated_guard_ci_low: float
    simulated_guard_ci_high: float
    analytic_guard_compromise_prob: float
    simulated_e2e_compromise_prob: float
    simulated_e2e_ci_low: float
    simulated_e2e_ci_high: float


class SybilModelResponse(BaseModel):
    attack_id: str
    provenance: dict[str, Any]
    mode: Literal["simulated"]
    parameters: dict[str, Any]
    per_circuit: SybilModelPerCircuitResponse
    over_time: list[SybilModelTimelinePoint]
    final_rotation_matches_analytic_within_ci: bool
    assumptions: list[str]
    limitations: list[str]
    as_of_seq: int


# --- Phase 10: Defence Laboratory, Config Audit/Drift & S29 Comparison ---


class DefenceCatalogueItem(BaseModel):
    id: str
    scenario_id: str
    kind: Literal["node_isolation", "tor_padding", "cover_traffic", "traffic_shaping", "dos_defense"]
    method: str
    origin: Literal["tor_native", "network_level", "onyx_implemented"]
    name: str
    description: str
    default_hypothesis: str
    requires_namespaced: bool
    reversible: bool
    metrics_measured: list[str] = Field(default_factory=list)


class ComparisonTemplateItem(BaseModel):
    template_kind: Literal[
        "s22_selective_drop_vs_isolation",
        "s23_exhaustion_vs_dos_defense",
        "traffic_analysis_vs_cover_traffic",
        "traffic_analysis_vs_shaping",
    ]
    scenario_id: str
    name: str
    description: str
    requires_namespaced: bool
    primary_metric: str
    cost_metrics: list[str] = Field(default_factory=list)
    default_hypothesis: dict[str, Any] = Field(default_factory=dict)


class DefenceCatalogueResponse(BaseModel):
    defences: list[DefenceCatalogueItem]
    comparison_templates: list[ComparisonTemplateItem]
    tor_pow_supported: bool
    tor_pow_reason: str
    count: int
    as_of_seq: int


class DefenceActivateRequest(BaseModel):
    kind: Literal["node_isolation", "tor_padding", "cover_traffic", "traffic_shaping", "dos_defense"]
    deployment_id: str | None = None
    target_node_ids: list[str] = Field(default_factory=list)
    config: dict[str, Any] = Field(default_factory=dict)
    hypothesis: str | None = Field(default=None, max_length=512)
    run_id: str | None = None
    phase: str = Field(default="defence", max_length=48)


class DefenceDeactivateRequest(BaseModel):
    reason: str = Field(default="operator_deactivated", max_length=256)


class DefenceRecordResponse(BaseModel):
    id: str
    deployment_id: str | None = None
    run_id: str | None = None
    phase: str
    scenario_id: str
    kind: str
    origin: Literal["tor_native", "network_level", "onyx_implemented"]
    name: str
    hypothesis: str
    target_node_ids: list[str] = Field(default_factory=list)
    config: dict[str, Any] = Field(default_factory=dict)
    previous_state: dict[str, Any] = Field(default_factory=dict)
    status: str
    mode: Literal["real", "simulated", "inferred"]
    measurements: dict[str, Any] = Field(default_factory=dict)
    results: dict[str, Any] = Field(default_factory=dict)
    limitations: list[str] = Field(default_factory=list)
    reversal_verified: bool = False
    activated_at: str
    deactivated_at: str | None = None
    created_at: str
    updated_at: str
    as_of_seq: int | None = None


class DefenceListResponse(BaseModel):
    defences: list[DefenceRecordResponse]
    count: int
    as_of_seq: int


class ConfigAuditRequest(BaseModel):
    deployment_id: str | None = None


class ConfigAuditOptionCheck(BaseModel):
    option: str
    expected: str
    actual: str
    drifted: bool


class ConfigAuditNodeReport(BaseModel):
    node_id: str
    node_name: str
    kind: str
    torrc_sha256_expected: str | None = None
    torrc_sha256_actual: str | None = None
    torrc_hash_ok: bool
    torrc_security_passed: bool
    deviation_count: int
    controller_checked: bool
    checked_options: list[ConfigAuditOptionCheck] = Field(default_factory=list)
    drift_count: int


class ConfigDriftFinding(BaseModel):
    node_id: str
    node_name: str
    kind: str
    source: str
    option: str
    expected: str
    actual: str
    severity: str
    message: str


class BinaryIntegrityEntry(BaseModel):
    binary: str
    path: str
    version: str
    expected_sha256: str
    actual_sha256: str | None = None
    integrity_ok: bool


class DowngradeIndicatorEntry(BaseModel):
    indicator: str
    node_id: str
    node_name: str
    heuristic: bool
    mode: Literal["inferred"]
    severity: str
    detail: str


class ConfigAuditResponse(BaseModel):
    deployment_id: str
    audited_at: str
    passed: bool
    drift_detected: bool
    drift_count: int
    security_error_count: int
    binary_mismatch_count: int
    tor_pow_supported: bool
    tor_pow_reason: str
    node_audits: list[ConfigAuditNodeReport] = Field(default_factory=list)
    drift_findings: list[ConfigDriftFinding] = Field(default_factory=list)
    security_errors: list[dict[str, Any]] = Field(default_factory=list)
    binary_integrity: list[BinaryIntegrityEntry] = Field(default_factory=list)
    downgrade_indicators: list[DowngradeIndicatorEntry] = Field(default_factory=list)
    mode: Literal["real"] = "real"
    as_of_seq: int


class RelayHealthInputs(BaseModel):
    process_alive: bool
    control_responsive: bool
    control_rtt_ms: float | None = None
    bootstrap_pct: int
    log_warnings: int


class RelayHealthEntry(BaseModel):
    node_id: str
    node_name: str
    kind: str
    status: str
    isolated: bool
    health_score: float
    inputs: RelayHealthInputs
    mode: Literal["real"] = "real"
    source: str


class RelayHealthResponse(BaseModel):
    deployment_id: str | None = None
    measured_at: str
    formula: dict[str, Any]
    nodes: list[RelayHealthEntry] = Field(default_factory=list)
    count: int
    mode: Literal["real"] = "real"
    as_of_seq: int


class ComparisonHypothesisInput(BaseModel):
    metric: str = Field(default="failure_rate_pct", max_length=64)
    direction: Literal["decrease", "increase"] = "decrease"
    min_effect_delta: float = Field(default=15.0, ge=0.0, le=1_000_000.0)
    alpha: float = Field(default=0.05, gt=0.0, lt=0.5)
    statement: str = Field(default="", max_length=512)


class DefenceComparisonRequest(BaseModel):
    template_kind: Literal[
        "s22_selective_drop_vs_isolation",
        "s23_exhaustion_vs_dos_defense",
        "traffic_analysis_vs_cover_traffic",
        "traffic_analysis_vs_shaping",
    ]
    deployment_id: str | None = None
    repetitions: int = Field(default=5, ge=1, le=20)
    seed: int = Field(default=42, ge=0, le=2_147_483_647)
    include_defence_only: bool = True
    target_node_id: str | None = None
    client_node_id: str | None = None
    config: dict[str, Any] = Field(default_factory=dict)
    hypothesis: ComparisonHypothesisInput | None = None


class DefenceComparisonResponse(BaseModel):
    id: str
    deployment_id: str | None = None
    scenario_id: str
    template_kind: str
    name: str
    hypothesis: dict[str, Any]
    repetitions: int
    seed: int
    include_defence_only: bool
    config: dict[str, Any]
    status: str
    mode: Literal["real", "simulated", "inferred"]
    phase_samples: dict[str, Any]
    phase_summaries: dict[str, Any]
    pairwise_stats: dict[str, Any]
    tradeoff_rows: list[dict[str, Any]] = Field(default_factory=list)
    conclusion: dict[str, Any]
    warnings: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    started_at: str
    ended_at: str | None = None
    created_at: str
    updated_at: str
    as_of_seq: int | None = None


class DefenceComparisonListResponse(BaseModel):
    comparisons: list[DefenceComparisonResponse]
    count: int
    as_of_seq: int


# ---------------------------------------------------------------------------
# Phase 11: Research Engine (Statistics, Correlation, Fingerprinting, Anomaly, Comparison)
# ---------------------------------------------------------------------------


class AnalysisJobCreateRequest(BaseModel):
    kind: Literal["statistics", "correlation", "fingerprinting", "anomaly", "comparison"]
    params: dict[str, Any] = Field(default_factory=dict)
    seed: int = Field(default=42, ge=0, le=2_147_483_647)
    deployment_id: str | None = None
    run_id: str | None = None
    adversary_profile_id: str | None = None


class AnalysisInputRef(BaseModel):
    kind: str
    ref_id: str
    label: str
    path: str | None = None
    sha256: str
    vantage: str | None = None
    packets: int | None = None
    scenario_id: str | None = None
    node_id: str | None = None
    window_s: float | None = None


class AnalysisJobResponse(BaseModel):
    id: str
    kind: Literal["statistics", "correlation", "fingerprinting", "anomaly", "comparison"]
    status: Literal["queued", "running", "completed", "failed"]
    deployment_id: str | None = None
    run_id: str | None = None
    adversary_profile_id: str | None = None
    inputs: list[dict[str, Any]] = Field(default_factory=list)
    input_manifest_sha256: str
    params: dict[str, Any] = Field(default_factory=dict)
    seed: int
    result_id: str | None = None
    error: str | None = None
    created_at: str
    started_at: str | None = None
    ended_at: str | None = None
    as_of_seq: int | None = None


class AnalysisJobListResponse(BaseModel):
    jobs: list[AnalysisJobResponse]
    count: int
    as_of_seq: int


class AnalysisResultResponse(BaseModel):
    id: str
    job_id: str
    kind: Literal["statistics", "correlation", "fingerprinting", "anomaly", "comparison"]
    mode: Literal["inferred"] = "inferred"
    inputs: list[dict[str, Any]] = Field(default_factory=list)
    input_manifest_sha256: str
    params: dict[str, Any] = Field(default_factory=dict)
    seed: int
    environment: dict[str, Any] = Field(default_factory=dict)
    result: dict[str, Any] = Field(default_factory=dict)
    limitations: list[str] = Field(default_factory=list)
    created_at: str
    as_of_seq: int | None = None


class AnalysisResultListResponse(BaseModel):
    results: list[AnalysisResultResponse]
    count: int
    as_of_seq: int


class AnalysisReproduceResponse(BaseModel):
    original_result_id: str
    reproduced_job_id: str
    reproduced_result_id: str
    input_manifest_match: bool
    result_exact_match: bool
    original_input_manifest_sha256: str
    reproduced_input_manifest_sha256: str
    original_result_sha256: str
    reproduced_result_sha256: str
    reproduced_result: AnalysisResultResponse
    as_of_seq: int


class AnalysisDatasetItem(BaseModel):
    attack_id: str
    scenario_id: str
    name: str
    deployment_id: str | None = None
    adversary_profile_id: str | None = None
    manifest_path: str
    manifest_sha256: str
    manifest_exists: bool
    captures_count: int
    sessions_count: int
    successful_sessions: int
    total_packets: int
    created_at: str


class AnalysisCaptureOption(BaseModel):
    capture_id: str
    deployment_id: str | None = None
    node_id: str | None = None
    node_name: str | None = None
    vantage: str
    source: str
    packets: int
    wire_bytes: int
    sha256: str | None = None
    has_parquet: bool
    created_at: str


class AnalysisDatasetsResponse(BaseModel):
    datasets: list[AnalysisDatasetItem]
    captures: list[AnalysisCaptureOption]
    datasets_count: int
    captures_count: int
    as_of_seq: int


class WebTunnelPlanRequest(BaseModel):
    bridge_ip: str = Field(default="127.0.0.1", min_length=3, max_length=64)
    https_port: int = Field(default=8443, ge=1024, le=65535)
    backend_port: int = Field(default=15000, ge=1024, le=65535)
    fingerprint: str | None = Field(default=None, min_length=40, max_length=41)
    secret_path: str | None = Field(default=None, min_length=8, max_length=96)
    lab_cidr: str | None = None
    provision_pki: bool = True


class WebTunnelPlanResponse(WebTunnelOfflinePlan):
    as_of_seq: int


__all__ = [
    "AdmissionBudget",
    "AuditTorrcRequest",
    "BridgeLineValidationReport",
    "CapabilityReport",
    "CapabilityReportResponse",
    "ChutneyStatus",
    "CircuitDetailResponse",
    "CircuitHopResponse",
    "CircuitListResponse",
    "CircuitStatusHistoryEntry",
    "CircuitStreamSummary",
    "ConsensusResponse",
    "ConsensusRouterResponse",
    "DaemonBandwidthEntry",
    "DatabaseDiagnosticsResponse",
    "DatabaseHealthResponse",
    "DeploymentCreateRequest",
    "DeploymentDetailResponse",
    "DeploymentListResponse",
    "DeploymentNodeRuntimeResponse",
    "DeploymentNodesListResponse",
    "DeploymentSummaryResponse",
    "DiagnosticsSnapshotResponse",
    "DirectedCircuitCreateRequest",
    "EnvironmentSnapshotResponse",
    "EventBusDiagnostics",
    "EventsListResponse",
    "Execution",
    "GeoPosition",
    "HealthResponse",
    "InferredRendezvousJoinResponse",
    "InitialNodeInput",
    "JobRunnerDiagnostics",
    "LabCaSummary",
    "LinkConditions",
    "LinkCreateRequest",
    "LinkDeleteResponse",
    "LinkKind",
    "LinkModel",
    "LinkMutationResponse",
    "LinkUpdateRequest",
    "LogoutResponse",
    "NodeCreateRequest",
    "NodeDeleteResponse",
    "NodeKind",
    "NodeLayout",
    "NodeModel",
    "NodeMutationResponse",
    "NodeRestartResponse",
    "NodeUpdateRequest",
    "OnionRoleRelaySummary",
    "PanicResponse",
    "PluggableTransportSpec",
    "ProfileUpdateResponse",
    "RawCircuitStatusResponse",
    "ResourceSnapshotResponse",
    "SamplerDiagnostics",
    "SocksProbeRequest",
    "SocksProbeResponse",
    "StreamItemResponse",
    "StreamListResponse",
    "TokenExchangeResponse",
    "TokenRotateResponse",
    "ToolProbe",
    "TopologyCreateRequest",
    "TopologyDeleteResponse",
    "TopologyDuplicateRequest",
    "TopologyExportDocument",
    "TopologyImportRequest",
    "TopologyImportResponse",
    "TopologyListResponse",
    "TopologyModel",
    "TopologyResponse",
    "TopologyRevisionCreateRequest",
    "TopologyRevisionDetailResponse",
    "TopologyRevisionListResponse",
    "TopologyRevisionSummary",
    "TopologySummaryResponse",
    "TopologyUpdateRequest",
    "TopologyValidationResponse",
    "TorBackend",
    "TorInstallationResponse",
    "TorLogWarningEntry",
    "TorNewnymResponse",
    "TorNodeStatusResponse",
    "TorNodeTorrcResponse",
    "TorOptionAllowlistResponse",
    "TorOptionSpec",
    "TorOptionsValidationReport",
    "TorrcAuditReport",
    "TransportCatalogueResponse",
    "TunnelBridgeClientEntry",
    "TunnelBridgeEntry",
    "TunnelObservatoryResponse",
    "TunnelOrconnEntry",
    "ValidateBridgeLineRequest",
    "ValidateTorOptionsRequest",
    "ValidationIssue",
    "WebTunnelOfflinePlan",
    "WebTunnelPlanRequest",
    "WebTunnelPlanResponse",
]


# ---------------------------------------------------------------------------
# Phase 12: Experiment Management, Catalogue S01-S30, Playback, Comparisons & Reports
# ---------------------------------------------------------------------------


class CatalogueScenarioResponse(BaseModel):
    scenario_id: str
    catalogue_ref: str
    category: str
    name: str
    objective: str
    description: str
    methodology: str
    prerequisites: list[str]
    topology: dict[str, Any]
    infrastructure: dict[str, Any]
    adversary_profile: str | None = None
    seed: int
    repetitions: int
    phases: list[dict[str, Any]]
    analysis: list[dict[str, Any]] = Field(default_factory=list)
    measurements: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    ready: bool
    missing_prerequisites: list[str] = Field(default_factory=list)
    readiness_reasons: list[str] = Field(default_factory=list)
    yaml: str | None = None
    as_of_seq: int | None = None


class CatalogueScenarioListResponse(BaseModel):
    scenarios: list[CatalogueScenarioResponse]
    count: int
    as_of_seq: int


class ExperimentCreateRequest(BaseModel):
    definition: dict[str, Any]
    change_note: str | None = Field(default="Initial version", max_length=256)


class ExperimentFromTemplateRequest(BaseModel):
    scenario_ref: str = Field(min_length=2, max_length=96)
    topology_id: str | None = None
    topology_revision: int | None = Field(default=None, ge=1)
    name: str | None = Field(default=None, max_length=160)
    repetitions: int | None = Field(default=None, ge=1, le=100)
    seed: int | None = Field(default=None, ge=0, le=2_147_483_647)
    phase_duration_override_s: int | None = Field(default=None, ge=5, le=86_400)


class ExperimentUpdateRequest(BaseModel):
    definition: dict[str, Any]
    expected_version: int | None = Field(default=None, ge=1)
    change_note: str | None = Field(default=None, max_length=256)


class ExperimentDuplicateRequest(BaseModel):
    name: str | None = Field(default=None, max_length=160)


class ExperimentImportRequest(BaseModel):
    content: str = Field(min_length=2)
    format: Literal["yaml", "json"] = "yaml"
    topology_id_override: str | None = None


class ExperimentResponse(BaseModel):
    id: str
    name: str
    objective: str
    description: str
    version: int
    catalogue_ref: str | None = None
    topology_id: str
    topology_revision: int
    adversary_profile_id: str | None = None
    resource_profile: str
    seed: int
    repetitions: int
    status: str
    definition: dict[str, Any]
    definition_sha256: str
    created_at: datetime
    updated_at: datetime
    as_of_seq: int | None = None


class ExperimentListResponse(BaseModel):
    experiments: list[ExperimentResponse]
    count: int
    as_of_seq: int


class ExperimentVersionResponse(BaseModel):
    experiment_id: str
    version: int
    sha256: str
    change_note: str | None = None
    definition: dict[str, Any]
    created_at: datetime
    as_of_seq: int | None = None


class ExperimentVersionListResponse(BaseModel):
    experiment_id: str
    versions: list[ExperimentVersionResponse]
    count: int
    as_of_seq: int


class ExperimentValidationIssueResponse(BaseModel):
    level: Literal["error", "warning"]
    code: str
    message: str
    path: str | None = None


class ExperimentValidationResponse(BaseModel):
    experiment_id: str
    version: int
    valid: bool
    error_count: int
    warning_count: int
    issues: list[ExperimentValidationIssueResponse]
    checked_at: datetime
    as_of_seq: int


class RunStartRequest(BaseModel):
    repetitions: int | None = Field(default=None, ge=1, le=100)
    seed: int | None = Field(default=None, ge=0, le=2_147_483_647)
    scheduled_for: datetime | None = None
    reuse_deployment_id: str | None = None


class RunRerunRequest(BaseModel):
    repetitions: int = Field(default=1, ge=1, le=100)
    scheduled_for: datetime | None = None


class RunResponse(BaseModel):
    id: str
    experiment_id: str
    experiment_version: int
    batch_id: str | None = None
    parent_run_id: str | None = None
    repetition: int
    total_repetitions: int
    seed: int
    status: str
    current_phase: str | None = None
    deployment_id: str | None = None
    environment: dict[str, Any]
    preflight: dict[str, Any] | None = None
    phase_windows: list[dict[str, Any]]
    artifacts: dict[str, Any]
    summary: dict[str, Any]
    cleanup_status: str
    error: str | None = None
    scheduled_for: datetime | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    as_of_seq: int | None = None


class SchedulerStatusResponse(BaseModel):
    running_run_ids: list[str]
    queued_run_ids: list[str]
    active_count: int
    queued_count: int
    max_concurrent: int
    profile: str


class RunBatchStartResponse(BaseModel):
    batch_id: str
    experiment_id: str
    experiment_version: int
    runs: list[RunResponse]
    scheduler: SchedulerStatusResponse
    as_of_seq: int


class RunListResponse(BaseModel):
    runs: list[RunResponse]
    count: int
    scheduler: SchedulerStatusResponse
    as_of_seq: int


class RunMeasurementItemResponse(BaseModel):
    id: str
    deployment_id: str | None = None
    run_id: str | None = None
    phase: str | None = None
    metric: str
    value: float
    unit: str
    ts: datetime
    mono_ns: int
    subject: dict[str, Any]
    mode: str
    conditions_emulated: bool
    source: str
    method: str


class RunMeasurementsResponse(BaseModel):
    run_id: str
    measurements: list[RunMeasurementItemResponse]
    count: int
    as_of_seq: int


class RunEventsResponse(BaseModel):
    run_id: str
    events: list[dict[str, Any]]
    count: int
    as_of_seq: int


class RunPlaybackResponse(BaseModel):
    run_id: str
    experiment_id: str
    experiment_name: str
    experiment_version: int
    repetition: int
    seed: int
    status: str
    origin_mono_ns: int
    duration_ms: float
    event_count: int
    measurement_count: int
    phase_markers: list[dict[str, Any]]
    keyframes: list[dict[str, Any]]
    events: list[dict[str, Any]]
    measurements: list[dict[str, Any]]
    series_by_metric: dict[str, list[dict[str, Any]]]
    topology_snapshot: dict[str, Any] | None = None
    as_of_seq: int


class RunComparisonCreateRequest(BaseModel):
    run_ids: list[str] = Field(min_length=2, max_length=20)
    name: str | None = Field(default=None, max_length=160)
    metrics: list[str] | None = None
    seed: int = Field(default=424242, ge=0, le=2_147_483_647)


class RunComparisonResponse(BaseModel):
    id: str
    name: str
    run_ids: list[str]
    experiment_ids: list[str]
    metrics: list[str]
    seed: int
    mode: Literal["inferred"] = "inferred"
    result: dict[str, Any]
    created_at: datetime
    as_of_seq: int | None = None


class RunComparisonListResponse(BaseModel):
    comparisons: list[RunComparisonResponse]
    count: int
    as_of_seq: int


class ReportCreateRequest(BaseModel):
    run_ids: list[str] = Field(min_length=1, max_length=20)
    format: Literal["pdf", "csv", "json"] = "pdf"
    title: str | None = Field(default=None, max_length=200)
    comparison_id: str | None = None


class ReportResponse(BaseModel):
    id: str
    title: str
    run_ids: list[str]
    comparison_id: str | None = None
    format: Literal["pdf", "csv", "json"]
    status: str
    path: str
    size_bytes: int
    sha256: str | None = None
    schema_version: str
    sections_included: list[dict[str, Any]]
    pcap_bundle: list[dict[str, Any]]
    metadata: dict[str, Any]
    error: str | None = None
    created_at: datetime
    completed_at: datetime | None = None
    as_of_seq: int | None = None


class ReportListResponse(BaseModel):
    reports: list[ReportResponse]
    count: int
    as_of_seq: int

