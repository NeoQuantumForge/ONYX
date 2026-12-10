"""Attack Laboratory & Adversary Model Engine service (Phase 9).

Orchestrates:
  - Adversary profile storage, validation, and strict VisibilityContext enforcement
  - Pre-execution safety validation (`experiment.refused` on failure)
  - S13-S16 Relay Compromise designation + live CIRC impact measurement
  - S17-S20 Traffic-analysis data collection pipelines (adversary view vs ground truth separated)
  - S21 Sybil modelling (Deployed REAL + Monte Carlo SIMULATED)
  - S22 Selective packet dropping (kernel nftables/tc + statistical significance test)
  - S23 Controlled availability degradation with hard profile bounds and live Resource Watchdog
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import random
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import psutil
from sqlalchemy import select

from app.attacks.adversary import (
    AdversaryProfileModel,
    VisibilityContext,
    builtin_adversary_profiles,
)
from app.attacks.catalogue import (
    ATTACK_CATALOGUE,
    ATTACK_CATALOGUE_BY_ID,
    assemble_limitations,
)
from app.attacks.compromise import compute_compromise_impact
from app.attacks.stats import compare_failure_rates
from app.attacks.sybil import SybilMonteCarloRequest, run_sybil_monte_carlo
from app.capture.service import CaptureService
from app.core.config import PROFILE_GUIDANCE, Settings
from app.core.errors import (
    NotFoundError,
    OnyxError,
    SafetyValidationError,
)
from app.core.event_types import EventSeverity, SubjectRef
from app.core.events import EventBus, generate_prefixed_id
from app.core.logging import get_logger
from app.core.provenance import REAL_INFRA_WRITER, SIMULATION_MODEL_WRITER, Mode
from app.database.engine import DatabaseManager
from app.database.models import AttackRecord, CaptureRecord, EventRecord
from app.database.repositories.attacks import AdversaryProfileRepository, AttackRepository
from app.database.repositories.deployments import DeploymentRepository
from app.database.repositories.measurements import MeasurementRepository
from app.database.repositories.system import AuditRepository
from app.infrastructure.labd_client import LabdClient
from app.infrastructure.tor.manager import LiveDeploymentState, TorDeploymentManager
from app.infrastructure.tor.process import probe_http_via_socks5h
from app.monitoring.resources import ResourceSampler
from app.network.emulation import EmulationService
from app.protocols.registry import NodeKind
from app.traffic.service import TrafficService

logger = get_logger(__name__)


@dataclass
class ActiveAttackHandle:
    attack_id: str
    deployment_id: str
    scenario_id: str
    kind: str
    compromised_node_ids: list[str] = field(default_factory=list)
    capture_ids: list[str] = field(default_factory=list)
    drop_rules: list[tuple[str, str]] = field(default_factory=list)  # (ns, drop_id)
    partition_ids: list[str] = field(default_factory=list)
    loadgen_proc_ids: list[str] = field(default_factory=list)
    local_load_task: asyncio.Task[None] | None = None
    watchdog_task: asyncio.Task[None] | None = None
    stop_event: asyncio.Event = field(default_factory=asyncio.Event)
    stats_file: Path | None = None
    target_node_id: str | None = None
    watchdog_cpu_pct: float = 90.0
    watchdog_cpu_sustain_s: float = 30.0
    watchdog_min_ram_bytes: int = 1024**3


def _build_node_aliases(live: LiveDeploymentState | None) -> dict[str, set[str]]:
    if live is None:
        return {}
    aliases: dict[str, set[str]] = {}
    for node in live.topology.nodes:
        aliases[node.id] = {node.id, node.name}
    return aliases


def _resolve_node_in_deployment(live: LiveDeploymentState, ref: str) -> str | None:
    for node in live.topology.nodes:
        if node.id == ref or node.name == ref:
            return node.id
    return None


def _is_relay_kind(kind: NodeKind) -> bool:
    return kind in (
        NodeKind.GUARD,
        NodeKind.MIDDLE,
        NodeKind.EXIT,
        NodeKind.BRIDGE,
        NodeKind.DIR_AUTH,
    )


class AttackService:
    """Control-plane coordinator for the ONYX Attack Laboratory and Adversary Model Engine."""

    def __init__(
        self,
        *,
        settings: Settings,
        db: DatabaseManager,
        bus: EventBus,
        sampler: ResourceSampler,
        tor_manager: TorDeploymentManager,
        labd_client: LabdClient,
        emulation_service: EmulationService,
        traffic_service: TrafficService,
        capture_service: CaptureService,
    ) -> None:
        self.settings = settings
        self.db = db
        self.bus = bus
        self.sampler = sampler
        self.tor_manager = tor_manager
        self.labd = labd_client
        self.emulation = emulation_service
        self.traffic = traffic_service
        self.capture = capture_service
        self._active: dict[str, ActiveAttackHandle] = {}
        self._stop_locks: dict[str, asyncio.Lock] = {}

    @property
    def datasets_root(self) -> Path:
        root = (self.settings.resolved_data_dir / "datasets").resolve()
        root.mkdir(parents=True, exist_ok=True)
        return root

    def _stop_lock(self, attack_id: str) -> asyncio.Lock:
        lock = self._stop_locks.get(attack_id)
        if lock is None:
            lock = asyncio.Lock()
            self._stop_locks[attack_id] = lock
        return lock

    async def startup_initialize(self) -> None:
        """Seed built-in adversary profiles and reconcile any interrupted attacks on boot."""
        builtins = builtin_adversary_profiles()
        async with self.db.write_session() as session:
            for profile in builtins:
                existing = await AdversaryProfileRepository.get(session, profile.id)
                if existing is None or existing.builtin:
                    await AdversaryProfileRepository.upsert(
                        session,
                        profile_id=profile.id,
                        name=profile.name,
                        document=profile.model_dump(mode="json"),
                        builtin=True,
                    )
            interrupted = await AttackRepository.mark_interrupted_on_boot(session)
        if interrupted:
            logger.warning("attack_service_reconciled_interrupted", count=interrupted)

    # ------------------------------------------------------------------
    # Adversary Profiles & Visibility Enforcement
    # ------------------------------------------------------------------

    async def list_profiles(self) -> list[AdversaryProfileModel]:
        async with self.db.read_session() as session:
            rows = await AdversaryProfileRepository.list_all(session)
        return [AdversaryProfileModel.model_validate(r.document) for r in rows]

    async def get_profile(self, profile_id: str) -> AdversaryProfileModel:
        async with self.db.read_session() as session:
            row = await AdversaryProfileRepository.get(session, profile_id)
        if row is None:
            raise NotFoundError("adversary_profile", profile_id)
        return AdversaryProfileModel.model_validate(row.document)

    async def create_profile(
        self,
        profile: AdversaryProfileModel,
        *,
        actor: str = "operator",
    ) -> AdversaryProfileModel:
        doc = profile.model_copy(update={"builtin": False})
        async with self.db.write_session() as session:
            existing = await AdversaryProfileRepository.get(session, doc.id)
            if existing is not None:
                raise OnyxError(
                    "PROFILE_EXISTS",
                    f"Adversary profile '{doc.id}' already exists.",
                    http_status=409,
                )
            await AdversaryProfileRepository.upsert(
                session,
                profile_id=doc.id,
                name=doc.name,
                document=doc.model_dump(mode="json"),
                builtin=False,
            )
            await AuditRepository.record(
                session,
                actor=actor,
                action="adversary_profile.create",
                target=doc.id,
                outcome="ok",
                details={"name": doc.name, "capabilities": doc.capabilities},
            )
        return doc

    async def update_profile(
        self,
        profile_id: str,
        profile: AdversaryProfileModel,
        *,
        actor: str = "operator",
    ) -> AdversaryProfileModel:
        async with self.db.write_session() as session:
            existing = await AdversaryProfileRepository.get(session, profile_id)
            if existing is None:
                raise NotFoundError("adversary_profile", profile_id)
            if existing.builtin:
                raise OnyxError(
                    "BUILTIN_PROFILE_READONLY",
                    f"Built-in adversary profile '{profile_id}' cannot be modified; "
                    "create a custom clone instead.",
                    http_status=403,
                )
            doc = profile.model_copy(update={"id": profile_id, "builtin": False})
            await AdversaryProfileRepository.upsert(
                session,
                profile_id=profile_id,
                name=doc.name,
                document=doc.model_dump(mode="json"),
                builtin=False,
            )
            await AuditRepository.record(
                session,
                actor=actor,
                action="adversary_profile.update",
                target=profile_id,
                outcome="ok",
                details={"name": doc.name},
            )
        return doc

    async def delete_profile(self, profile_id: str, *, actor: str = "operator") -> bool:
        async with self.db.write_session() as session:
            existing = await AdversaryProfileRepository.get(session, profile_id)
            if existing is None:
                raise NotFoundError("adversary_profile", profile_id)
            if existing.builtin:
                raise OnyxError(
                    "BUILTIN_PROFILE_READONLY",
                    f"Built-in adversary profile '{profile_id}' cannot be deleted.",
                    http_status=403,
                )
            deleted = await AdversaryProfileRepository.delete(session, profile_id)
            await AuditRepository.record(
                session,
                actor=actor,
                action="adversary_profile.delete",
                target=profile_id,
                outcome="ok",
                details={},
            )
        return deleted

    def build_visibility_context(
        self,
        profile: AdversaryProfileModel,
        *,
        deployment_id: str | None = None,
    ) -> VisibilityContext:
        live = self.tor_manager.get_active(deployment_id)
        return VisibilityContext(profile=profile, node_aliases=_build_node_aliases(live))

    async def check_visibility(
        self,
        profile_id: str,
        *,
        deployment_id: str | None = None,
        capture_id: str | None = None,
        node: str | None = None,
        vantage: str | None = None,
        data_source: str = "pcap_metadata",
        step: Literal["inference", "evaluation"] = "inference",
        request_ground_truth: bool = False,
    ) -> dict[str, Any]:
        """Enforce VisibilityContext against a capture, node/vantage, or ground-truth request.

        Raises `AdversaryVisibilityViolationError` (HTTP 403, code `ADVERSARY_VISIBILITY_VIOLATION`)
        whenever the requested source lies outside the profile's declared observation_points.
        """
        profile = await self.get_profile(profile_id)
        ctx = self.build_visibility_context(profile, deployment_id=deployment_id)

        if request_ground_truth:
            ctx.assert_ground_truth_access(step=step)
            return {
                "allowed": True,
                "profile_id": profile_id,
                "requested_source": "ground_truth",
                "step": step,
                "reason": "Ground truth is accessible during evaluation scoring only.",
            }

        if capture_id is not None:
            async with self.db.read_session() as session:
                cap = await session.get(CaptureRecord, capture_id)
            if cap is None:
                raise NotFoundError("capture", capture_id)
            ctx.assert_capture_allowed(
                capture_id=cap.id,
                node_id=cap.node_id,
                node_name=cap.node_name,
                vantage=cap.vantage,
            )
            return {
                "allowed": True,
                "profile_id": profile_id,
                "capture_id": cap.id,
                "node_id": cap.node_id,
                "node_name": cap.node_name,
                "vantage": cap.vantage,
                "requested_source": "pcap_metadata",
                "reason": "Capture vantage matches profile observation_points with pcap_metadata enabled.",
            }

        if data_source == "pcap_metadata":
            ctx.assert_capture_allowed(
                capture_id="requested_vantage",
                node_id=node,
                node_name=node,
                vantage=vantage or "",
            )
        else:
            ctx.assert_event_source_allowed(
                node_id=node,
                node_name=node,
                data_source=data_source,
            )
        return {
            "allowed": True,
            "profile_id": profile_id,
            "node": node,
            "vantage": vantage,
            "requested_source": data_source,
            "reason": "Observation source is within the adversary profile's declared visibility boundary.",
        }

    async def get_profile_observations(
        self,
        profile_id: str,
        *,
        deployment_id: str | None = None,
        limit: int = 50,
    ) -> dict[str, Any]:
        """Return ONLY captures and control events visible through this profile's VisibilityContext."""
        profile = await self.get_profile(profile_id)
        live = self.tor_manager.get_active(deployment_id)
        ctx = VisibilityContext(profile=profile, node_aliases=_build_node_aliases(live))

        async with self.db.read_session() as session:
            cap_stmt = select(CaptureRecord).order_by(CaptureRecord.created_at.desc()).limit(limit)
            if live is not None:
                cap_stmt = cap_stmt.where(CaptureRecord.deployment_id == live.deployment_id)
            raw_caps = list((await session.execute(cap_stmt)).scalars().all())

            evt_stmt = select(EventRecord).order_by(EventRecord.seq.desc()).limit(limit * 2)
            raw_evts = list((await session.execute(evt_stmt)).scalars().all())

        cap_dicts = [
            {
                "id": c.id,
                "node_id": c.node_id,
                "node_name": c.node_name,
                "vantage": c.vantage,
                "packets": c.packets,
                "wire_bytes": c.wire_bytes,
                "status": c.status,
                "sha256": c.sha256,
            }
            for c in raw_caps
        ]
        evt_dicts = [
            {
                "seq": e.seq,
                "event_type": e.event_type,
                "category": e.category,
                "mode": e.mode,
                "timestamp": e.timestamp.isoformat(),
                "subject": e.subject,
                "payload": e.payload,
            }
            for e in raw_evts
            if e.category in ("tor", "capture", "attack", "infra")
        ]

        allowed_caps, excluded_caps = ctx.filter_captures(cap_dicts)
        allowed_evts, excluded_evts = ctx.filter_events(evt_dicts, data_source="own_control_events")

        return {
            "profile_id": profile.id,
            "deployment_id": live.deployment_id if live else None,
            "permitted_observation_points": [pt.model_dump(mode="json") for pt in profile.observation_points],
            "visible_captures": allowed_caps[:limit],
            "excluded_capture_count": excluded_caps,
            "visible_events": allowed_evts[:limit],
            "excluded_event_count": excluded_evts,
        }

    # ------------------------------------------------------------------
    # Safety Validation & Watchdog Status
    # ------------------------------------------------------------------

    def get_watchdog_status(self) -> dict[str, Any]:
        profile = self.sampler.active_profile
        guidance = PROFILE_GUIDANCE[profile]
        snap = self.sampler.snapshot_now()
        return {
            "active_profile": profile.value,
            "limits": {
                "max_connections": guidance.attack_max_connections,
                "max_rate_per_s": guidance.attack_max_rate_per_s,
                "max_duration_s": guidance.attack_max_duration_s,
                "watchdog_cpu_pct": guidance.watchdog_cpu_pct,
                "watchdog_cpu_sustain_s": guidance.watchdog_cpu_sustain_s,
                "watchdog_min_ram_bytes": guidance.watchdog_min_ram_bytes,
            },
            "host_telemetry": {
                "cpu_percent": snap.cpu_percent,
                "ram_available_bytes": snap.ram_available_bytes,
                "ram_available_mib": round(snap.ram_available_bytes / (1024 * 1024), 1),
                "timing_experiment_safe": snap.admission.timing_experiment_safe,
            },
            "active_attack_ids": sorted(self._active.keys()),
        }

    async def validate_safety(
        self,
        *,
        scenario_id: str,
        live: LiveDeploymentState | None,
        target_node_refs: list[str],
        config: dict[str, Any],
        require_namespaced: bool = False,
        require_captures: bool = False,
    ) -> tuple[bool, list[dict[str, Any]], list[str]]:
        """Execute Attack Laboratory §5 pre-attack safety checks."""
        checks: list[dict[str, Any]] = []
        resolved_ids: list[str] = []
        passed_all = True

        # Check 1: Active deployment & target nodes belong to deployment
        if live is None:
            passed_all = False
            checks.append(
                {
                    "check": "target_in_active_deployment",
                    "passed": False,
                    "detail": (
                        "No active laboratory deployment found. "
                        "Deploy a topology before launching attacks."
                    ),
                }
            )
        else:
            missing: list[str] = []
            for ref in target_node_refs:
                nid = _resolve_node_in_deployment(live, ref)
                if nid is None:
                    missing.append(ref)
                else:
                    resolved_ids.append(nid)
            if missing:
                passed_all = False
                checks.append(
                    {
                        "check": "target_in_active_deployment",
                        "passed": False,
                        "detail": (
                            f"Target node(s) {missing} do not belong to active deployment "
                            f"'{live.deployment_id}'. Free-form host/IP targets are strictly prohibited."
                        ),
                    }
                )
            else:
                checks.append(
                    {
                        "check": "target_in_active_deployment",
                        "passed": True,
                        "detail": (
                            f"All {len(resolved_ids)} target node(s) verified inside "
                            f"deployment '{live.deployment_id}'."
                        ),
                    }
                )

        # Check 2: Deployment isolation & backend requirements
        if live is not None:
            if require_namespaced and (live.tor_backend != "namespaced" or live.ns_plan is None):
                passed_all = False
                checks.append(
                    {
                        "check": "deployment_isolation",
                        "passed": False,
                        "detail": (
                            f"Scenario {scenario_id} requires the 'namespaced' Tor backend with "
                            f"onyx-labd (active backend is '{live.tor_backend}')."
                        ),
                    }
                )
            else:
                checks.append(
                    {
                        "check": "deployment_isolation",
                        "passed": True,
                        "detail": (
                            f"Backend '{live.tor_backend}' (isolation={live.isolation_level}) "
                            f"satisfies {scenario_id}."
                        ),
                    }
                )

        # Check 3: Parameters within active profile limits (SECURITY_MODEL.md §7)
        profile = self.sampler.active_profile
        guidance = PROFILE_GUIDANCE[profile]
        limit_errors: list[str] = []
        max_conns = config.get("max_connections")
        if max_conns is not None and int(max_conns) > guidance.attack_max_connections:
            limit_errors.append(
                f"max_connections={max_conns} exceeds {profile.value} ceiling "
                f"({guidance.attack_max_connections})"
            )
        rate_s = config.get("rate_per_s")
        if rate_s is not None and float(rate_s) > guidance.attack_max_rate_per_s:
            limit_errors.append(
                f"rate_per_s={rate_s} exceeds {profile.value} ceiling ({guidance.attack_max_rate_per_s}/s)"
            )
        dur_s = config.get("duration_s")
        if dur_s is not None and float(dur_s) > guidance.attack_max_duration_s:
            limit_errors.append(
                f"duration_s={dur_s} exceeds {profile.value} ceiling ({guidance.attack_max_duration_s}s)"
            )
        if limit_errors:
            passed_all = False
            checks.append(
                {
                    "check": "profile_intensity_limits",
                    "passed": False,
                    "detail": "; ".join(limit_errors),
                }
            )
        else:
            checks.append(
                {
                    "check": "profile_intensity_limits",
                    "passed": True,
                    "detail": (
                        f"Parameters within '{profile.value}' profile limits "
                        f"(max_connections<={guidance.attack_max_connections}, "
                        f"rate<={guidance.attack_max_rate_per_s}/s, "
                        f"duration<={guidance.attack_max_duration_s}s)."
                    ),
                }
            )

        # Check 4: Required capabilities (labd reachable for namespaced/capture ops)
        if require_namespaced or require_captures:
            labd_ok = self.labd.is_socket_present()
            if not labd_ok:
                passed_all = False
                checks.append(
                    {
                        "check": "required_capabilities",
                        "passed": False,
                        "detail": (
                            "onyx-labd socket is unavailable; "
                            "kernel emulation/capture requires onyx-labd."
                        ),
                    }
                )
            else:
                checks.append(
                    {
                        "check": "required_capabilities",
                        "passed": True,
                        "detail": "onyx-labd reachable for namespace kernel/capture operations.",
                    }
                )
        else:
            checks.append(
                {
                    "check": "required_capabilities",
                    "passed": True,
                    "detail": "Required control-plane capabilities satisfied.",
                }
            )

        # Check 5: Cleanup & watchdog readiness
        checks.append(
            {
                "check": "cleanup_and_watchdog_ready",
                "passed": True,
                "detail": (
                    "AttackService active registry, labd journal, "
                    "and POST /system/panic teardown handlers armed."
                ),
            }
        )

        return passed_all, checks, resolved_ids

    async def _refuse_attack(
        self,
        *,
        scenario_id: str,
        checks: list[dict[str, Any]],
        actor: str,
        deployment_id: str | None = None,
    ) -> None:
        failing = [c for c in checks if not c["passed"]]
        summary = "; ".join(c["detail"] for c in failing) or "Safety validation failed."
        async with self.db.write_session() as session:
            await AuditRepository.record(
                session,
                actor=actor,
                action="attack.refused",
                target=scenario_id,
                outcome="refused",
                details={"checks": checks},
            )
            env = await self.bus.stage_in_tx(
                session,
                event_type="experiment.refused",
                payload={
                    "scenario_id": scenario_id,
                    "deployment_id": deployment_id,
                    "failing_checks": failing,
                    "detail": summary,
                },
                source="attacks.safety",
                mode=Mode.REAL,
                severity=EventSeverity.WARNING,
                subject=SubjectRef(deployment_id=deployment_id),
            )
        self.bus.fanout(env)
        raise SafetyValidationError(summary, checks=checks)

    # ------------------------------------------------------------------
    # Attack Execution Orchestrator
    # ------------------------------------------------------------------

    async def start_attack(
        self,
        *,
        scenario_id: str,
        deployment_id: str | None = None,
        adversary_profile_id: str | None = None,
        target_node_ids: list[str] | None = None,
        config: dict[str, Any] | None = None,
        run_id: str | None = None,
        phase: str = "attack",
        actor: str = "operator",
    ) -> dict[str, Any]:
        """Validate safety and execute or launch an Attack Laboratory scenario (S13-S23)."""
        entry = ATTACK_CATALOGUE_BY_ID.get(scenario_id)
        if entry is None:
            raise OnyxError(
                "UNKNOWN_ATTACK_SCENARIO",
                f"Unknown attack scenario '{scenario_id}'. "
                f"Valid scenarios: {sorted(ATTACK_CATALOGUE_BY_ID.keys())}.",
                http_status=422,
            )

        cfg = {**entry.get("default_config", {}), **(config or {})}
        profile_id = adversary_profile_id or entry["default_profile_id"]
        profile = await self.get_profile(profile_id)
        live = self.tor_manager.get_active(deployment_id)

        kind = str(entry["kind"])
        if kind == "relay_compromise":
            return await self._start_relay_compromise(
                entry=entry,
                live=live,
                profile=profile,
                target_refs=target_node_ids or [],
                config=cfg,
                run_id=run_id,
                phase=phase,
                actor=actor,
            )
        if kind == "selective_drop":
            return await self._start_selective_drop(
                entry=entry,
                live=live,
                profile=profile,
                target_refs=target_node_ids or [],
                config=cfg,
                run_id=run_id,
                phase=phase,
                actor=actor,
            )
        if kind == "availability":
            return await self._start_availability(
                entry=entry,
                live=live,
                profile=profile,
                target_refs=target_node_ids or [],
                config=cfg,
                run_id=run_id,
                phase=phase,
                actor=actor,
            )
        if kind == "sybil":
            return await self._start_sybil_deployed(
                entry=entry,
                live=live,
                profile=profile,
                target_refs=target_node_ids or [],
                config=cfg,
                run_id=run_id,
                phase=phase,
                actor=actor,
            )
        if kind == "traffic_collection":
            return await self._start_traffic_collection(
                entry=entry,
                live=live,
                profile=profile,
                target_refs=target_node_ids or [],
                config=cfg,
                run_id=run_id,
                phase=phase,
                actor=actor,
            )
        raise OnyxError("UNSUPPORTED_ATTACK_KIND", f"Unsupported attack kind '{kind}'.", http_status=400)

    def _default_targets_for_scenario(
        self,
        scenario_id: str,
        live: LiveDeploymentState,
        profile: AdversaryProfileModel,
    ) -> list[str]:
        """Pick sensible default target node IDs from the active deployment when caller omits them."""
        if profile.controlled_nodes:
            resolved = [_resolve_node_in_deployment(live, r) for r in profile.controlled_nodes]
            found = [nid for nid in resolved if nid is not None]
            if found:
                return found

        by_kind: dict[NodeKind, list[str]] = {}
        for node in live.topology.nodes:
            by_kind.setdefault(node.kind, []).append(node.id)

        if scenario_id == "S13":
            return by_kind.get(NodeKind.GUARD, [])[:1]
        if scenario_id == "S14":
            return by_kind.get(NodeKind.MIDDLE, [])[:1]
        if scenario_id == "S15":
            return by_kind.get(NodeKind.EXIT, [])[:1]
        if scenario_id in ("S16", "S21"):
            picks = by_kind.get(NodeKind.GUARD, [])[:1] + by_kind.get(NodeKind.EXIT, [])[:1]
            return picks or [n.id for n in live.topology.nodes if _is_relay_kind(n.kind)][:2]
        if scenario_id in ("S22", "S23"):
            return (
                by_kind.get(NodeKind.EXIT, [])[:1]
                or by_kind.get(NodeKind.MIDDLE, [])[:1]
                or by_kind.get(NodeKind.GUARD, [])[:1]
            )
        return by_kind.get(NodeKind.TOR_CLIENT, [])[:1]

    # ------------------------------------------------------------------
    # S13-S16: Relay Compromise Designation
    # ------------------------------------------------------------------

    async def _start_relay_compromise(
        self,
        *,
        entry: dict[str, Any],
        live: LiveDeploymentState | None,
        profile: AdversaryProfileModel,
        target_refs: list[str],
        config: dict[str, Any],
        run_id: str | None,
        phase: str,
        actor: str,
    ) -> dict[str, Any]:
        scenario_id = str(entry["scenario_id"])
        start_captures = bool(config.get("start_captures", False))
        effective_refs = target_refs
        if not effective_refs and live is not None:
            effective_refs = self._default_targets_for_scenario(scenario_id, live, profile)

        ok, checks, resolved_ids = await self.validate_safety(
            scenario_id=scenario_id,
            live=live,
            target_node_refs=effective_refs,
            config=config,
            require_namespaced=start_captures,
            require_captures=start_captures,
        )
        if not ok or live is None or not resolved_ids:
            if ok and not resolved_ids:
                checks.append(
                    {
                        "check": "target_selection",
                        "passed": False,
                        "detail": "At least one target relay node must be specified.",
                    }
                )
            await self._refuse_attack(
                scenario_id=scenario_id,
                checks=checks,
                actor=actor,
                deployment_id=live.deployment_id if live else None,
            )
        assert live is not None

        attack_id = generate_prefixed_id("atk")
        now = datetime.now(UTC)
        relay_count = sum(1 for n in live.topology.nodes if _is_relay_kind(n.kind))
        node_by_id = {n.id: n for n in live.topology.nodes}

        # Optionally trigger fresh client circuits if requested
        build_circuits = int(config.get("build_circuits", 0))
        if build_circuits > 0:
            client_nodes = [n for n in live.topology.nodes if n.kind == NodeKind.TOR_CLIENT]
            for cnode in client_nodes[:2]:
                ctrl = live.controllers.get(cnode.id)
                if ctrl is not None:
                    for _ in range(min(build_circuits, 12)):
                        with contextlib.suppress(Exception):
                            await ctrl.extend_circuit("0", [])
                        await asyncio.sleep(0.15)
            await asyncio.sleep(0.5)

        # Optionally start captures at target nodes (within profile vantages)
        capture_ids: list[str] = []
        if start_captures and live.tor_backend == "namespaced":
            vantage = "exit_egress" if scenario_id == "S15" else "relay_interfaces"
            for nid in resolved_ids:
                with contextlib.suppress(Exception):
                    cap = await self.capture.start_capture(
                        deployment_id=live.deployment_id,
                        node_id=nid,
                        vantage=vantage,
                        run_id=run_id,
                        phase=phase,
                        actor=actor,
                    )
                    capture_ids.append(str(cap["id"]))

        # Mark simulated_compromise=True in DB & emit attack.node_compromise_simulated
        envelopes = []
        async with self.db.write_session() as session:
            for nid in resolved_ids:
                node = node_by_id[nid]
                await DeploymentRepository.upsert_node_runtime(
                    session,
                    deployment_id=live.deployment_id,
                    node_id=nid,
                    node_name=node.name,
                    kind=node.kind.value,
                    execution=node.execution.value,
                    status=live.node_status.get(nid, "running"),
                    pid=live.node_pids.get(nid),
                    simulated_compromise=True,
                )
                obs_pts = [
                    f"{node.name}:{pt.vantage}"
                    for pt in profile.observation_points
                    if pt.node in (nid, node.name)
                ] or [f"{node.name}:relay_interfaces"]
                ev = await self.bus.stage_in_tx(
                    session,
                    event_type="attack.node_compromise_simulated",
                    payload={
                        "attack_id": attack_id,
                        "deployment_id": live.deployment_id,
                        "node_id": nid,
                        "node_name": node.name,
                        "profile": profile.id,
                        "compromised": True,
                        "observation_points": obs_pts,
                    },
                    source="attacks.compromise",
                    mode=Mode.SIMULATED,
                    severity=EventSeverity.WARNING,
                    subject=SubjectRef(node_id=nid, deployment_id=live.deployment_id),
                    run_id=run_id,
                    phase=phase,
                )
                envelopes.append(ev)

            impact = await compute_compromise_impact(
                session,
                live=live,
                compromised_node_ids=set(resolved_ids),
            )

            # Persist real measured compromise fractions into measurements table
            for metric_name, val in (
                ("compromised_guard_circuit_fraction", impact["fraction_via_compromised_guard"]),
                ("compromised_any_circuit_fraction", impact["fraction_via_compromised_any"]),
                ("compromised_e2e_circuit_fraction", impact["fraction_end_to_end_compromised"]),
            ):
                await MeasurementRepository.record(
                    session,
                    writer=REAL_INFRA_WRITER,
                    metric=metric_name,
                    value=float(val),
                    unit="ratio",
                    mode=Mode.REAL,
                    source="tor.control:CIRC",
                    method=f"attack:{scenario_id}",
                    conditions_emulated=self.emulation.has_active_conditions(live.deployment_id),
                    deployment_id=live.deployment_id,
                    run_id=run_id,
                    phase=phase,
                    subject={"deployment_id": live.deployment_id, "attack_id": attack_id},
                    ts=now,
                    mono_ns=time.monotonic_ns(),
                )

            limitations = assemble_limitations(
                scenario_id=scenario_id,
                profile=profile,
                tor_backend=live.tor_backend,
                relay_count=relay_count,
                path_selection=str(config.get("path_selection", "natural")),
            )

            start_ev = await self.bus.stage_in_tx(
                session,
                event_type="attack.started",
                payload={
                    "attack_id": attack_id,
                    "scenario_id": scenario_id,
                    "kind": "relay_compromise",
                    "deployment_id": live.deployment_id,
                    "profile_id": profile.id,
                    "target_node_ids": resolved_ids,
                },
                source="attacks.service",
                mode=Mode.SIMULATED,
                severity=EventSeverity.WARNING,
                subject=SubjectRef(deployment_id=live.deployment_id, node_id=resolved_ids[0]),
                run_id=run_id,
                phase=phase,
            )
            envelopes.append(start_ev)

            observations = {
                "designated_nodes": impact["compromised_nodes"],
                "capture_ids": capture_ids,
                "observed_neighbour_relays": impact["observed_neighbour_relays"],
                "exit_streams": impact["exit_streams"],
                "profile_capabilities": profile.capabilities,
                "profile_metadata_available": profile.metadata_available,
            }
            measurements = {
                "total_client_circuits": impact["total_client_circuits"],
                "circuits_via_compromised_any": impact["circuits_via_compromised_any"],
                "fraction_via_compromised_any": impact["fraction_via_compromised_any"],
                "circuits_via_compromised_guard": impact["circuits_via_compromised_guard"],
                "fraction_via_compromised_guard": impact["fraction_via_compromised_guard"],
                "circuits_via_compromised_middle": impact["circuits_via_compromised_middle"],
                "fraction_via_compromised_middle": impact["fraction_via_compromised_middle"],
                "circuits_via_compromised_exit": impact["circuits_via_compromised_exit"],
                "fraction_via_compromised_exit": impact["fraction_via_compromised_exit"],
                "circuits_end_to_end_compromised": impact["circuits_end_to_end_compromised"],
                "fraction_end_to_end_compromised": impact["fraction_end_to_end_compromised"],
                "time_to_first_compromise_s": impact["time_to_first_compromise_s"],
                "time_to_first_e2e_compromise_s": impact["time_to_first_e2e_compromise_s"],
            }
            results = {
                "impact_mode": "real",
                "designation_mode": "simulated",
                "circ_event_crosscheck": impact["circ_event_crosscheck"],
                "exit_streams": impact["exit_streams"],
            }

            rec = await AttackRepository.create(
                session,
                attack_id=attack_id,
                deployment_id=live.deployment_id,
                run_id=run_id,
                phase=phase,
                scenario_id=scenario_id,
                kind="relay_compromise",
                name=str(entry["name"]),
                objective=str(entry["objective"]),
                adversary_profile_id=profile.id,
                config={**config, "target_node_ids": resolved_ids},
                safety_validation={"passed": True, "checks": checks},
                status="running",
                mode=Mode.REAL.value,
                observations=observations,
                measurements=measurements,
                results=results,
                limitations=limitations,
                started_at=now,
            )
            await AuditRepository.record(
                session,
                actor=actor,
                action="attack.start",
                target=attack_id,
                outcome="ok",
                details={"scenario_id": scenario_id, "targets": resolved_ids},
            )
            payload_out = self._serialize_attack(rec)

        for ev in envelopes:
            self.bus.fanout(ev)

        self._active[attack_id] = ActiveAttackHandle(
            attack_id=attack_id,
            deployment_id=live.deployment_id,
            scenario_id=scenario_id,
            kind="relay_compromise",
            compromised_node_ids=list(resolved_ids),
            capture_ids=capture_ids,
        )
        return payload_out

    # ------------------------------------------------------------------
    # S22: Selective Packet Dropping + Statistical Significance Test
    # ------------------------------------------------------------------

    async def _run_probe_trials(
        self,
        live: LiveDeploymentState,
        *,
        target_node_id: str,
        trials: int,
        timeout_s: float,
    ) -> dict[str, Any]:
        """Run real lab trials traversing `target_node_id` to measure circuit/stream failures."""
        assert live.ns_plan is not None
        node_by_id = {n.id: n for n in live.topology.nodes}
        target_node = node_by_id[target_node_id]
        target_plan = live.plans.get(target_node_id)

        client_nodes = [n for n in live.topology.nodes if n.kind == NodeKind.TOR_CLIENT]
        server_id = next(iter(live.server_ports.keys()), None)

        failures = 0
        successes = 0
        latencies_ms: list[float] = []
        trial_method = "tor_directed_circuit_and_stream"

        # Prefer Tor circuit + stream trials explicitly routing through target_node when it is a relay
        if client_nodes and target_plan and target_plan.fingerprint and server_id:
            client = client_nodes[0]
            client_ns = live.ns_plan.nodes[client.id].ns_name
            client_plan = live.plans.get(client.id)
            ctrl = live.controllers.get(client.id)
            server_host = live.server_hosts[server_id]
            server_port = live.server_ports[server_id]

            # Build hop sequence through target_node
            guards = [n.id for n in live.topology.nodes if n.kind == NodeKind.GUARD]
            middles = [n.id for n in live.topology.nodes if n.kind == NodeKind.MIDDLE]
            exits = [n.id for n in live.topology.nodes if n.kind == NodeKind.EXIT]

            def _pick_hops() -> list[str]:
                g = (
                    target_node_id
                    if target_node.kind == NodeKind.GUARD
                    else (guards[0] if guards else target_node_id)
                )
                m = (
                    target_node_id
                    if target_node.kind == NodeKind.MIDDLE
                    else (middles[0] if middles else target_node_id)
                )
                e = (
                    target_node_id
                    if target_node.kind == NodeKind.EXIT
                    else (exits[0] if exits else target_node_id)
                )
                path = [g, m, e]
                # Deduplicate while keeping target_node_id present
                dedup: list[str] = []
                for nid in path:
                    if nid not in dedup:
                        dedup.append(nid)
                fps: list[str] = []
                for nid in dedup:
                    plan = live.plans.get(nid)
                    if plan is not None and plan.fingerprint:
                        fps.append(plan.fingerprint)
                return fps

            hop_fps = _pick_hops()
            if ctrl is not None and client_plan and client_plan.socks_port and len(hop_fps) >= 2:
                for _ in range(trials):
                    t0 = time.monotonic()
                    try:
                        # Force a fresh circuit through target relay AND fetch a payload via Tor SOCKS
                        await asyncio.wait_for(ctrl.extend_circuit("0", hop_fps), timeout=timeout_s)
                        probe = await self.labd.proc_run_probe(
                            {
                                "ns": client_ns,
                                "probe_kind": "tor_ttfb",
                                "socks_host": client_plan.address,
                                "socks_port": client_plan.socks_port,
                                "target_host": server_host,
                                "target_port": server_port,
                                "http_path": "/payload?bytes=16384",
                                "timeout_s": timeout_s,
                            },
                            timeout_s=timeout_s + 5.0,
                        )
                        if probe.get("ok"):
                            successes += 1
                            if probe.get("ttfb_ms") is not None:
                                latencies_ms.append(float(probe["ttfb_ms"]))
                        else:
                            failures += 1
                    except Exception:
                        failures += 1
                    else:
                        if not latencies_ms:
                            latencies_ms.append(round((time.monotonic() - t0) * 1000.0, 2))
                return {
                    "method": trial_method,
                    "trials": trials,
                    "successes": successes,
                    "failures": failures,
                    "failure_rate": round(failures / trials, 6) if trials > 0 else 0.0,
                    "mean_latency_ms": round(sum(latencies_ms) / len(latencies_ms), 3)
                    if latencies_ms
                    else None,
                }

        # Fallback: direct TCP connect/echo probe to target node's IP:port from a peer namespace
        trial_method = "direct_tcp_probe"
        target_ip = live.ns_plan.nodes[target_node_id].ipv4_address
        target_port = (
            (target_plan.or_port if target_plan else None) or live.server_ports.get(target_node_id) or 9001
        )
        source_id = next((nid for nid in live.ns_plan.nodes if nid != target_node_id), target_node_id)
        source_ns = live.ns_plan.nodes[source_id].ns_name
        for _ in range(trials):
            try:
                probe = await self.labd.proc_run_probe(
                    {
                        "ns": source_ns,
                        "probe_kind": "tcp_rtt",
                        "target_host": target_ip,
                        "target_port": target_port,
                        "count": 1,
                        "timeout_s": min(timeout_s, 2.0),
                    },
                    timeout_s=timeout_s + 3.0,
                )
                if probe.get("succeeded", 0) >= 1:
                    successes += 1
                    if probe.get("rtt_mean_ms") is not None:
                        latencies_ms.append(float(probe["rtt_mean_ms"]))
                else:
                    failures += 1
            except Exception:
                failures += 1
        return {
            "method": trial_method,
            "trials": trials,
            "successes": successes,
            "failures": failures,
            "failure_rate": round(failures / trials, 6) if trials > 0 else 0.0,
            "mean_latency_ms": round(sum(latencies_ms) / len(latencies_ms), 3) if latencies_ms else None,
        }

    async def _start_selective_drop(
        self,
        *,
        entry: dict[str, Any],
        live: LiveDeploymentState | None,
        profile: AdversaryProfileModel,
        target_refs: list[str],
        config: dict[str, Any],
        run_id: str | None,
        phase: str,
        actor: str,
    ) -> dict[str, Any]:
        scenario_id = str(entry["scenario_id"])
        effective_refs = target_refs
        if not effective_refs and live is not None:
            effective_refs = self._default_targets_for_scenario(scenario_id, live, profile)

        peer_ref = config.get("peer_node_id")
        all_refs = list(effective_refs)
        if isinstance(peer_ref, str) and peer_ref:
            all_refs.append(peer_ref)

        ok, checks, resolved_ids = await self.validate_safety(
            scenario_id=scenario_id,
            live=live,
            target_node_refs=all_refs,
            config=config,
            require_namespaced=True,
        )
        if not ok or live is None or not resolved_ids:
            await self._refuse_attack(
                scenario_id=scenario_id,
                checks=checks,
                actor=actor,
                deployment_id=live.deployment_id if live else None,
            )
        assert live is not None and live.ns_plan is not None

        target_node_id = resolved_ids[0]
        target_ns = live.ns_plan.nodes[target_node_id].ns_name
        peer_ip: str | None = None
        if isinstance(peer_ref, str) and peer_ref:
            peer_nid = _resolve_node_in_deployment(live, peer_ref)
            if peer_nid and peer_nid in live.ns_plan.nodes:
                peer_ip = live.ns_plan.nodes[peer_nid].ipv4_address

        drop_prob = float(config.get("drop_probability", 0.35))
        if drop_prob < 0.01 or drop_prob > 1.0:
            raise OnyxError(
                "INVALID_DROP_PROBABILITY",
                "drop_probability must be in [0.01, 1.0].",
                http_status=422,
            )
        direction = str(config.get("direction", "both"))
        min_bytes = int(config["min_bytes"]) if config.get("min_bytes") is not None else None
        max_bytes = int(config["max_bytes"]) if config.get("max_bytes") is not None else None
        run_eval = bool(config.get("run_evaluation", True))
        eval_trials = max(4, min(int(config.get("evaluation_trials", 12)), 40))
        probe_timeout_s = max(1.0, min(float(config.get("probe_timeout_s", 3.0)), 15.0))
        keep_active = bool(config.get("keep_active", False))

        attack_id = generate_prefixed_id("atk")
        drop_id = f"sd_{attack_id[-10:]}"
        now = datetime.now(UTC)
        relay_count = sum(1 for n in live.topology.nodes if _is_relay_kind(n.kind))

        # Step 1: Baseline trials BEFORE selective drop is applied
        baseline_eval: dict[str, Any] | None = None
        if run_eval:
            baseline_eval = await self._run_probe_trials(
                live,
                target_node_id=target_node_id,
                trials=eval_trials,
                timeout_s=probe_timeout_s,
            )

        # Step 2: Apply kernel selective drop inside target adversary relay namespace
        drop_res = await self.labd.fw_selective_drop(
            deployment_id=live.deployment_id,
            ns=target_ns,
            drop_id=drop_id,
            drop_probability=drop_prob,
            direction=direction,
            peer_ip=peer_ip,
            min_bytes=min_bytes,
            max_bytes=max_bytes,
        )

        async with self.db.write_session() as session:
            ev_applied = await self.bus.stage_in_tx(
                session,
                event_type="attack.selective_drop_applied",
                payload={
                    "attack_id": attack_id,
                    "deployment_id": live.deployment_id,
                    "node_id": target_node_id,
                    "ns": target_ns,
                    "drop_id": drop_id,
                    "drop_probability": drop_prob,
                    "direction": direction,
                    "peer_ip": peer_ip,
                    "min_bytes": min_bytes,
                    "max_bytes": max_bytes,
                    "backend": drop_res.get("backend"),
                },
                source="attacks.selective_drop",
                mode=Mode.REAL,
                severity=EventSeverity.WARNING,
                subject=SubjectRef(node_id=target_node_id, deployment_id=live.deployment_id),
                run_id=run_id,
                phase=phase,
            )
            ev_started = await self.bus.stage_in_tx(
                session,
                event_type="attack.started",
                payload={
                    "attack_id": attack_id,
                    "scenario_id": scenario_id,
                    "kind": "selective_drop",
                    "deployment_id": live.deployment_id,
                    "target_node_id": target_node_id,
                    "drop_probability": drop_prob,
                },
                source="attacks.service",
                mode=Mode.REAL,
                severity=EventSeverity.WARNING,
                subject=SubjectRef(node_id=target_node_id, deployment_id=live.deployment_id),
                run_id=run_id,
                phase=phase,
            )
        self.bus.fanout(ev_applied)
        self.bus.fanout(ev_started)

        # Step 3: Attack-phase trials & kernel counter read-back
        attack_eval: dict[str, Any] | None = None
        stat_test: dict[str, Any] | None = None
        if run_eval and baseline_eval is not None:
            attack_eval = await self._run_probe_trials(
                live,
                target_node_id=target_node_id,
                trials=eval_trials,
                timeout_s=probe_timeout_s,
            )
            stat_test = compare_failure_rates(
                baseline_failures=int(baseline_eval["failures"]),
                baseline_total=int(baseline_eval["trials"]),
                attack_failures=int(attack_eval["failures"]),
                attack_total=int(attack_eval["trials"]),
            )

        kernel_stats = await self.labd.fw_selective_drop_stats(target_ns, drop_id)

        final_status = "running" if keep_active else "completed"
        ended_at: datetime | None = None
        if not keep_active:
            await self.labd.fw_clear_selective_drop(target_ns, drop_id)
            ended_at = datetime.now(UTC)

        limitations = assemble_limitations(
            scenario_id=scenario_id,
            profile=profile,
            tor_backend=live.tor_backend,
            relay_count=relay_count,
        )

        observations = {
            "target_node_id": target_node_id,
            "target_ns": target_ns,
            "drop_id": drop_id,
            "kernel_rule": drop_res,
            "kernel_drop_counters": kernel_stats,
        }
        measurements = {
            "drop_probability": drop_prob,
            "baseline": baseline_eval,
            "attack": attack_eval,
            "dropped_packets": kernel_stats.get("dropped_packets", 0),
            "dropped_bytes": kernel_stats.get("dropped_bytes", 0),
        }
        results = {
            "statistical_test": stat_test,
            "keep_active": keep_active,
        }

        async with self.db.write_session() as session:
            if stat_test is not None:
                for m_name, m_val in (
                    ("s22_baseline_failure_rate", stat_test["baseline_failure_rate"]),
                    ("s22_attack_failure_rate", stat_test["attack_failure_rate"]),
                    ("s22_fisher_p_value", stat_test["p_value_one_sided_increase"]),
                ):
                    await MeasurementRepository.record(
                        session,
                        writer=REAL_INFRA_WRITER,
                        metric=m_name,
                        value=float(m_val),
                        unit="ratio" if "rate" in m_name else "p_value",
                        mode=Mode.REAL,
                        source="attacks.selective_drop",
                        method="s22_baseline_vs_drop",
                        conditions_emulated=True,
                        deployment_id=live.deployment_id,
                        run_id=run_id,
                        phase=phase,
                        subject={"deployment_id": live.deployment_id, "node_id": target_node_id},
                        ts=now,
                        mono_ns=time.monotonic_ns(),
                    )
            rec = await AttackRepository.create(
                session,
                attack_id=attack_id,
                deployment_id=live.deployment_id,
                run_id=run_id,
                phase=phase,
                scenario_id=scenario_id,
                kind="selective_drop",
                name=str(entry["name"]),
                objective=str(entry["objective"]),
                adversary_profile_id=profile.id,
                config={**config, "target_node_ids": [target_node_id]},
                safety_validation={"passed": True, "checks": checks},
                status=final_status,
                mode=Mode.REAL.value,
                observations=observations,
                measurements=measurements,
                results=results,
                limitations=limitations,
                started_at=now,
                ended_at=ended_at,
            )
            await AuditRepository.record(
                session,
                actor=actor,
                action="attack.selective_drop",
                target=attack_id,
                outcome="ok",
                details={"target_node_id": target_node_id, "drop_probability": drop_prob},
            )
            stop_ev = None
            if not keep_active:
                stop_ev = await self.bus.stage_in_tx(
                    session,
                    event_type="attack.stopped",
                    payload={
                        "attack_id": attack_id,
                        "scenario_id": scenario_id,
                        "reason": "evaluation_completed",
                    },
                    source="attacks.service",
                    mode=Mode.REAL,
                    severity=EventSeverity.INFO,
                    subject=SubjectRef(node_id=target_node_id, deployment_id=live.deployment_id),
                    run_id=run_id,
                    phase=phase,
                )
            out = self._serialize_attack(rec)
        if stop_ev is not None:
            self.bus.fanout(stop_ev)

        if keep_active:
            self._active[attack_id] = ActiveAttackHandle(
                attack_id=attack_id,
                deployment_id=live.deployment_id,
                scenario_id=scenario_id,
                kind="selective_drop",
                drop_rules=[(target_ns, drop_id)],
                target_node_id=target_node_id,
            )
        return out

    # ------------------------------------------------------------------
    # S23: Controlled Availability Degradation + Resource Watchdog
    # ------------------------------------------------------------------

    async def _sample_target_telemetry(
        self,
        live: LiveDeploymentState,
        target_node_id: str,
    ) -> dict[str, Any]:
        if live.tor_backend == "namespaced":
            proc_id = live.node_proc_ids.get(target_node_id)
            if proc_id:
                with contextlib.suppress(Exception):
                    st = await self.labd.proc_status(proc_id)
                    return {
                        "pid": st.get("pid"),
                        "running": st.get("running"),
                        "rss_bytes": st.get("rss_bytes"),
                        "open_fds": st.get("open_fds"),
                    }
        pid = live.node_pids.get(target_node_id)
        if pid is not None:
            try:
                proc = psutil.Process(pid)
                return {
                    "pid": pid,
                    "running": proc.is_running(),
                    "rss_bytes": int(proc.memory_info().rss),
                    "open_fds": proc.num_fds() if hasattr(proc, "num_fds") else None,
                }
            except psutil.Error:
                pass
        return {"pid": pid, "running": None, "rss_bytes": None, "open_fds": None}

    async def _watchdog_loop(self, handle: ActiveAttackHandle) -> None:
        """Continuously monitor host CPU/RAM and automatically stop the attack if breached."""
        breach_started_mono: float | None = None
        while not handle.stop_event.is_set():
            snap = self.sampler.snapshot_now()
            now_mono = time.monotonic()

            ram_breached = snap.ram_available_bytes < handle.watchdog_min_ram_bytes
            cpu_breached = snap.cpu_percent >= handle.watchdog_cpu_pct

            reason: str | None = None
            metric_name = "host_cpu_percent"
            metric_val = snap.cpu_percent
            metric_thresh = handle.watchdog_cpu_pct

            if ram_breached:
                reason = (
                    f"Watchdog tripped: available RAM "
                    f"({snap.ram_available_bytes / (1024**2):.1f} MiB) fell below threshold "
                    f"({handle.watchdog_min_ram_bytes / (1024**2):.1f} MiB)."
                )
                metric_name = "host_ram_available_mib"
                metric_val = round(snap.ram_available_bytes / (1024**2), 2)
                metric_thresh = round(handle.watchdog_min_ram_bytes / (1024**2), 2)
            elif cpu_breached:
                if breach_started_mono is None:
                    breach_started_mono = now_mono
                sustained = now_mono - breach_started_mono
                if sustained >= handle.watchdog_cpu_sustain_s:
                    reason = (
                        f"Watchdog tripped: host CPU ({snap.cpu_percent:.1f}%) >= "
                        f"{handle.watchdog_cpu_pct:.1f}% for {sustained:.2f}s "
                        f"(limit {handle.watchdog_cpu_sustain_s:.2f}s)."
                    )
            else:
                breach_started_mono = None

            if reason is not None:
                logger.warning("attack_watchdog_tripped", attack_id=handle.attack_id, reason=reason)
                async with self.db.write_session() as session:
                    ev = await self.bus.stage_in_tx(
                        session,
                        event_type="system.resource_limit_breached",
                        payload={
                            "metric": metric_name,
                            "value": metric_val,
                            "threshold": metric_thresh,
                            "message": reason,
                            "attack_id": handle.attack_id,
                        },
                        source="attacks.watchdog",
                        mode=Mode.REAL,
                        severity=EventSeverity.CRITICAL,
                        subject=SubjectRef(deployment_id=handle.deployment_id),
                    )
                self.bus.fanout(ev)
                await self.stop_attack(
                    handle.attack_id,
                    actor="watchdog",
                    reason=reason,
                    watchdog_tripped=True,
                )
                return

            # Also check if managed loadgen finished naturally
            if handle.loadgen_proc_ids:
                all_done = True
                for pid_id in handle.loadgen_proc_ids:
                    with contextlib.suppress(Exception):
                        st = await self.labd.proc_status(pid_id)
                        if st.get("running"):
                            all_done = False
                if all_done:
                    await self.stop_attack(
                        handle.attack_id,
                        actor="scheduler",
                        reason="duration_completed",
                        watchdog_tripped=False,
                    )
                    return

            try:
                await asyncio.wait_for(handle.stop_event.wait(), timeout=0.4)
            except TimeoutError:
                pass

    async def _start_availability(
        self,
        *,
        entry: dict[str, Any],
        live: LiveDeploymentState | None,
        profile: AdversaryProfileModel,
        target_refs: list[str],
        config: dict[str, Any],
        run_id: str | None,
        phase: str,
        actor: str,
    ) -> dict[str, Any]:
        scenario_id = str(entry["scenario_id"])
        sub_kind = str(config.get("sub_kind", "connection_exhaustion"))
        if sub_kind not in (
            "connection_exhaustion",
            "circuit_flood",
            "bandwidth_exhaustion",
            "onion_degradation",
            "bridge_availability",
        ):
            raise OnyxError(
                "INVALID_AVAILABILITY_SUBKIND", f"Unsupported sub_kind '{sub_kind}'.", http_status=422
            )

        effective_refs = target_refs
        if not effective_refs and live is not None:
            effective_refs = self._default_targets_for_scenario(scenario_id, live, profile)

        require_ns = sub_kind in ("bridge_availability",)
        ok, checks, resolved_ids = await self.validate_safety(
            scenario_id=scenario_id,
            live=live,
            target_node_refs=effective_refs,
            config=config,
            require_namespaced=require_ns,
        )
        if not ok or live is None or not resolved_ids:
            await self._refuse_attack(
                scenario_id=scenario_id,
                checks=checks,
                actor=actor,
                deployment_id=live.deployment_id if live else None,
            )
        assert live is not None

        target_node_id = resolved_ids[0]
        guidance = PROFILE_GUIDANCE[self.sampler.active_profile]

        # Watchdog thresholds may only be STRICTER than global profile ceilings (never weakened!)
        wd_cpu_pct = min(
            guidance.watchdog_cpu_pct,
            max(0.0, float(config.get("watchdog_cpu_pct", guidance.watchdog_cpu_pct))),
        )
        wd_cpu_sustain_s = min(
            guidance.watchdog_cpu_sustain_s,
            max(0.0, float(config.get("watchdog_cpu_sustain_s", guidance.watchdog_cpu_sustain_s))),
        )
        wd_min_ram = max(
            guidance.watchdog_min_ram_bytes,
            int(config.get("watchdog_min_ram_bytes", guidance.watchdog_min_ram_bytes)),
        )

        max_connections = int(config.get("max_connections", min(100, guidance.attack_max_connections)))
        rate_per_s = float(config.get("rate_per_s", min(20.0, guidance.attack_max_rate_per_s)))
        duration_s = int(config.get("duration_s", min(15, guidance.attack_max_duration_s)))
        hold_s = float(config.get("hold_s", 1.5))

        attack_id = generate_prefixed_id("atk")
        now = datetime.now(UTC)
        relay_count = sum(1 for n in live.topology.nodes if _is_relay_kind(n.kind))
        before_telemetry = await self._sample_target_telemetry(live, target_node_id)

        handle = ActiveAttackHandle(
            attack_id=attack_id,
            deployment_id=live.deployment_id,
            scenario_id=scenario_id,
            kind="availability",
            target_node_id=target_node_id,
            watchdog_cpu_pct=wd_cpu_pct,
            watchdog_cpu_sustain_s=wd_cpu_sustain_s,
            watchdog_min_ram_bytes=wd_min_ram,
        )

        launch_details: dict[str, Any] = {"sub_kind": sub_kind, "target_node_id": target_node_id}

        if sub_kind in ("connection_exhaustion", "bandwidth_exhaustion"):
            tplan = live.plans.get(target_node_id)
            if live.tor_backend == "namespaced" and live.ns_plan is not None:
                target_ip = live.ns_plan.nodes[target_node_id].ipv4_address
                target_port = (
                    (live.server_ports.get(target_node_id) if sub_kind == "bandwidth_exhaustion" else None)
                    or (tplan.or_port if tplan else None)
                    or live.server_ports.get(target_node_id)
                    or 9001
                )
                client_nodes = [n for n in live.topology.nodes if n.kind == NodeKind.TOR_CLIENT]
                src_node_id = (
                    client_nodes[0].id
                    if client_nodes
                    else next(
                        (nid for nid in live.ns_plan.nodes if nid != target_node_id),
                        target_node_id,
                    )
                )
                src_ns = live.ns_plan.nodes[src_node_id].ns_name
                proc_id = f"load_{attack_id[-10:]}"
                lcfg: dict[str, Any] = {
                    "mode": "bandwidth_flood"
                    if sub_kind == "bandwidth_exhaustion"
                    else "connection_exhaustion",
                    "target_host": target_ip,
                    "target_port": target_port,
                    "max_connections": max_connections,
                    "rate_per_s": rate_per_s,
                    "duration_s": duration_s,
                    "hold_s": hold_s,
                    "payload_bytes": int(config.get("payload_bytes", 131_072)),
                }
                spawn_res = await self.labd.proc_spawn(
                    {
                        "deployment_id": live.deployment_id,
                        "proc_id": proc_id,
                        "kind": "onyx-loadgen",
                        "ns": src_ns,
                        "loadgen_config": lcfg,
                    }
                )
                handle.loadgen_proc_ids.append(proc_id)
                if spawn_res.get("stats_file"):
                    handle.stats_file = Path(str(spawn_res["stats_file"]))
                launch_details["proc_id"] = proc_id
                launch_details["source_ns"] = src_ns
                launch_details["target_endpoint"] = f"{target_ip}:{target_port}"
            else:
                # Loopback bounded connection/load task inside backend
                target_port = (
                    (tplan.or_port if tplan else None) or live.server_ports.get(target_node_id) or 9001
                )
                launch_details["target_endpoint"] = f"127.0.0.1:{target_port}"

                async def _loopback_load() -> None:
                    deadline = time.monotonic() + duration_s
                    attempted = 0
                    established = 0
                    failed = 0
                    interval = 1.0 / max(1.0, rate_per_s)
                    while (
                        not handle.stop_event.is_set()
                        and time.monotonic() < deadline
                        and attempted < max_connections
                    ):
                        attempted += 1
                        try:
                            _r, w = await asyncio.wait_for(
                                asyncio.open_connection("127.0.0.1", target_port),
                                timeout=2.0,
                            )
                            established += 1
                            w.close()
                            with contextlib.suppress(Exception):
                                await w.wait_closed()
                        except Exception:
                            failed += 1
                        with contextlib.suppress(TimeoutError):
                            await asyncio.wait_for(handle.stop_event.wait(), timeout=interval)
                    if not handle.stop_event.is_set():
                        await self.stop_attack(
                            attack_id,
                            actor="scheduler",
                            reason="duration_completed",
                            watchdog_tripped=False,
                            extra_results={
                                "connections_attempted": attempted,
                                "connections_established": established,
                                "connections_failed": failed,
                            },
                        )

                handle.local_load_task = asyncio.create_task(_loopback_load())

        elif sub_kind == "circuit_flood":
            client_nodes = [n for n in live.topology.nodes if n.kind == NodeKind.TOR_CLIENT]
            tplan = live.plans.get(target_node_id)
            target_fp = tplan.fingerprint if tplan else None
            launch_details["target_fingerprint"] = target_fp

            async def _circuit_flood_task() -> None:
                deadline = time.monotonic() + duration_s
                launched = 0
                failed = 0
                interval = 1.0 / max(0.5, min(rate_per_s, 20.0))
                while (
                    not handle.stop_event.is_set()
                    and time.monotonic() < deadline
                    and launched < max_connections
                ):
                    for cn in client_nodes:
                        if handle.stop_event.is_set() or launched >= max_connections:
                            break
                        ctrl = live.controllers.get(cn.id)
                        if ctrl is None:
                            continue
                        launched += 1
                        try:
                            path = [target_fp] if target_fp else []
                            await asyncio.wait_for(ctrl.extend_circuit("0", path), timeout=5.0)
                        except Exception:
                            failed += 1
                        with contextlib.suppress(TimeoutError):
                            await asyncio.wait_for(handle.stop_event.wait(), timeout=interval)
                if not handle.stop_event.is_set():
                    await self.stop_attack(
                        attack_id,
                        actor="scheduler",
                        reason="duration_completed",
                        watchdog_tripped=False,
                        extra_results={"circuits_launched": launched, "circuits_failed": failed},
                    )

            handle.local_load_task = asyncio.create_task(_circuit_flood_task())

        elif sub_kind == "onion_degradation":
            onion_nodes = [n.id for n in live.topology.nodes if n.id in live.node_onion_address]
            onion_id = (
                target_node_id
                if target_node_id in live.node_onion_address
                else (onion_nodes[0] if onion_nodes else None)
            )
            client_nodes = [n for n in live.topology.nodes if n.kind == NodeKind.TOR_CLIENT]
            launch_details["onion_address"] = live.node_onion_address.get(onion_id or "")

            async def _onion_load_task() -> None:
                deadline = time.monotonic() + duration_s
                attempts = 0
                ok_count = 0
                fail_count = 0
                if onion_id and client_nodes:
                    cplan = live.plans.get(client_nodes[0].id)
                    oplan = live.plans.get(onion_id)
                    vport = int(oplan.node.config.get("virtual_port", 80)) if oplan else 80
                    onion_addr = live.node_onion_address[onion_id]
                    while (
                        not handle.stop_event.is_set()
                        and time.monotonic() < deadline
                        and attempts < max_connections
                    ):
                        attempts += 1
                        if cplan and cplan.socks_port:
                            if live.tor_backend == "namespaced" and live.ns_plan is not None:
                                res = await self.labd.proc_run_probe(
                                    {
                                        "ns": live.ns_plan.nodes[client_nodes[0].id].ns_name,
                                        "probe_kind": "tor_ttfb",
                                        "socks_host": cplan.address,
                                        "socks_port": cplan.socks_port,
                                        "target_host": onion_addr,
                                        "target_port": vport,
                                        "http_path": "/",
                                        "timeout_s": 8.0,
                                    },
                                    timeout_s=12.0,
                                )
                                if res.get("ok"):
                                    ok_count += 1
                                else:
                                    fail_count += 1
                            else:
                                probe_r = await probe_http_via_socks5h(
                                    socks_host="127.0.0.1",
                                    socks_port=cplan.socks_port,
                                    target_host=onion_addr,
                                    target_port=vport,
                                    path="/",
                                    timeout_s=8.0,
                                )
                                if probe_r.ok:
                                    ok_count += 1
                                else:
                                    fail_count += 1
                        with contextlib.suppress(TimeoutError):
                            await asyncio.wait_for(
                                handle.stop_event.wait(), timeout=max(0.2, 1.0 / max(1.0, rate_per_s))
                            )
                if not handle.stop_event.is_set():
                    await self.stop_attack(
                        attack_id,
                        actor="scheduler",
                        reason="duration_completed",
                        watchdog_tripped=False,
                        extra_results={"attempts": attempts, "succeeded": ok_count, "failed": fail_count},
                    )

            handle.local_load_task = asyncio.create_task(_onion_load_task())

        elif sub_kind == "bridge_availability":
            other_ids = [n.id for n in live.topology.nodes if n.id != target_node_id]
            part = await self.emulation.create_partition(
                set_a=[target_node_id],
                set_b=other_ids,
                deployment_id=live.deployment_id,
                actor=actor,
            )
            handle.partition_ids.append(str(part["partition_id"]))
            launch_details["partition_id"] = part["partition_id"]

        limitations = assemble_limitations(
            scenario_id=scenario_id,
            profile=profile,
            tor_backend=live.tor_backend,
            relay_count=relay_count,
        )

        async with self.db.write_session() as session:
            ev_exh = await self.bus.stage_in_tx(
                session,
                event_type="attack.exhaustion_started",
                payload={
                    "attack_id": attack_id,
                    "deployment_id": live.deployment_id,
                    "sub_kind": sub_kind,
                    "target_node_id": target_node_id,
                    "max_connections": max_connections,
                    "rate_per_s": rate_per_s,
                    "duration_s": duration_s,
                    "watchdog": {
                        "cpu_pct": wd_cpu_pct,
                        "cpu_sustain_s": wd_cpu_sustain_s,
                        "min_ram_bytes": wd_min_ram,
                    },
                },
                source="attacks.availability",
                mode=Mode.REAL,
                severity=EventSeverity.WARNING,
                subject=SubjectRef(node_id=target_node_id, deployment_id=live.deployment_id),
                run_id=run_id,
                phase=phase,
            )
            ev_started = await self.bus.stage_in_tx(
                session,
                event_type="attack.started",
                payload={
                    "attack_id": attack_id,
                    "scenario_id": scenario_id,
                    "kind": "availability",
                    "sub_kind": sub_kind,
                    "deployment_id": live.deployment_id,
                    "target_node_id": target_node_id,
                },
                source="attacks.service",
                mode=Mode.REAL,
                severity=EventSeverity.WARNING,
                subject=SubjectRef(node_id=target_node_id, deployment_id=live.deployment_id),
                run_id=run_id,
                phase=phase,
            )
            rec = await AttackRepository.create(
                session,
                attack_id=attack_id,
                deployment_id=live.deployment_id,
                run_id=run_id,
                phase=phase,
                scenario_id=scenario_id,
                kind="availability",
                name=f"{entry['name']} ({sub_kind})",
                objective=str(entry["objective"]),
                adversary_profile_id=profile.id,
                config={
                    **config,
                    "sub_kind": sub_kind,
                    "target_node_ids": [target_node_id],
                    "watchdog_cpu_pct": wd_cpu_pct,
                    "watchdog_cpu_sustain_s": wd_cpu_sustain_s,
                    "watchdog_min_ram_bytes": wd_min_ram,
                },
                safety_validation={"passed": True, "checks": checks},
                status="running",
                mode=Mode.REAL.value,
                observations={"launch": launch_details, "target_telemetry_before": before_telemetry},
                measurements={
                    "watchdog_thresholds": {
                        "cpu_pct": wd_cpu_pct,
                        "cpu_sustain_s": wd_cpu_sustain_s,
                        "min_ram_bytes": wd_min_ram,
                    }
                },
                results={},
                limitations=limitations,
                started_at=now,
            )
            await AuditRepository.record(
                session,
                actor=actor,
                action="attack.availability_start",
                target=attack_id,
                outcome="ok",
                details=launch_details,
            )
            out = self._serialize_attack(rec)

        self.bus.fanout(ev_exh)
        self.bus.fanout(ev_started)

        self._active[attack_id] = handle
        handle.watchdog_task = asyncio.create_task(self._watchdog_loop(handle))
        return out

    # ------------------------------------------------------------------
    # S21: Sybil (Deployed REAL + Monte Carlo SIMULATED)
    # ------------------------------------------------------------------

    async def _start_sybil_deployed(
        self,
        *,
        entry: dict[str, Any],
        live: LiveDeploymentState | None,
        profile: AdversaryProfileModel,
        target_refs: list[str],
        config: dict[str, Any],
        run_id: str | None,
        phase: str,
        actor: str,
    ) -> dict[str, Any]:
        # Reuses relay compromise designation across k Sybil relays with explicit S21 caveats
        result = await self._start_relay_compromise(
            entry=entry,
            live=live,
            profile=profile,
            target_refs=target_refs,
            config={**config, "sybil_mode": "deployed"},
            run_id=run_id,
            phase=phase,
            actor=actor,
        )
        return result

    async def run_sybil_model(
        self,
        params: SybilMonteCarloRequest,
        *,
        actor: str = "operator",
    ) -> dict[str, Any]:
        """Execute seeded S21 Monte Carlo Sybil path-selection model (strictly mode=simulated)."""
        model_out = await asyncio.to_thread(run_sybil_monte_carlo, params)
        attack_id = generate_prefixed_id("atk")
        now = datetime.now(UTC)

        async with self.db.write_session() as session:
            # Record simulated measurement using SIMULATION_MODEL_WRITER (provenance enforced!)
            await MeasurementRepository.record(
                session,
                writer=SIMULATION_MODEL_WRITER,
                metric="sybil_mc_e2e_prob",
                value=float(model_out["per_circuit"]["simulated_e2e_prob"]),
                unit="probability",
                mode=Mode.SIMULATED,
                source="model:sybil_mc",
                method="bandwidth_weighted_guard_rotation_monte_carlo",
                conditions_emulated=False,
                subject={"attack_id": attack_id},
                ts=now,
                mono_ns=time.monotonic_ns(),
            )
            await AttackRepository.create(
                session,
                attack_id=attack_id,
                deployment_id=None,
                run_id=None,
                phase="model",
                scenario_id="S21",
                kind="sybil_model",
                name="Sybil Monte Carlo Path-Selection Model",
                objective=(
                    "Model guard and guard+exit compromise probabilities "
                    "over guard rotations with 95% CIs."
                ),
                adversary_profile_id="adv_sybil",
                config=params.model_dump(mode="json"),
                safety_validation={
                    "passed": True,
                    "checks": [
                        {
                            "check": "simulation_only",
                            "passed": True,
                            "detail": "No live infrastructure touched.",
                        }
                    ],
                },
                status="completed",
                mode=Mode.SIMULATED.value,
                observations={"assumptions": model_out["assumptions"]},
                measurements=model_out["per_circuit"],
                results=model_out,
                limitations=model_out["limitations"],
                started_at=now,
                ended_at=now,
            )
            await AuditRepository.record(
                session,
                actor=actor,
                action="model.sybil_mc",
                target=attack_id,
                outcome="ok",
                details={"seed": params.seed, "trials": params.trials},
            )
        return {"attack_id": attack_id, **model_out}

    # ------------------------------------------------------------------
    # S17-S20: Traffic-Analysis Data Collection Pipelines
    # ------------------------------------------------------------------

    async def _start_traffic_collection(
        self,
        *,
        entry: dict[str, Any],
        live: LiveDeploymentState | None,
        profile: AdversaryProfileModel,
        target_refs: list[str],
        config: dict[str, Any],
        run_id: str | None,
        phase: str,
        actor: str,
    ) -> dict[str, Any]:
        scenario_id = str(entry["scenario_id"])
        client_nodes = [n for n in (live.topology.nodes if live else []) if n.kind == NodeKind.TOR_CLIENT]
        server_nodes = [n for n in (live.topology.nodes if live else []) if n.kind == NodeKind.SERVER]

        effective_refs = target_refs
        if not effective_refs and client_nodes:
            effective_refs = [client_nodes[0].id]

        ok, checks, resolved_ids = await self.validate_safety(
            scenario_id=scenario_id,
            live=live,
            target_node_refs=effective_refs,
            config=config,
            require_namespaced=True,
            require_captures=True,
        )
        if not ok or live is None or not resolved_ids:
            await self._refuse_attack(
                scenario_id=scenario_id,
                checks=checks,
                actor=actor,
                deployment_id=live.deployment_id if live else None,
            )
        assert live is not None and live.ns_plan is not None

        client_id = resolved_ids[0]
        client_plan = live.plans.get(client_id)
        if client_plan is None or client_plan.socks_port is None:
            raise OnyxError(
                "NO_CLIENT_SOCKS", f"Node '{client_id}' has no active Tor SOCKS port.", http_status=422
            )
        server_id = server_nodes[0].id if server_nodes else next(iter(live.server_ports.keys()), None)
        if server_id is None or server_id not in live.server_ports:
            raise OnyxError(
                "NO_LAB_SERVER", "Active deployment has no running onyx-httpd lab server.", http_status=409
            )

        attack_id = generate_prefixed_id("atk")
        now = datetime.now(UTC)
        seed = int(config.get("seed", 424242))
        rng = random.Random(seed)  # noqa: S311
        relay_count = sum(1 for n in live.topology.nodes if _is_relay_kind(n.kind))

        # Start vantage captures appropriate to S17 vs S18/S19/S20
        started_caps: list[dict[str, Any]] = []
        entry_cap = await self.capture.start_capture(
            deployment_id=live.deployment_id,
            node_id=client_id,
            vantage="client_uplink",
            snaplen=256 if scenario_id != "S18" else 65535,
            run_id=run_id,
            phase=phase,
            actor=actor,
        )
        started_caps.append(entry_cap)

        if scenario_id == "S17":
            exit_cap = await self.capture.start_capture(
                deployment_id=live.deployment_id,
                node_id=server_id,
                vantage="server_uplink",
                snaplen=256,
                run_id=run_id,
                phase=phase,
                actor=actor,
            )
            started_caps.append(exit_cap)

        await asyncio.sleep(0.4)

        client_ns = live.ns_plan.nodes[client_id].ns_name
        server_host = live.server_hosts[server_id]
        server_port = live.server_ports[server_id]

        ground_truth_records: list[dict[str, Any]] = []
        try:
            if scenario_id == "S20":
                num_sites = max(2, min(int(config.get("num_sites", 3)), 25))
                visits_per_site = max(1, min(int(config.get("visits_per_site", 2)), 20))
                newnym = bool(config.get("newnym_between_visits", True))
                visit_order = [
                    (site_id, v) for site_id in range(1, num_sites + 1) for v in range(1, visits_per_site + 1)
                ]
                rng.shuffle(visit_order)
                ctrl = live.controllers.get(client_id)

                for visit_idx, (site_id, rep) in enumerate(visit_order, start=1):
                    if newnym and ctrl is not None and visit_idx > 1:
                        with contextlib.suppress(Exception):
                            await ctrl.signal("NEWNYM")
                        await asyncio.sleep(0.25)
                    t_start_ns = time.monotonic_ns()
                    probe = await self.labd.proc_run_probe(
                        {
                            "ns": client_ns,
                            "probe_kind": "tor_ttfb",
                            "socks_host": client_plan.address,
                            "socks_port": client_plan.socks_port,
                            "target_host": server_host,
                            "target_port": server_port,
                            "http_path": f"/site/{site_id}",
                            "timeout_s": 12.0,
                        },
                        timeout_s=18.0,
                    )
                    # Also fetch one deterministic asset per visit so page trace has multi-request burst
                    asset_bytes = 4096 + (site_id * 4096)
                    asset_probe = await self.labd.proc_run_probe(
                        {
                            "ns": client_ns,
                            "probe_kind": "tor_ttfb",
                            "socks_host": client_plan.address,
                            "socks_port": client_plan.socks_port,
                            "target_host": server_host,
                            "target_port": server_port,
                            "http_path": f"/site/{site_id}/asset/0?bytes={asset_bytes}",
                            "timeout_s": 12.0,
                        },
                        timeout_s=18.0,
                    )
                    t_end_ns = time.monotonic_ns()
                    ground_truth_records.append(
                        {
                            "visit_id": f"v{visit_idx:04d}",
                            "site_id": site_id,
                            "repetition": rep,
                            "client_node_id": client_id,
                            "start_mono_ns": t_start_ns,
                            "end_mono_ns": t_end_ns,
                            "ok": bool(probe.get("ok") and asset_probe.get("ok")),
                            "html_bytes": int(probe.get("bytes_received") or 0),
                            "asset_bytes": int(asset_probe.get("bytes_received") or 0),
                        }
                    )
                    await asyncio.sleep(0.15)
            else:
                requests_n = max(2, min(int(config.get("requests", 4)), 20))
                payload_bytes = max(4096, min(int(config.get("payload_bytes", 32768)), 524_288))
                for idx in range(1, requests_n + 1):
                    req_bytes = (
                        payload_bytes if scenario_id != "S17" else int(payload_bytes * (0.5 + rng.random()))
                    )
                    t_start_ns = time.monotonic_ns()
                    probe = await self.labd.proc_run_probe(
                        {
                            "ns": client_ns,
                            "probe_kind": "tor_ttfb",
                            "socks_host": client_plan.address,
                            "socks_port": client_plan.socks_port,
                            "target_host": server_host,
                            "target_port": server_port,
                            "http_path": f"/payload?bytes={req_bytes}",
                            "timeout_s": 12.0,
                        },
                        timeout_s=18.0,
                    )
                    t_end_ns = time.monotonic_ns()
                    ground_truth_records.append(
                        {
                            "flow_index": idx,
                            "client_node_id": client_id,
                            "server_node_id": server_id,
                            "start_mono_ns": t_start_ns,
                            "end_mono_ns": t_end_ns,
                            "requested_bytes": req_bytes,
                            "received_bytes": int(probe.get("bytes_received") or 0),
                            "ttfb_ms": probe.get("ttfb_ms"),
                            "ok": bool(probe.get("ok")),
                        }
                    )
                    await asyncio.sleep(0.2)
        finally:
            await asyncio.sleep(0.4)
            stopped_caps: list[dict[str, Any]] = []
            for cap in started_caps:
                with contextlib.suppress(Exception):
                    done = await self.capture.stop_capture(str(cap["id"]), actor=actor)
                    stopped_caps.append(done)

        # Write frozen dataset manifest with explicit separation between adversary_captures and ground_truth
        manifest = {
            "attack_id": attack_id,
            "scenario_id": scenario_id,
            "deployment_id": live.deployment_id,
            "seed": seed,
            "created_at": now.isoformat(),
            "adversary_profile_id": profile.id,
            "adversary_visible_captures": [
                {
                    "capture_id": c["id"],
                    "node_id": c.get("node_id"),
                    "node_name": c.get("node_name"),
                    "vantage": c.get("vantage"),
                    "packets": c.get("packets"),
                    "wire_bytes": c.get("wire_bytes"),
                    "sha256": c.get("sha256"),
                }
                for c in stopped_caps
            ],
            "evaluation_only_ground_truth": ground_truth_records,
        }
        manifest_path = self.datasets_root / f"{scenario_id.lower()}_{attack_id}.json"
        manifest_bytes = json.dumps(manifest, indent=2, sort_keys=True).encode("utf-8")
        manifest_path.write_bytes(manifest_bytes)
        manifest_sha256 = hashlib.sha256(manifest_bytes).hexdigest()

        ended_at = datetime.now(UTC)
        limitations = assemble_limitations(
            scenario_id=scenario_id,
            profile=profile,
            tor_backend=live.tor_backend,
            relay_count=relay_count,
        )

        async with self.db.write_session() as session:
            rec = await AttackRepository.create(
                session,
                attack_id=attack_id,
                deployment_id=live.deployment_id,
                run_id=run_id,
                phase=phase,
                scenario_id=scenario_id,
                kind="traffic_collection",
                name=str(entry["name"]),
                objective=str(entry["objective"]),
                adversary_profile_id=profile.id,
                config={**config, "seed": seed, "target_node_ids": [client_id]},
                safety_validation={"passed": True, "checks": checks},
                status="completed",
                mode=Mode.REAL.value,
                observations={
                    "captures": manifest["adversary_visible_captures"],
                    "dataset_manifest_path": str(manifest_path),
                    "dataset_manifest_sha256": manifest_sha256,
                },
                measurements={
                    "captures_collected": len(stopped_caps),
                    "total_packets": sum(int(c.get("packets") or 0) for c in stopped_caps),
                    "total_wire_bytes": sum(int(c.get("wire_bytes") or 0) for c in stopped_caps),
                    "ground_truth_sessions": len(ground_truth_records),
                    "successful_sessions": sum(1 for r in ground_truth_records if r.get("ok")),
                },
                results={
                    "dataset_manifest_path": str(manifest_path),
                    "dataset_manifest_sha256": manifest_sha256,
                    "ground_truth_separated": True,
                    "ready_for_phase11_research": True,
                },
                limitations=limitations,
                started_at=now,
                ended_at=ended_at,
            )
            await AuditRepository.record(
                session,
                actor=actor,
                action="attack.traffic_collection",
                target=attack_id,
                outcome="ok",
                details={"scenario_id": scenario_id, "manifest_sha256": manifest_sha256},
            )
            ev_done = await self.bus.stage_in_tx(
                session,
                event_type="attack.stopped",
                payload={
                    "attack_id": attack_id,
                    "scenario_id": scenario_id,
                    "reason": "collection_completed",
                    "manifest_sha256": manifest_sha256,
                },
                source="attacks.service",
                mode=Mode.REAL,
                severity=EventSeverity.INFO,
                subject=SubjectRef(deployment_id=live.deployment_id, node_id=client_id),
                run_id=run_id,
                phase=phase,
            )
            out = self._serialize_attack(rec)
        self.bus.fanout(ev_done)
        return out

    # ------------------------------------------------------------------
    # Stop, Refresh & Panic Teardown
    # ------------------------------------------------------------------

    async def stop_attack(
        self,
        attack_id: str,
        *,
        actor: str = "operator",
        reason: str = "operator_stopped",
        watchdog_tripped: bool = False,
        extra_results: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Cleanly deactivate an active attack, restore kernel/compromise state, and persist results."""
        async with self._stop_lock(attack_id):
            handle = self._active.pop(attack_id, None)
            async with self.db.read_session() as session:
                existing = await AttackRepository.get(session, attack_id)
            if existing is None:
                raise NotFoundError("attack", attack_id)

            live = self.tor_manager.get_active(existing.deployment_id)
            observations = dict(existing.observations or {})
            measurements = dict(existing.measurements or {})
            results = dict(existing.results or {})
            if extra_results:
                results.update(extra_results)

            if handle is not None:
                handle.stop_event.set()
                if handle.watchdog_task is not None and handle.watchdog_task is not asyncio.current_task():
                    handle.watchdog_task.cancel()
                    with contextlib.suppress(asyncio.CancelledError, Exception):
                        await handle.watchdog_task
                if (
                    handle.local_load_task is not None
                    and handle.local_load_task is not asyncio.current_task()
                ):
                    handle.local_load_task.cancel()
                    with contextlib.suppress(asyncio.CancelledError, Exception):
                        await handle.local_load_task

                for proc_id in handle.loadgen_proc_ids:
                    with contextlib.suppress(Exception):
                        await self.labd.proc_stop(proc_id, timeout_s=3.0)

                if handle.stats_file is not None and handle.stats_file.is_file():
                    with contextlib.suppress(OSError):
                        lines = [
                            ln
                            for ln in handle.stats_file.read_text(
                                encoding="utf-8", errors="replace"
                            ).splitlines()
                            if ln.strip()
                        ]
                        if lines:
                            last_stat = json.loads(lines[-1])
                            results["loadgen_final_stats"] = last_stat
                            measurements["loadgen_samples"] = len(lines)

                for ns, drop_id in handle.drop_rules:
                    with contextlib.suppress(Exception):
                        stats = await self.labd.fw_selective_drop_stats(ns, drop_id)
                        observations["kernel_drop_counters"] = stats
                        measurements["dropped_packets"] = stats.get("dropped_packets", 0)
                        measurements["dropped_bytes"] = stats.get("dropped_bytes", 0)
                    with contextlib.suppress(Exception):
                        await self.labd.fw_clear_selective_drop(ns, drop_id)

                for part_id in handle.partition_ids:
                    with contextlib.suppress(Exception):
                        await self.emulation.heal_partition(
                            part_id,
                            deployment_id=handle.deployment_id,
                            actor=actor,
                        )

                for cap_id in handle.capture_ids:
                    with contextlib.suppress(Exception):
                        await self.capture.stop_capture(cap_id, actor=actor)

                if live is not None and handle.target_node_id is not None:
                    observations["target_telemetry_after"] = await self._sample_target_telemetry(
                        live,
                        handle.target_node_id,
                    )

            # Clear simulated_compromise flags and refresh final impact on compromise attacks
            envelopes = []
            now = datetime.now(UTC)
            final_status = (
                "stopped_by_watchdog"
                if watchdog_tripped
                else ("completed" if reason == "duration_completed" else "stopped")
            )
            async with self.db.write_session() as session:
                if handle is not None and handle.compromised_node_ids and live is not None:
                    node_by_id = {n.id: n for n in live.topology.nodes}
                    impact = await compute_compromise_impact(
                        session,
                        live=live,
                        compromised_node_ids=set(handle.compromised_node_ids),
                    )
                    measurements.update(
                        {
                            "total_client_circuits": impact["total_client_circuits"],
                            "circuits_via_compromised_any": impact["circuits_via_compromised_any"],
                            "fraction_via_compromised_any": impact["fraction_via_compromised_any"],
                            "circuits_via_compromised_guard": impact["circuits_via_compromised_guard"],
                            "fraction_via_compromised_guard": impact["fraction_via_compromised_guard"],
                            "circuits_via_compromised_middle": impact["circuits_via_compromised_middle"],
                            "fraction_via_compromised_middle": impact["fraction_via_compromised_middle"],
                            "circuits_via_compromised_exit": impact["circuits_via_compromised_exit"],
                            "fraction_via_compromised_exit": impact["fraction_via_compromised_exit"],
                            "circuits_end_to_end_compromised": impact["circuits_end_to_end_compromised"],
                            "fraction_end_to_end_compromised": impact["fraction_end_to_end_compromised"],
                        }
                    )
                    results["circ_event_crosscheck"] = impact["circ_event_crosscheck"]
                    results["exit_streams"] = impact["exit_streams"]

                    for nid in handle.compromised_node_ids:
                        node = node_by_id.get(nid)
                        if node is not None:
                            await DeploymentRepository.upsert_node_runtime(
                                session,
                                deployment_id=live.deployment_id,
                                node_id=nid,
                                node_name=node.name,
                                kind=node.kind.value,
                                execution=node.execution.value,
                                status=live.node_status.get(nid, "running"),
                                pid=live.node_pids.get(nid),
                                simulated_compromise=False,
                            )
                        ev_clr = await self.bus.stage_in_tx(
                            session,
                            event_type="attack.node_compromise_simulated",
                            payload={
                                "attack_id": attack_id,
                                "node_id": nid,
                                "compromised": False,
                            },
                            source="attacks.compromise",
                            mode=Mode.SIMULATED,
                            severity=EventSeverity.INFO,
                            subject=SubjectRef(node_id=nid, deployment_id=live.deployment_id),
                        )
                        envelopes.append(ev_clr)

                updated = await AttackRepository.update(
                    session,
                    attack_id,
                    status=final_status,
                    observations=observations,
                    measurements=measurements,
                    results=results,
                    watchdog_tripped=watchdog_tripped or existing.watchdog_tripped,
                    watchdog_reason=reason if watchdog_tripped else existing.watchdog_reason,
                    ended_at=now,
                )
                ev_stop = await self.bus.stage_in_tx(
                    session,
                    event_type="attack.stopped",
                    payload={
                        "attack_id": attack_id,
                        "scenario_id": existing.scenario_id,
                        "reason": reason,
                        "watchdog_tripped": watchdog_tripped,
                        "actor": actor,
                    },
                    source="attacks.service",
                    mode=Mode.REAL,
                    severity=EventSeverity.CRITICAL if watchdog_tripped else EventSeverity.INFO,
                    subject=SubjectRef(
                        deployment_id=existing.deployment_id,
                        node_id=handle.target_node_id if handle else None,
                    ),
                )
                envelopes.append(ev_stop)
                await AuditRepository.record(
                    session,
                    actor=actor,
                    action="attack.stop",
                    target=attack_id,
                    outcome="watchdog_stopped" if watchdog_tripped else "ok",
                    details={"reason": reason, "watchdog_tripped": watchdog_tripped},
                )
                assert updated is not None
                out = self._serialize_attack(updated)

            for ev in envelopes:
                self.bus.fanout(ev)
            return out

    async def stop_all_active(self, *, actor: str = "system.panic") -> int:
        ids = list(self._active.keys())
        stopped = 0
        for aid in ids:
            with contextlib.suppress(Exception):
                await self.stop_attack(aid, actor=actor, reason=f"stopped_by_{actor}")
                stopped += 1
        return stopped

    async def refresh_attack(self, attack_id: str) -> dict[str, Any]:
        """Re-read an attack record, refreshing live compromise impact or loadgen stats if active."""
        async with self.db.read_session() as session:
            rec = await AttackRepository.get(session, attack_id)
        if rec is None:
            raise NotFoundError("attack", attack_id)

        handle = self._active.get(attack_id)
        if handle is None:
            return self._serialize_attack(rec)

        live = self.tor_manager.get_active(rec.deployment_id)
        observations = dict(rec.observations or {})
        measurements = dict(rec.measurements or {})
        results = dict(rec.results or {})

        if handle.kind == "relay_compromise" and live is not None:
            async with self.db.read_session() as session:
                impact = await compute_compromise_impact(
                    session,
                    live=live,
                    compromised_node_ids=set(handle.compromised_node_ids),
                )
            measurements.update(
                {
                    "total_client_circuits": impact["total_client_circuits"],
                    "circuits_via_compromised_any": impact["circuits_via_compromised_any"],
                    "fraction_via_compromised_any": impact["fraction_via_compromised_any"],
                    "circuits_via_compromised_guard": impact["circuits_via_compromised_guard"],
                    "fraction_via_compromised_guard": impact["fraction_via_compromised_guard"],
                    "circuits_via_compromised_middle": impact["circuits_via_compromised_middle"],
                    "fraction_via_compromised_middle": impact["fraction_via_compromised_middle"],
                    "circuits_via_compromised_exit": impact["circuits_via_compromised_exit"],
                    "fraction_via_compromised_exit": impact["fraction_via_compromised_exit"],
                    "circuits_end_to_end_compromised": impact["circuits_end_to_end_compromised"],
                    "fraction_end_to_end_compromised": impact["fraction_end_to_end_compromised"],
                }
            )
            results["circ_event_crosscheck"] = impact["circ_event_crosscheck"]
            results["exit_streams"] = impact["exit_streams"]
        elif handle.kind == "availability" and live is not None:
            if handle.target_node_id:
                observations["target_telemetry_live"] = await self._sample_target_telemetry(
                    live, handle.target_node_id
                )
            if handle.stats_file is not None and handle.stats_file.is_file():
                with contextlib.suppress(OSError, ValueError):
                    lines = [
                        ln
                        for ln in handle.stats_file.read_text(encoding="utf-8", errors="replace").splitlines()
                        if ln.strip()
                    ]
                    if lines:
                        results["loadgen_latest_stats"] = json.loads(lines[-1])
        elif handle.kind == "selective_drop" and handle.drop_rules:
            ns, drop_id = handle.drop_rules[0]
            with contextlib.suppress(Exception):
                stats = await self.labd.fw_selective_drop_stats(ns, drop_id)
                observations["kernel_drop_counters"] = stats
                measurements["dropped_packets"] = stats.get("dropped_packets", 0)
                measurements["dropped_bytes"] = stats.get("dropped_bytes", 0)

        async with self.db.write_session() as session:
            updated = await AttackRepository.update(
                session,
                attack_id,
                observations=observations,
                measurements=measurements,
                results=results,
            )
            assert updated is not None
            return self._serialize_attack(updated)

    async def list_attacks(
        self,
        *,
        deployment_id: str | None = None,
        scenario_id: str | None = None,
        status: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        async with self.db.read_session() as session:
            rows = await AttackRepository.list_attacks(
                session,
                deployment_id=deployment_id,
                scenario_id=scenario_id,
                status=status,
                limit=limit,
            )
        return [self._serialize_attack(r) for r in rows]

    @staticmethod
    def get_catalogue() -> list[dict[str, Any]]:
        return list(ATTACK_CATALOGUE)

    @staticmethod
    def _serialize_attack(rec: AttackRecord) -> dict[str, Any]:
        return {
            "id": rec.id,
            "deployment_id": rec.deployment_id,
            "run_id": rec.run_id,
            "phase": rec.phase,
            "scenario_id": rec.scenario_id,
            "kind": rec.kind,
            "name": rec.name,
            "objective": rec.objective,
            "adversary_profile_id": rec.adversary_profile_id,
            "config": rec.config,
            "safety_validation": rec.safety_validation,
            "status": rec.status,
            "mode": rec.mode,
            "observations": rec.observations,
            "measurements": rec.measurements,
            "results": rec.results,
            "limitations": rec.limitations,
            "watchdog_tripped": rec.watchdog_tripped,
            "watchdog_reason": rec.watchdog_reason,
            "started_at": rec.started_at,
            "ended_at": rec.ended_at,
            "created_at": rec.created_at,
            "updated_at": rec.updated_at,
        }
