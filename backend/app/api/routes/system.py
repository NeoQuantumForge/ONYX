"""System health, capabilities, live resources, environment, diagnostics, profile, and emergency stop."""

from __future__ import annotations

import time
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from app import __version__
from app.api.schemas import (
    CapabilityReportResponse,
    DatabaseDiagnosticsResponse,
    DatabaseHealthResponse,
    DiagnosticsSnapshotResponse,
    EnvironmentSnapshotResponse,
    EventBusDiagnostics,
    HealthResponse,
    JobRunnerDiagnostics,
    PanicResponse,
    ProfileUpdateResponse,
    ResourceSnapshotResponse,
    SamplerDiagnostics,
)
from app.core.config import ResourceProfile, Settings
from app.core.event_types import EventSeverity
from app.core.events import EventBus
from app.core.jobs import JobRunner
from app.core.permissions import require_operator
from app.core.provenance import Mode
from app.database.engine import DatabaseManager
from app.database.repositories.events import EventRepository
from app.database.repositories.system import AuditRepository, SystemSettingsRepository
from app.infrastructure.capabilities import collect_environment_snapshot, inspect_capabilities
from app.monitoring.resources import ResourceSampler

router = APIRouter(prefix="/system", tags=["system"])


class ProfileUpdateRequest(BaseModel):
    profile: ResourceProfile


class PanicRequest(BaseModel):
    reason: str = Field(default="Operator triggered emergency stop", max_length=256)


@router.get("/health", response_model=HealthResponse)
async def get_health(request: Request) -> HealthResponse:
    db: DatabaseManager = request.app.state.db
    bus: EventBus = request.app.state.bus
    sampler: ResourceSampler = request.app.state.sampler
    started_mono: float = request.app.state.started_monotonic
    runtime_fstype: str = request.app.state.runtime_fstype

    db_status = await db.health_check()
    as_of_seq = await bus.latest_seq()
    return HealthResponse(
        status="ok" if db_status["ok"] else "degraded",
        version=__version__,
        timestamp=datetime.now(UTC),
        uptime_s=round(time.monotonic() - started_mono, 2),
        runtime_fstype=runtime_fstype,
        active_profile=sampler.active_profile,
        database=DatabaseHealthResponse(**db_status),
        as_of_seq=as_of_seq,
    )


@router.get("/capabilities", response_model=CapabilityReportResponse)
async def get_capabilities(request: Request) -> CapabilityReportResponse:
    settings: Settings = request.app.state.settings
    bus: EventBus = request.app.state.bus
    report = inspect_capabilities(settings)
    as_of_seq = await bus.latest_seq()
    return CapabilityReportResponse(**report.model_dump(), as_of_seq=as_of_seq)


@router.get("/resources", response_model=ResourceSnapshotResponse)
async def get_resources(request: Request) -> ResourceSnapshotResponse:
    sampler: ResourceSampler = request.app.state.sampler
    bus: EventBus = request.app.state.bus
    snap = sampler.snapshot_now()
    as_of_seq = await bus.latest_seq()
    return ResourceSnapshotResponse(**snap.model_dump(), as_of_seq=as_of_seq)


@router.get("/environment", response_model=EnvironmentSnapshotResponse)
async def get_environment(request: Request) -> EnvironmentSnapshotResponse:
    settings: Settings = request.app.state.settings
    sampler: ResourceSampler = request.app.state.sampler
    bus: EventBus = request.app.state.bus
    env = collect_environment_snapshot(settings)
    env["profile"] = sampler.active_profile
    env["as_of_seq"] = await bus.latest_seq()
    return EnvironmentSnapshotResponse(**env)


