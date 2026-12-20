"""FastAPI application factory and lifespan orchestration for the ONYX control plane."""

from __future__ import annotations

import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import __version__
from app.api.routes import attacks as attacks_routes
from app.api.routes import auth as auth_routes
from app.api.routes import captures as captures_routes
from app.api.routes import defences as defences_routes
from app.api.routes import deployments as deployments_routes
from app.api.routes import emulation as emulation_routes
from app.api.routes import events as events_routes
from app.api.routes import experiments as experiments_routes
from app.api.routes import geo as geo_routes
from app.api.routes import protocols as protocols_routes
from app.api.routes import reports as reports_routes
from app.api.routes import research as research_routes
from app.api.routes import system as system_routes
from app.api.routes import topologies as topologies_routes
from app.api.routes import tor as tor_routes
from app.api.routes import traffic as traffic_routes
from app.api.websocket import hub as ws_hub
from app.attacks.service import AttackService
from app.capture.service import CaptureService
from app.core.config import ResourceProfile, Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.events import EventBus
from app.core.jobs import JobRunner
from app.core.logging import configure_logging, get_logger
from app.core.provenance import Mode
from app.core.security import CSRF_HEADER_NAME, TokenManager
from app.database.engine import DatabaseManager
from app.database.migrate import apply_migrations
from app.database.repositories.system import SystemSettingsRepository
from app.defenses.service import DefenceService
from app.experiments.engine import ExperimentService
from app.geo.service import GeoInfrastructureService
from app.infrastructure.labd_client import LabdClient
from app.infrastructure.tor.manager import TorDeploymentManager
from app.monitoring.resources import ResourceSampler
from app.network.emulation import EmulationService
from app.protocols.tunnel_lab import TunnelLabService
from app.reporting.service import ReportService
from app.research.seed import ensure_seeded_research_datasets
from app.research.service import ResearchService
from app.traffic.service import TrafficService

