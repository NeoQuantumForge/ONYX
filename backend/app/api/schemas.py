"""Canonical Pydantic response schemas for OpenAPI contract generation."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from app.core.config import ResourceProfile
from app.core.event_types import EventEnvelope
from app.infrastructure.capabilities import CapabilityReport
from app.monitoring.resources import AdmissionBudget, ResourceSnapshot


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