@router.get("/diagnostics", response_model=DiagnosticsSnapshotResponse)
async def get_diagnostics(request: Request) -> DiagnosticsSnapshotResponse:
    """Internal self-observability counters so platform bottlenecks are separable from Tor metrics."""
    db: DatabaseManager = request.app.state.db
    bus: EventBus = request.app.state.bus
    jobs: JobRunner = request.app.state.jobs
    sampler: ResourceSampler = request.app.state.sampler
    async with db.read_session() as session:
        stored_events = await EventRepository.count(session)
        _, max_seq = await EventRepository.bounds(session)

    sampler_diag = sampler.diagnostics_dict()
    return DiagnosticsSnapshotResponse(
        as_of_seq=max_seq,
        event_bus=EventBusDiagnostics(
            stored_events=stored_events,
            published_since_boot=bus.published_count,
            active_event_subscribers=bus.active_subscriber_count,
            active_metric_subscribers=bus.active_metric_subscriber_count,
            overflow_disconnects=bus.overflow_disconnects,
            metrics_batches_sent=bus.metrics_batches_sent,
        ),
        database=DatabaseDiagnosticsResponse(
            dialect=db.diagnostics.dialect,
            write_count=db.diagnostics.write_count,
            avg_write_ms=db.diagnostics.avg_write_ms,
            max_write_ms=db.diagnostics.max_write_ms,
        ),
        jobs=JobRunnerDiagnostics(
            max_workers=jobs.max_workers,
            threads_per_worker=jobs.threads_per_worker,
            active_jobs=jobs.active_job_count,
            reconciled_orphans_on_boot=jobs.reconciled_orphans,
        ),
        sampler=SamplerDiagnostics(
            active_profile=sampler.active_profile,
            interval_s=float(sampler_diag["interval_s"]),
            running=bool(sampler_diag["running"]),
        ),
    )


@router.put("/profile", response_model=ProfileUpdateResponse)
async def update_profile(
    body: ProfileUpdateRequest,
    request: Request,
    actor: str = Depends(require_operator),
) -> ProfileUpdateResponse:
    """Atomically persist the new operating profile, audit entry, and event via transactional outbox."""
    db: DatabaseManager = request.app.state.db
    bus: EventBus = request.app.state.bus
    sampler: ResourceSampler = request.app.state.sampler
    previous = sampler.active_profile

    async with db.write_session() as session:
        await SystemSettingsRepository.set_value(session, "active_profile", {"profile": body.profile.value})
        await AuditRepository.record(
            session,
            actor=actor,
            action="system.update_profile",
            target="resource_profile",
            outcome="ok",
            details={"previous": previous.value, "new": body.profile.value},
        )
        envelope = await bus.stage_in_tx(
            session,
            event_type="system.profile_changed",
            payload={
                "previous_profile": previous.value,
                "new_profile": body.profile.value,
                "actor": actor,
            },
            source="api.system",
            mode=Mode.REAL,
            severity=EventSeverity.NOTICE,
        )

    sampler.active_profile = body.profile
    bus.fanout(envelope)
    snap = sampler.snapshot_now()
    return ProfileUpdateResponse(
        profile=body.profile,
        admission=snap.admission,
        as_of_seq=envelope.seq,
    )


@router.post("/panic", response_model=PanicResponse)
async def trigger_emergency_stop(
    request: Request,
    body: PanicRequest | None = None,
    actor: str = Depends(require_operator),
) -> PanicResponse:
    """Emergency stop: cancels active background jobs and (Phase 7+) triggers labd panic cleanup."""
    db: DatabaseManager = request.app.state.db
    bus: EventBus = request.app.state.bus
    jobs: JobRunner = request.app.state.jobs
    reason = body.reason if body is not None else "Operator triggered emergency stop"

    stopped_jobs = await jobs.cancel_all()
    tor_manager = getattr(request.app.state, "tor_manager", None)
    stopped_deployments = 0
    if tor_manager is not None:
        stopped_deployments = await tor_manager.shutdown_all()

    async with db.write_session() as session:
        await AuditRepository.record(
            session,
            actor=actor,
            action="system.panic",
            target="laboratory",
            outcome="ok",
            details={
                "reason": reason,
                "stopped_jobs": stopped_jobs,
                "stopped_deployments": stopped_deployments,
                "labd_connected": False,
            },
        )
        envelope = await bus.stage_in_tx(
            session,
            event_type="infra.panic",
            payload={
                "actor": actor,
                "reason": reason,
                "stopped_jobs": stopped_jobs,
                "stopped_deployments": stopped_deployments,
            },
            source="api.system",
            mode=Mode.REAL,
            severity=EventSeverity.CRITICAL,
        )
    bus.fanout(envelope)
    return PanicResponse(
        status="halted",
        stopped_jobs=stopped_jobs,
        labd_notified=False,
        event_seq=envelope.seq,
        as_of_seq=envelope.seq,
    )
