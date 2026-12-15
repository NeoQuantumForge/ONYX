"""Pydantic domain models for Phase 12 Experiment Management, Catalogue, and Playback."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.network.links import LinkConditions


class ExperimentLifecycleStatus(StrEnum):
    """Canonical experiment definition status."""

    DRAFT = "draft"
    VALIDATED = "validated"
    ARCHIVED = "archived"


class RunStatus(StrEnum):
    """Canonical experiment run state machine (ARCHITECTURE.md §6)."""

    QUEUED = "queued"
    PREFLIGHT = "preflight"
    REFUSED = "refused"
    DEPLOYING = "deploying"
    RUNNING = "running"
    STOPPING = "stopping"
    CLEANING_UP = "cleaning_up"
    COMPLETED = "completed"
    COMPLETED_WITH_CLEANUP_ERRORS = "completed_with_cleanup_errors"
    FAILED = "failed"
    STOPPED = "stopped"


class CleanupStatus(StrEnum):
    PENDING = "pending"
    OK = "ok"
    PARTIAL = "partial"
    FAILED = "failed"


class InfrastructureSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tor_backend: Literal["loopback", "namespaced"] = "loopback"
    resource_profile: Literal["lightweight", "research", "advanced"] = "lightweight"
    reuse_deployment_id: str | None = None
    auto_cleanup: bool = True


class TrafficPhaseSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: Literal["direct", "tor_socks", "onion_service"] = "tor_socks"
    transport: Literal["http", "https", "tcp", "udp", "icmp_probe"] = "http"
    pattern: Literal["constant", "bursty", "bulk", "interactive", "probe_rtt", "circuit_build"] = "probe_rtt"
    source_node: str | None = None
    target_node: str | None = None
    rate_rps: float = Field(default=1.0, ge=0.05, le=200.0)
    payload_bytes: int = Field(default=4096, ge=64, le=10_485_760)
    probe_count: int = Field(default=5, ge=1, le=200)
    clients: int = Field(default=1, ge=1, le=32)


class CapturePhaseSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    vantage: str = Field(default="client_uplink", min_length=2, max_length=64)
    nodes: list[str] = Field(default_factory=lambda: ["first_client"])
    bpf_filter: str = Field(default="", max_length=512)
    snaplen: int = Field(default=256, ge=64, le=262144)


class FaultPhaseSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["partition", "node_fail"]
    target_nodes: list[str] = Field(default_factory=list)
    set_a: list[str] = Field(default_factory=list)
    set_b: list[str] = Field(default_factory=list)
    method: Literal["process_kill", "interface_down"] = "process_kill"
    heal_after_s: int | None = Field(default=None, ge=1, le=3600)


class AttackPhaseSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_id: str = Field(min_length=2, max_length=32)
    target_nodes: list[str] = Field(default_factory=list)
    config: dict[str, Any] = Field(default_factory=dict)


class DefencePhaseSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: str = Field(min_length=2, max_length=64)
    target_nodes: list[str] = Field(default_factory=list)
    config: dict[str, Any] = Field(default_factory=dict)
    hypothesis: str = Field(default="", max_length=512)


class PhaseSpec(BaseModel):
    """Single declared phase inside an ExperimentDefinition (TECHNICAL_DESIGN.md §3)."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=64)
    duration_s: int = Field(default=10, ge=5, le=86_400)
    warmup_s: int = Field(default=1, ge=0, le=600)
    conditions: dict[str, LinkConditions] = Field(default_factory=dict)
    faults: list[FaultPhaseSpec] = Field(default_factory=list)
    attack: AttackPhaseSpec | None = None
    defence: DefencePhaseSpec | None = None
    traffic: list[TrafficPhaseSpec] = Field(default_factory=list)
    captures: list[CapturePhaseSpec] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_warmup(self) -> PhaseSpec:
        if self.warmup_s >= self.duration_s:
            self.warmup_s = max(0, self.duration_s // 5)
        return self


class AnalysisPhaseSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["statistics", "correlation", "fingerprinting", "anomaly", "comparison"]
    params: dict[str, Any] = Field(default_factory=dict)


class ExperimentDefinitionModel(BaseModel):
    """Repeatable, versioned experiment specification (TECHNICAL_DESIGN.md §3)."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=160)
    objective: str = Field(min_length=4, max_length=1000)
    description: str = Field(default="", max_length=4000)
    topology_id: str = Field(min_length=3, max_length=64)
    topology_revision: int = Field(default=1, ge=1)
    infrastructure: InfrastructureSpec = Field(default_factory=InfrastructureSpec)
    adversary_profile_id: str | None = Field(default=None, max_length=64)
    phases: list[PhaseSpec] = Field(min_length=1, max_length=32)
    analyses: list[AnalysisPhaseSpec] = Field(default_factory=list)
    repetitions: int = Field(default=1, ge=1, le=100)
    seed: int = Field(default=424242, ge=0, le=2_147_483_647)
    resource_profile: Literal["lightweight", "research", "advanced"] = "lightweight"
    catalogue_ref: str | None = Field(default=None, max_length=96)
    limitations: list[str] = Field(default_factory=list)
    decision_thresholds: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _validate_unique_phase_names(self) -> ExperimentDefinitionModel:
        seen: set[str] = set()
        for phase in self.phases:
            if phase.name in seen:
                msg = f"Duplicate phase name '{phase.name}' inside experiment definition."
                raise ValueError(msg)
            seen.add(phase.name)
        return self


class CatalogueTopologyHint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    template: Literal["lab-min", "lab-min-ns", "lab-small", "lab-small-ns"] = "lab-min"
    tor_backend: Literal["loopback", "namespaced"] = "loopback"
    clients: int = Field(default=1, ge=1, le=32)


class ScenarioTemplateModel(BaseModel):
    """Schema for `experiments/scenarios/SNN-<slug>.yaml` catalogue templates."""

    model_config = ConfigDict(extra="forbid")

    scenario_id: str = Field(pattern=r"^S(0[1-9]|[12][0-9]|30)$")
    catalogue_ref: str = Field(min_length=4, max_length=96)
    category: Literal[
        "normal_operation",
        "network_conditions",
        "adversarial_research",
        "defensive_research",
    ]
    name: str = Field(min_length=3, max_length=160)
    objective: str = Field(min_length=5, max_length=1000)
    description: str = Field(default="", max_length=4000)
    methodology: str = Field(min_length=5, max_length=2000)
    prerequisites: list[Literal["L", "N", "C", "PT", "SIM"]] = Field(min_length=1)
    topology: CatalogueTopologyHint = Field(default_factory=CatalogueTopologyHint)
    infrastructure: InfrastructureSpec = Field(default_factory=InfrastructureSpec)
    adversary_profile: str | None = None
    seed: int = Field(default=424242, ge=0, le=2_147_483_647)
    repetitions: int = Field(default=1, ge=1, le=100)
    phases: list[PhaseSpec] = Field(min_length=1)
    analysis: list[AnalysisPhaseSpec] = Field(default_factory=list)
    measurements: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class ValidationIssueModel(BaseModel):
    level: Literal["error", "warning"]
    code: str
    message: str
    path: str | None = None


class ExperimentValidationReport(BaseModel):
    experiment_id: str
    version: int
    valid: bool
    error_count: int
    warning_count: int
    issues: list[ValidationIssueModel]
    checked_at: datetime


def canonical_definition_sha256(definition: dict[str, Any]) -> str:
    """Compute a deterministic SHA-256 over a canonical JSON representation."""
    encoded = json.dumps(definition, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def derive_repetition_seed(base_seed: int, repetition: int, *, salt: str = "onyx-exp") -> int:
    """Derive a reproducible 31-bit integer seed for repetition `k` from `(base_seed, repetition)`."""
    digest = hashlib.sha256(f"{salt}:{base_seed}:rep:{repetition}".encode()).digest()
    return int.from_bytes(digest[:4], "big") & 0x7FFFFFFF
