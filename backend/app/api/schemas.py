"""Canonical Pydantic response schemas for OpenAPI contract generation."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.core.config import ResourceProfile
from app.core.event_types import EventEnvelope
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
]
