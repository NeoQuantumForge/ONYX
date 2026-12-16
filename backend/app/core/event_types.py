"""Typed event envelope and payload schema registry for ONYX."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.core.errors import OnyxError
from app.core.provenance import Mode


class EventCategory(StrEnum):
    TOPOLOGY = "topology"
    INFRA = "infra"
    TOR = "tor"
    EMULATION = "emulation"
    TRAFFIC = "traffic"
    CAPTURE = "capture"
    ATTACK = "attack"
    DEFENCE = "defence"
    EXPERIMENT = "experiment"
    SYSTEM = "system"


class EventSeverity(StrEnum):
    DEBUG = "debug"
    INFO = "info"
    NOTICE = "notice"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


class SubjectRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node_id: str | None = None
    link_id: str | None = None
    circuit_id: str | None = None
    deployment_id: str | None = None
    job_id: str | None = None


class EventEnvelope(BaseModel):
    """Canonical wire and persistence representation of an ONYX event."""

    model_config = ConfigDict(extra="forbid")

    event_id: str
    seq: int = Field(ge=1)
    event_type: str
    category: EventCategory
    mode: Mode
    severity: EventSeverity
    timestamp: datetime
    mono_ns: int
    topology_id: str | None = None
    topology_version: int | None = None
    experiment_id: str | None = None
    run_id: str | None = None
    phase: str | None = None
    subject: SubjectRef = Field(default_factory=SubjectRef)
    source: str
    payload: dict[str, Any]


# --- Registered payload schemas ---


class _PayloadBase(BaseModel):
    model_config = ConfigDict(extra="allow")


class SystemStartupPayload(_PayloadBase):
    version: str
    deployment: str
    profile: str
    runtime_fstype: str


class SystemProfileChangedPayload(_PayloadBase):
    previous_profile: str
    new_profile: str
    actor: str


class SystemResourceWarningPayload(_PayloadBase):
    metric: str
    value: float
    threshold: float
    message: str


class SystemCapabilityChangedPayload(_PayloadBase):
    capability: str
    available: bool
    reason: str


class InfraPanicPayload(_PayloadBase):
    actor: str
    reason: str
    stopped_jobs: int


class JobEventPayload(_PayloadBase):
    job_id: str
    kind: str
    status: str
    detail: str | None = None


class NodeStatusChangedPayload(_PayloadBase):
    node_id: str
    status: str
    previous_status: str | None = None
    deployment_id: str | None = None
    pid: int | None = None
    tor_fingerprint: str | None = None
    reason: str | None = None


class NodeCompromisePayload(_PayloadBase):
    node_id: str | None = None
    profile: str | None = None
    compromised: bool = True
    observation_points: list[str] = Field(default_factory=list)


class NodeIsolatedPayload(_PayloadBase):
    node_id: str | None = None
    method: str | None = None
    isolated: bool = True


class TorBootstrapProgressPayload(_PayloadBase):
    deployment_id: str
    node_id: str
    node_name: str
    progress: int = Field(ge=0, le=100)
    tag: str | None = None
    summary: str | None = None


class TorConsensusReadyPayload(_PayloadBase):
    deployment_id: str
    relay_count: int
    authority_count: int
    elapsed_s: float


class TorCircuitEventPayload(_PayloadBase):
    deployment_id: str
    circuit_id: str
    controller_node_id: str
    tor_circ_id: str
    status: str
    purpose: str | None = None
    hs_state: str | None = None
    rend_query: str | None = None
    path_selection: str = "default"
    hop_node_ids: list[str] = Field(default_factory=list)
    path: list[dict[str, Any]] = Field(default_factory=list)
    build_time_ms: float | None = None
    reason: str | None = None
    remote_reason: str | None = None


class TorStreamEventPayload(_PayloadBase):
    deployment_id: str
    stream_id: str
    controller_node_id: str
    circuit_id: str | None = None
    tor_circ_id: str | None = None
    tor_stream_id: str
    status: str
    target: str
    purpose: str | None = None
    reason: str | None = None


class TorOrconnEventPayload(_PayloadBase):
    deployment_id: str
    node_id: str
    target: str
    status: str
    reason: str | None = None
    ncircs: int | None = None
    conn_id: str | None = None


class TorLogWarningPayload(_PayloadBase):
    deployment_id: str
    node_id: str
    node_name: str
    level: str
    message: str


class GenericDomainPayload(_PayloadBase):
    """Schema for registered domain events whose full fields arrive in Phases 4-12."""


EVENT_PAYLOAD_REGISTRY: dict[str, tuple[EventCategory, type[BaseModel]]] = {
    # System & Job lifecycle (active in Phase 1)
    "system.startup": (EventCategory.SYSTEM, SystemStartupPayload),
    "system.shutdown": (EventCategory.SYSTEM, GenericDomainPayload),
    "system.profile_changed": (EventCategory.SYSTEM, SystemProfileChangedPayload),
    "system.resource_warning": (EventCategory.SYSTEM, SystemResourceWarningPayload),
    "system.resource_limit_breached": (EventCategory.SYSTEM, SystemResourceWarningPayload),
    "system.capability_changed": (EventCategory.SYSTEM, SystemCapabilityChangedPayload),
    "system.job_updated": (EventCategory.SYSTEM, JobEventPayload),
    "infra.panic": (EventCategory.INFRA, InfraPanicPayload),
    # Registered Phase 4-12 catalogue types
    "topology.created": (EventCategory.TOPOLOGY, GenericDomainPayload),
    "topology.updated": (EventCategory.TOPOLOGY, GenericDomainPayload),
    "topology.deleted": (EventCategory.TOPOLOGY, GenericDomainPayload),
    "topology.revision_saved": (EventCategory.TOPOLOGY, GenericDomainPayload),
    "topology.node_created": (EventCategory.TOPOLOGY, GenericDomainPayload),
    "topology.node_updated": (EventCategory.TOPOLOGY, GenericDomainPayload),
    "topology.node_deleted": (EventCategory.TOPOLOGY, GenericDomainPayload),
    "topology.link_created": (EventCategory.TOPOLOGY, GenericDomainPayload),
    "topology.link_updated": (EventCategory.TOPOLOGY, GenericDomainPayload),
    "topology.link_deleted": (EventCategory.TOPOLOGY, GenericDomainPayload),
    "topology.validated": (EventCategory.TOPOLOGY, GenericDomainPayload),
    "infra.deployment_started": (EventCategory.INFRA, GenericDomainPayload),
    "infra.namespace_created": (EventCategory.INFRA, GenericDomainPayload),
    "infra.link_up": (EventCategory.INFRA, GenericDomainPayload),
    "infra.link_down": (EventCategory.INFRA, GenericDomainPayload),
    "infra.process_started": (EventCategory.INFRA, GenericDomainPayload),
    "infra.process_exited": (EventCategory.INFRA, GenericDomainPayload),
    "infra.node_status_changed": (EventCategory.INFRA, NodeStatusChangedPayload),
    "infra.cleanup_completed": (EventCategory.INFRA, GenericDomainPayload),
    "infra.cleanup_failed": (EventCategory.INFRA, GenericDomainPayload),
    "tor.bootstrap_progress": (EventCategory.TOR, GenericDomainPayload),
    "tor.consensus_ready": (EventCategory.TOR, GenericDomainPayload),
    "tor.circuit_launched": (EventCategory.TOR, GenericDomainPayload),
    "tor.circuit_extended": (EventCategory.TOR, GenericDomainPayload),
    "tor.circuit_built": (EventCategory.TOR, GenericDomainPayload),
    "tor.circuit_failed": (EventCategory.TOR, GenericDomainPayload),
    "tor.circuit_closed": (EventCategory.TOR, GenericDomainPayload),
    "tor.stream_new": (EventCategory.TOR, GenericDomainPayload),
    "tor.stream_succeeded": (EventCategory.TOR, GenericDomainPayload),
    "tor.stream_failed": (EventCategory.TOR, GenericDomainPayload),
    "tor.hs_desc_published": (EventCategory.TOR, GenericDomainPayload),
    "tor.hs_desc_fetched": (EventCategory.TOR, GenericDomainPayload),
    "tor.guard_changed": (EventCategory.TOR, GenericDomainPayload),
    "tor.relay_flags_changed": (EventCategory.TOR, GenericDomainPayload),
    "tor.log_warning": (EventCategory.TOR, GenericDomainPayload),
    "tor.orconn_changed": (EventCategory.TOR, GenericDomainPayload),
    "tor.circuit_minor": (EventCategory.TOR, GenericDomainPayload),
    "emulation.conditions_applied": (EventCategory.EMULATION, GenericDomainPayload),
    "emulation.conditions_cleared": (EventCategory.EMULATION, GenericDomainPayload),
    "emulation.partition_applied": (EventCategory.EMULATION, GenericDomainPayload),
    "emulation.partition_healed": (EventCategory.EMULATION, GenericDomainPayload),
    "emulation.node_failure_injected": (EventCategory.EMULATION, GenericDomainPayload),
    "emulation.node_recovered": (EventCategory.EMULATION, GenericDomainPayload),
    "traffic.generator_started": (EventCategory.TRAFFIC, GenericDomainPayload),
    "traffic.generator_stopped": (EventCategory.TRAFFIC, GenericDomainPayload),
    "traffic.probe_failed": (EventCategory.TRAFFIC, GenericDomainPayload),
    "capture.started": (EventCategory.CAPTURE, GenericDomainPayload),
    "capture.rotated": (EventCategory.CAPTURE, GenericDomainPayload),
    "capture.stopped": (EventCategory.CAPTURE, GenericDomainPayload),
    "capture.limit_reached": (EventCategory.CAPTURE, GenericDomainPayload),
    "capture.analysis_completed": (EventCategory.CAPTURE, GenericDomainPayload),
    "attack.started": (EventCategory.ATTACK, GenericDomainPayload),
    "attack.node_compromise_simulated": (EventCategory.ATTACK, NodeCompromisePayload),
    "attack.selective_drop_applied": (EventCategory.ATTACK, GenericDomainPayload),
    "attack.exhaustion_started": (EventCategory.ATTACK, GenericDomainPayload),
    "attack.stopped": (EventCategory.ATTACK, GenericDomainPayload),
    "defence.activated": (EventCategory.DEFENCE, GenericDomainPayload),
    "defence.node_isolated": (EventCategory.DEFENCE, NodeIsolatedPayload),
    "defence.padding_enabled": (EventCategory.DEFENCE, GenericDomainPayload),
    "defence.shaping_applied": (EventCategory.DEFENCE, GenericDomainPayload),
    "defence.dos_defense_applied": (EventCategory.DEFENCE, GenericDomainPayload),
    "defence.anomaly_detected": (EventCategory.DEFENCE, GenericDomainPayload),
    "defence.config_drift_detected": (EventCategory.DEFENCE, GenericDomainPayload),
    "defence.comparison_completed": (EventCategory.DEFENCE, GenericDomainPayload),
    "defence.deactivated": (EventCategory.DEFENCE, GenericDomainPayload),
    "experiment.created": (EventCategory.EXPERIMENT, GenericDomainPayload),
    "experiment.validated": (EventCategory.EXPERIMENT, GenericDomainPayload),
    "experiment.preflight_passed": (EventCategory.EXPERIMENT, GenericDomainPayload),
    "experiment.refused": (EventCategory.EXPERIMENT, GenericDomainPayload),
    "experiment.run_started": (EventCategory.EXPERIMENT, GenericDomainPayload),
    "experiment.phase_started": (EventCategory.EXPERIMENT, GenericDomainPayload),
    "experiment.phase_completed": (EventCategory.EXPERIMENT, GenericDomainPayload),
    "experiment.run_completed": (EventCategory.EXPERIMENT, GenericDomainPayload),
    "experiment.run_failed": (EventCategory.EXPERIMENT, GenericDomainPayload),
    "experiment.stopped": (EventCategory.EXPERIMENT, GenericDomainPayload),
    "research.analysis_queued": (EventCategory.EXPERIMENT, GenericDomainPayload),
    "research.analysis_completed": (EventCategory.EXPERIMENT, GenericDomainPayload),
    "research.analysis_failed": (EventCategory.EXPERIMENT, GenericDomainPayload),
    # Phase 14: Geo-Infrastructure, Subsea Cables, Satellites, Censorship, Conflux & Command Dock
    "geo.physics_applied": (EventCategory.EMULATION, GenericDomainPayload),
    "geo.cable_toggled": (EventCategory.EMULATION, GenericDomainPayload),
    "geo.satellite_toggled": (EventCategory.EMULATION, GenericDomainPayload),
    "geo.circuit_failover": (EventCategory.TOR, GenericDomainPayload),
    "geo.censorship_updated": (EventCategory.EMULATION, GenericDomainPayload),
    "geo.conflux_updated": (EventCategory.TOR, GenericDomainPayload),
    "geo.command_visual": (EventCategory.ATTACK, GenericDomainPayload),
    # Phase 15: BGP Prefix Hijacking, Asymmetric RAPTOR & RPKI / Counter-RAPTOR
    "geo.bgp_hijack_updated": (EventCategory.ATTACK, GenericDomainPayload),
    "geo.bgp_hijack_deflected": (EventCategory.DEFENCE, GenericDomainPayload),
    "geo.correlation_risk_alert": (EventCategory.ATTACK, GenericDomainPayload),
    "geo.rpki_defense_updated": (EventCategory.DEFENCE, GenericDomainPayload),
    "geo.circuit_evacuated": (EventCategory.TOR, GenericDomainPayload),
    # Phase 16: Tor v3 Onion Service Equi-X Proof-of-Work & Intro-Point DoS Defense
    "geo.onion_flood_updated": (EventCategory.ATTACK, GenericDomainPayload),
    "geo.onion_pow_updated": (EventCategory.DEFENCE, GenericDomainPayload),
    # Phase 17: Adaptive Circuit Padding State Machine & Reproducible Research Bundle Export
    "geo.circuit_padding_updated": (EventCategory.DEFENCE, GenericDomainPayload),
    "geo.research_bundle_exported": (EventCategory.EXPERIMENT, GenericDomainPayload),
    # Phase 18: Explicit Live World (Tor Onionoo) & Intelligence Agency Tradecraft Simulator
    "geo.live_world_updated": (EventCategory.SYSTEM, GenericDomainPayload),
    "geo.agency_profile_updated": (EventCategory.ATTACK, GenericDomainPayload),
    "geo.agency_operation_updated": (EventCategory.ATTACK, GenericDomainPayload),
}


def validate_event_payload(event_type: str, payload: dict[str, Any]) -> tuple[EventCategory, dict[str, Any]]:
    """Validate `event_type` against the registry and normalize its payload."""
    entry = EVENT_PAYLOAD_REGISTRY.get(event_type)
    if entry is None:
        raise OnyxError(
            "UNREGISTERED_EVENT_TYPE",
            f"Event type '{event_type}' is not registered in EVENT_PAYLOAD_REGISTRY.",
            http_status=400,
        )
    category, schema = entry
    validated = schema.model_validate(payload)
    return category, validated.model_dump(mode="json")