logger = get_logger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Construct the ONYX FastAPI application. Disk/DB initialization runs inside lifespan."""
    cfg = settings or get_settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        configure_logging(level=cfg.log_level, log_format=cfg.log_format, log_dir=cfg.log_dir)
        runtime_fstype = cfg.ensure_directories()

        token_manager = TokenManager(
            cfg.resolved_api_token_file,
            cors_origins=cfg.cors_origins,
            ws_require_auth=cfg.ws_require_auth,
            auth_mode=cfg.auth_mode,
        )
        db = DatabaseManager(cfg.resolved_database_url)
        await apply_migrations(db.engine)

        persisted_profile = cfg.profile
        async with db.read_session() as session:
            saved = await SystemSettingsRepository.get_value(session, "active_profile")
            if saved and isinstance(saved.get("profile"), str):
                try:
                    persisted_profile = ResourceProfile(saved["profile"])
                except ValueError:
                    persisted_profile = cfg.profile

        bus = EventBus(db)
        jobs = JobRunner(
            db,
            bus,
            max_workers=cfg.analysis_workers,
            threads_per_worker=cfg.analysis_threads,
        )
        await jobs.start()

        sampler = ResourceSampler(cfg, bus)
        sampler.active_profile = persisted_profile
        sampler.start()

        labd_client = LabdClient(cfg.resolved_labd_socket)
        tor_manager = TorDeploymentManager(
            settings=cfg,
            db=db,
            bus=bus,
            sampler=sampler,
            labd_client=labd_client,
        )
        await tor_manager.startup_reconcile()

        emulation_service = EmulationService(
            db=db,
            bus=bus,
            tor_manager=tor_manager,
            labd_client=labd_client,
        )
        traffic_service = TrafficService(
            db=db,
            bus=bus,
            tor_manager=tor_manager,
            labd_client=labd_client,
        )
        capture_service = CaptureService(
            settings=cfg,
            db=db,
            bus=bus,
            sampler=sampler,
            tor_manager=tor_manager,
            labd_client=labd_client,
            emulation_service=emulation_service,
        )
        attack_service = AttackService(
            settings=cfg,
            db=db,
            bus=bus,
            sampler=sampler,
            tor_manager=tor_manager,
            labd_client=labd_client,
            emulation_service=emulation_service,
            traffic_service=traffic_service,
            capture_service=capture_service,
        )
        await attack_service.startup_initialize()
        defence_service = DefenceService(
            settings=cfg,
            db=db,
            bus=bus,
            tor_manager=tor_manager,
            labd_client=labd_client,
            emulation_service=emulation_service,
            traffic_service=traffic_service,
            attack_service=attack_service,
        )
        research_service = ResearchService(
            settings=cfg,
            db=db,
            bus=bus,
            tor_manager=tor_manager,
            capture_service=capture_service,
            attack_service=attack_service,
        )
        experiment_service = ExperimentService(
            settings=cfg,
            db=db,
            bus=bus,
            sampler=sampler,
            labd_client=labd_client,
            tor_manager=tor_manager,
            emulation_service=emulation_service,
            traffic_service=traffic_service,
            capture_service=capture_service,
            attack_service=attack_service,
            defence_service=defence_service,
            research_service=research_service,
        )
        await experiment_service.startup()
        if cfg.env != "test":
            try:
                await ensure_seeded_research_datasets(db=db, settings=cfg)
            except Exception as seed_exc:
                logger.warning("research_dataset_seed_skipped", error=str(seed_exc))
        report_service = ReportService(settings=cfg, db=db, bus=bus)
        geo_service = GeoInfrastructureService(
            settings=cfg,
            db=db,
            bus=bus,
            sampler=sampler,
            labd_client=labd_client,
            tor_manager=tor_manager,
            emulation_service=emulation_service,
            attack_service=attack_service,
            defence_service=defence_service,
        )

        application.state.settings = cfg
        application.state.runtime_fstype = runtime_fstype
        application.state.started_monotonic = time.monotonic()
        application.state.token_manager = token_manager
        application.state.db = db
        application.state.bus = bus
        application.state.jobs = jobs
        application.state.sampler = sampler
        application.state.labd_client = labd_client
        application.state.tor_manager = tor_manager
        application.state.emulation_service = emulation_service
        application.state.traffic_service = traffic_service
        application.state.capture_service = capture_service
        application.state.attack_service = attack_service
        application.state.defence_service = defence_service
        application.state.research_service = research_service
        application.state.experiment_service = experiment_service
        application.state.report_service = report_service
        application.state.geo_service = geo_service
        application.state.tunnel_lab = TunnelLabService(settings=cfg, db=db, bus=bus)

        await bus.publish(
            event_type="system.startup",
            payload={
                "version": __version__,
                "deployment": cfg.deployment,
                "profile": persisted_profile.value,
                "runtime_fstype": runtime_fstype,
            },
            source="core.lifespan",
            mode=Mode.REAL,
        )
        logger.info(
            "onyx_backend_started",
            version=__version__,
            host=cfg.host,
            port=cfg.port,
            deployment=cfg.deployment,
            profile=persisted_profile.value,
            runtime_dir=str(cfg.resolved_runtime_dir),
            runtime_fstype=runtime_fstype,
            token_file=str(cfg.resolved_api_token_file),
        )

        try:
            yield
        finally:
            await report_service.cancel_all_tasks()
            await experiment_service.shutdown()
            await research_service.cancel_all_tasks()
            await defence_service.deactivate_all_active(actor="shutdown")
            await attack_service.stop_all_active(actor="shutdown")
            await traffic_service.stop_all_generators()
            await capture_service.stop_all_active(actor="shutdown")
            await tor_manager.shutdown_all()
            await sampler.stop()
            await jobs.stop()
            await bus.publish(
                event_type="system.shutdown",
                payload={"version": __version__},
                source="core.lifespan",
                mode=Mode.REAL,
            )
            await db.dispose()
            logger.info("onyx_backend_stopped")

    application = FastAPI(
        title="ONYX — Onion Network eXperimentation & Analysis",
        description=(
            "Control plane API and WebSocket hub for private Tor network experimentation, "
            "kernel network emulation, packet metadata analysis, and reproducible security research."
        ),
        version=__version__,
        lifespan=lifespan,
    )

    application.add_middleware(TrustedHostMiddleware, allowed_hosts=cfg.allowed_hosts)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", CSRF_HEADER_NAME, "If-Match", "X-Request-ID"],
        expose_headers=["ETag", "X-ONYX-Document-SHA256", "X-ONYX-Artifact-SHA256", "X-Request-ID"],
    )

    @application.middleware("http")
    async def bind_request_context(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        req_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=req_id)
        response = await call_next(request)
        response.headers["X-Request-ID"] = req_id
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if request.url.path.startswith("/api/v1/auth/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    register_exception_handlers(application)

    application.include_router(auth_routes.router, prefix="/api/v1")
    application.include_router(system_routes.router, prefix="/api/v1")
    application.include_router(events_routes.router, prefix="/api/v1")
    application.include_router(topologies_routes.router, prefix="/api/v1")
    application.include_router(deployments_routes.router, prefix="/api/v1")
    application.include_router(tor_routes.router, prefix="/api/v1")
    application.include_router(protocols_routes.router, prefix="/api/v1")
    application.include_router(emulation_routes.router, prefix="/api/v1")
    application.include_router(traffic_routes.router, prefix="/api/v1")
    application.include_router(captures_routes.router, prefix="/api/v1")
    application.include_router(attacks_routes.router, prefix="/api/v1")
    application.include_router(defences_routes.router, prefix="/api/v1")
    application.include_router(research_routes.router, prefix="/api/v1")
    application.include_router(experiments_routes.router, prefix="/api/v1")
    application.include_router(reports_routes.router, prefix="/api/v1")
    application.include_router(geo_routes.router, prefix="/api/v1")
    application.include_router(ws_hub.router)

    return application


app = create_app()
