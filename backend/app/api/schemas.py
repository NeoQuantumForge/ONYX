"""Canonical Pydantic response schemas for OpenAPI contract generation."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.core.config import ResourceProfile
from app.core.event_types import EventEnvelope
from app.infrastructure.capabilities import CapabilityReport
from app.monitoring.resources import AdmissionBudget, ResourceSnapshot
from app.network.links import LinkConditions, LinkKind, LinkModel
from app.network.nodes import GeoPosition, NodeLayout, NodeModel
from app.network.topology import TopologyExportDocument, TopologyModel, TorBackend
from app.network.validation import TopologyValidationReport, ValidationIssue
from app.protocols.registry import Execution, NodeKind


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


__all__ = [
    "AdmissionBudget",
    "CapabilityReport",
    "CapabilityReportResponse",
    "DatabaseDiagnosticsResponse",
    "DatabaseHealthResponse",
    "DiagnosticsSnapshotResponse",
    "EnvironmentSnapshotResponse",
    "EventBusDiagnostics",
    "EventsListResponse",
    "Execution",
    "GeoPosition",
    "HealthResponse",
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
    "NodeUpdateRequest",
    "PanicResponse",
    "ProfileUpdateResponse",
    "ResourceSnapshotResponse",
    "SamplerDiagnostics",
    "TokenExchangeResponse",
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
    "ValidationIssue",
]
