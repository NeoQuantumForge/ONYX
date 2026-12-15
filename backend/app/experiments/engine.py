"""Phase 12 Experiment Management Engine — versioning, lifecycle orchestration, playback, and comparisons."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import importlib.metadata
import json
import shutil
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, cast

import psutil
import yaml

from app.attacks.service import AttackService
from app.attacks.sybil import SybilMonteCarloRequest
from app.capture.service import CaptureService
from app.core.config import ResourceProfile, Settings
from app.core.errors import NotFoundError, OnyxError
from app.core.event_types import EventSeverity
from app.core.events import EventBus, generate_prefixed_id
from app.core.logging import get_logger
from app.core.provenance import ANALYTICS_WRITER, REAL_INFRA_WRITER, Mode
from app.database.engine import DatabaseManager
from app.database.models import ExperimentRecord, RunRecord
from app.database.repositories.attacks import AdversaryProfileRepository
from app.database.repositories.deployments import DeploymentRepository
from app.database.repositories.events import EventRepository
from app.database.repositories.experiments import ExperimentRepository
from app.database.repositories.measurements import MeasurementRepository
from app.database.repositories.system import AuditRepository
from app.database.repositories.topologies import TopologyRepository
from app.defenses.service import DefenceService
from app.experiments.catalogue import (
    evaluate_template_readiness,
    get_catalogue_scenario,
    load_catalogue_scenarios,
    serialize_catalogue_scenario,
)
from app.experiments.models import (
    CleanupStatus,
    ExperimentDefinitionModel,
    ExperimentValidationReport,
    PhaseSpec,
    RunStatus,
    ValidationIssueModel,
    canonical_definition_sha256,
    derive_repetition_seed,
)
from app.experiments.preflight import run_preflight_checks
from app.experiments.replay import build_run_playback
from app.experiments.scheduler import ExperimentScheduler, ScheduledRunItem
from app.infrastructure.capabilities import collect_environment_snapshot, inspect_capabilities
from app.infrastructure.labd_client import LabdClient
from app.infrastructure.tor.manager import LiveDeploymentState, TorDeploymentManager
from app.infrastructure.tor.presets import PresetId, build_loopback_preset_payload
from app.monitoring.resources import ResourceSampler
from app.network.emulation import EmulationService
from app.network.service import TopologyService
from app.network.topology import TopologyExportDocument, TopologyModel
from app.protocols.registry import NodeKind
from app.research.service import ResearchService
from app.research.statistics import (
    compare_distributions,
    descriptive_stats,
    holm_bonferroni,
)
from app.traffic.service import TrafficService

logger = get_logger(__name__)

_KEY_PACKAGES = (
    "fastapi",
    "pydantic",
    "SQLAlchemy",
    "numpy",
    "scipy",
    "scikit-learn",
    "pyarrow",
    "reportlab",
    "matplotlib",
    "jsonschema",
)


def _git_commit_sha() -> str:
    git_bin = shutil.which("git")
    if not git_bin:
        return "unknown"
    repo_root = Path(__file__).resolve().parents[3]
    try:
        res = subprocess.run(
            [git_bin, "rev-parse", "--short=12", "HEAD"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=2.0,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip()
    except OSError:
        pass
    return "unknown"


def _packages_snapshot() -> tuple[dict[str, str], str]:
    versions: dict[str, str] = {}
    for pkg in _KEY_PACKAGES:
        try:
            versions[pkg] = importlib.metadata.version(pkg)
        except importlib.metadata.PackageNotFoundError:
            continue
    all_dists = sorted(
        f"{d.metadata.get('Name', d.name)}=={d.version}"
        for d in importlib.metadata.distributions()
        if d.metadata.get("Name") or getattr(d, "name", None)
    )
    freeze_hash = hashlib.sha256("\n".join(all_dists).encode("utf-8")).hexdigest()
    return versions, freeze_hash


def _tcp_congestion_control() -> str:
    p = Path("/proc/sys/net/ipv4/tcp_congestion_control")
    if p.exists():
        try:
            return p.read_text(encoding="utf-8").strip()
        except OSError:
            pass
    return "unknown"


class ExperimentService:
    """Orchestrates experiment definitions, versions, scheduled runs, playback, and run comparisons."""

    def __init__(
        self,
        *,
        settings: Settings,
        db: DatabaseManager,
        bus: EventBus,
        sampler: ResourceSampler,
        labd_client: LabdClient,
        tor_manager: TorDeploymentManager,
        emulation_service: EmulationService,
        traffic_service: TrafficService,
        capture_service: CaptureService,
        attack_service: AttackService,
        defence_service: DefenceService,
        research_service: ResearchService,
    ) -> None:
        self.settings = settings
        self.db = db
        self.bus = bus
        self.sampler = sampler
        self.labd_client = labd_client
        self.tor_manager = tor_manager
        self.emulation_service = emulation_service
        self.traffic_service = traffic_service
        self.capture_service = capture_service
        self.attack_service = attack_service
        self.defence_service = defence_service
        self.research_service = research_service
        self.scheduler = ExperimentScheduler(lambda: self.sampler.active_profile)

    async def startup(self) -> None:
        async with self.db.write_session() as session:
            reconciled = await ExperimentRepository.reconcile_interrupted_runs(session)
        if reconciled:
            logger.warning(
                "reconciled_interrupted_experiment_runs", count=len(reconciled), run_ids=reconciled
            )
        self.scheduler.start()

    async def shutdown(self) -> int:
        cancelled = await self.scheduler.stop()
        async with self.db.write_session() as session:
            await ExperimentRepository.reconcile_interrupted_runs(session)
        return cancelled

    def collect_environment_snapshot(self) -> dict[str, Any]:
        """Collect complete reproducibility EnvironmentSnapshot (RESEARCH_METHODOLOGY.md §5)."""
        base = collect_environment_snapshot(self.settings)
        caps = inspect_capabilities(self.settings)
        pkg_versions, freeze_sha256 = _packages_snapshot()
        vm = psutil.virtual_memory()
        snap = {
            **base,
            "profile": self.sampler.active_profile.value,
            "captured_at": datetime.now(UTC).isoformat(),
            "git_commit": _git_commit_sha(),
            "packages": pkg_versions,
            "pip_freeze_sha256": freeze_sha256,
            "tor_version": caps.tools["tor"].version if "tor" in caps.tools else None,
            "obfs4_version": caps.tools["obfs4proxy"].version if "obfs4proxy" in caps.tools else None,
            "tshark_version": caps.tools["tshark"].version if "tshark" in caps.tools else None,
            "tcp_congestion_control": _tcp_congestion_control(),
            "host_cpu_count": psutil.cpu_count(logical=True) or 1,
            "host_cpu_pct": round(psutil.cpu_percent(interval=None), 2),
            "host_ram_total_mib": int(vm.total // (1024**2)),
            "host_ram_available_mib": int(vm.available // (1024**2)),
            "offload_policy": "tso/gso/gro disabled on namespaced lab veths where supported",
        }
        return snap

    # --- Catalogue S01-S30 ---

    def list_catalogue(self, *, category: str | None = None) -> list[dict[str, Any]]:
        caps = inspect_capabilities(self.settings)
        scenarios = load_catalogue_scenarios()
        if category:
            scenarios = [s for s in scenarios if s.category == category]
        return [serialize_catalogue_scenario(s, capabilities=caps, include_yaml=False) for s in scenarios]

    def get_catalogue_item(self, scenario_ref: str) -> dict[str, Any]:
        caps = inspect_capabilities(self.settings)
        sc = get_catalogue_scenario(scenario_ref)
        return serialize_catalogue_scenario(sc, capabilities=caps, include_yaml=True)

    # --- Experiment CRUD & Versioning ---

    @staticmethod
    def _serialize_experiment(rec: ExperimentRecord) -> dict[str, Any]:
        return {
            "id": rec.id,
            "name": rec.name,
            "objective": rec.objective,
            "description": rec.description,
            "version": rec.version,
            "catalogue_ref": rec.catalogue_ref,
            "topology_id": rec.topology_id,
            "topology_revision": rec.topology_revision,
            "adversary_profile_id": rec.adversary_profile_id,
            "resource_profile": rec.resource_profile,
            "seed": rec.seed,
            "repetitions": rec.repetitions,
            "status": rec.status,
            "definition": rec.definition,
            "definition_sha256": rec.definition_sha256,
            "created_at": rec.created_at,
            "updated_at": rec.updated_at,
        }

    @staticmethod
    def _serialize_run(rec: RunRecord) -> dict[str, Any]:
        return {
            "id": rec.id,
            "experiment_id": rec.experiment_id,
            "experiment_version": rec.experiment_version,
            "batch_id": rec.batch_id,
            "parent_run_id": rec.parent_run_id,
            "repetition": rec.repetition,
            "total_repetitions": rec.total_repetitions,
            "seed": rec.seed,
            "status": rec.status,
            "current_phase": rec.current_phase,
            "deployment_id": rec.deployment_id,
            "environment": rec.environment,
            "preflight": rec.preflight,
            "phase_windows": rec.phase_windows,
            "artifacts": rec.artifacts,
            "summary": rec.summary,
            "cleanup_status": rec.cleanup_status,
            "error": rec.error,
            "scheduled_for": rec.scheduled_for,
            "started_at": rec.started_at,
            "ended_at": rec.ended_at,
            "created_at": rec.created_at,
            "updated_at": rec.updated_at,
        }

    @staticmethod
    def _topology_from_revision(
        topo_rec: Any,
        rev_document: dict[str, Any],
        revision: int,
    ) -> TopologyModel:
        if "topology" in rev_document and "schema_version" in rev_document:
            doc = TopologyExportDocument.model_validate(rev_document)
            return TopologyModel(
                id=topo_rec.id,
                name=doc.topology.name,
                description=doc.topology.description,
                version=revision,
                tor_backend=doc.topology.tor_backend,
                lab_cidr=doc.topology.lab_cidr,
                nodes=doc.topology.nodes,
                links=doc.topology.links,
                created_at=topo_rec.created_at,
                updated_at=topo_rec.updated_at,
            )
        return TopologyModel.model_validate(rev_document)

    async def _ensure_topology_revision(self, topology_id: str, revision: int) -> tuple[TopologyModel, int]:
        async with self.db.read_session() as session:
            topo_rec = await TopologyRepository.get_record(session, topology_id)
            if topo_rec is None:
                raise NotFoundError("topology", topology_id)
            rev_rec = await TopologyRepository.get_revision(session, topology_id, revision)
            if rev_rec is not None:
                return (
                    self._topology_from_revision(topo_rec, rev_rec.document, rev_rec.revision),
                    rev_rec.revision,
                )
        # Auto-snapshot current working topology as revision if none exist yet
        topo_svc = TopologyService(
            db=self.db,
            bus=self.bus,
            settings=self.settings,
            sampler=self.sampler,
        )
        revs, _ = await topo_svc.list_revisions(topology_id)
        if not revs:
            snap, _ = await topo_svc.save_revision(
                topology_id,
                expected_version=None,
                label="Auto-snapshot for experiment",
                actor="experiments.engine",
            )
            rev_num = int(snap["revision"])
            return self._topology_from_revision(topo_rec, snap["document"], rev_num), rev_num
        latest_num = int(revs[0]["revision"])
        latest_rec, _ = await topo_svc.get_revision(topology_id, latest_num)
        rev_num = int(latest_rec["revision"])
        return self._topology_from_revision(topo_rec, latest_rec["document"], rev_num), rev_num

    async def create_experiment(
        self,
        definition: ExperimentDefinitionModel,
        *,
        change_note: str | None = "Initial version",
        actor: str = "operator",
    ) -> dict[str, Any]:
        _, resolved_rev = await self._ensure_topology_revision(
            definition.topology_id,
            definition.topology_revision,
        )
        norm_def = definition.model_copy(update={"topology_revision": resolved_rev})
        def_dict = norm_def.model_dump(mode="json")
        def_sha = canonical_definition_sha256(def_dict)

        async with self.db.write_session() as session:
            rec = await ExperimentRepository.create_experiment(
                session,
                name=norm_def.name,
                objective=norm_def.objective,
                description=norm_def.description,
                catalogue_ref=norm_def.catalogue_ref,
                topology_id=norm_def.topology_id,
                topology_revision=resolved_rev,
                adversary_profile_id=norm_def.adversary_profile_id,
                resource_profile=norm_def.resource_profile,
                seed=norm_def.seed,
                repetitions=norm_def.repetitions,
                definition=def_dict,
                definition_sha256=def_sha,
                change_note=change_note,
            )
            await AuditRepository.record(
                session,
                actor=actor,
                action="experiment.create",
                target=rec.id,
                outcome="ok",
                details={"name": rec.name, "version": rec.version, "catalogue_ref": rec.catalogue_ref},
            )
            envelope = await self.bus.stage_in_tx(
                session,
                event_type="experiment.created",
                payload={
                    "experiment_id": rec.id,
                    "name": rec.name,
                    "version": rec.version,
                    "catalogue_ref": rec.catalogue_ref,
                    "topology_id": rec.topology_id,
                    "topology_revision": rec.topology_revision,
                    "sha256": def_sha,
                },
                source="experiments.engine",
                mode=Mode.REAL,
                severity=EventSeverity.INFO,
                topology_id=rec.topology_id,
                experiment_id=rec.id,
            )
        self.bus.fanout(envelope)
        return self._serialize_experiment(rec)

    async def create_from_template(
        self,
        *,
        scenario_ref: str,
        topology_id: str | None = None,
        topology_revision: int | None = None,
        name: str | None = None,
        repetitions: int | None = None,
        seed: int | None = None,
        phase_duration_override_s: int | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        template = get_catalogue_scenario(scenario_ref)

        resolved_topo_id = topology_id
        resolved_rev = topology_revision or 1
        if resolved_topo_id is None:
            preset_id: PresetId = template.topology.template
            payload = build_loopback_preset_payload(preset_id)
            target_name = str(payload["name"])
            target_backend = str(payload["tor_backend"])

            # Reuse an existing topology matching the preset name & backend if available
            async with self.db.read_session() as session:
                existing = await TopologyRepository.list_summaries(session)
                matched = next(
                    (t for t in existing if t["name"] == target_name and t["tor_backend"] == target_backend),
                    None,
                )
            if matched is not None:
                resolved_topo_id = str(matched["id"])
            else:
                topo_svc = TopologyService(
                    db=self.db,
                    bus=self.bus,
                    settings=self.settings,
                    sampler=self.sampler,
                )
                created_topo, _ = await topo_svc.create_topology(
                    name=payload["name"],
                    description=payload["description"],
                    tor_backend=payload["tor_backend"],
                    lab_cidr=payload["lab_cidr"],
                    initial_nodes=payload["nodes"],
                    initial_links=payload["links"],
                    actor=actor,
                )
                resolved_topo_id = created_topo.id
                snap, _ = await topo_svc.save_revision(
                    resolved_topo_id,
                    expected_version=None,
                    label=f"Initial revision for {template.scenario_id}",
                    actor=actor,
                )
                resolved_rev = int(snap["revision"])

        phases = []
        for p in template.phases:
            if phase_duration_override_s is not None:
                phases.append(
                    p.model_copy(
                        update={
                            "duration_s": max(5, phase_duration_override_s),
                            "warmup_s": min(p.warmup_s, max(0, phase_duration_override_s // 4)),
                        }
                    )
                )
            else:
                phases.append(p)

        definition = ExperimentDefinitionModel(
            name=name or f"{template.scenario_id} — {template.name}",
            objective=template.objective,
            description=template.description or template.methodology,
            topology_id=resolved_topo_id,
            topology_revision=resolved_rev,
            infrastructure=template.infrastructure,
            adversary_profile_id=template.adversary_profile,
            phases=phases,
            analyses=list(template.analysis),
            repetitions=repetitions if repetitions is not None else template.repetitions,
            seed=seed if seed is not None else template.seed,
            resource_profile=template.infrastructure.resource_profile,
            catalogue_ref=template.catalogue_ref,
            limitations=list(template.limitations),
        )
        return await self.create_experiment(
            definition,
            change_note=f"Instantiated from catalogue template {template.catalogue_ref}",
            actor=actor,
        )

    async def get_experiment(self, experiment_id: str) -> dict[str, Any]:
        async with self.db.read_session() as session:
            rec = await ExperimentRepository.get_experiment(session, experiment_id)
            if rec is None:
                raise NotFoundError("experiment", experiment_id)
        return self._serialize_experiment(rec)

    async def list_experiments(
        self,
        *,
        status: str | None = None,
        catalogue_ref: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        async with self.db.read_session() as session:
            rows = await ExperimentRepository.list_experiments(
                session,
                status=status,
                catalogue_ref=catalogue_ref,
                limit=limit,
            )
        return [self._serialize_experiment(r) for r in rows]

    async def update_experiment(
        self,
        experiment_id: str,
        definition: ExperimentDefinitionModel,
        *,
        expected_version: int | None = None,
        change_note: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        _, resolved_rev = await self._ensure_topology_revision(
            definition.topology_id,
            definition.topology_revision,
        )
        norm_def = definition.model_copy(update={"topology_revision": resolved_rev})
        def_dict = norm_def.model_dump(mode="json")
        def_sha = canonical_definition_sha256(def_dict)

        async with self.db.write_session() as session:
            rec = await ExperimentRepository.update_experiment(
                session,
                experiment_id,
                expected_version=expected_version,
                name=norm_def.name,
                objective=norm_def.objective,
                description=norm_def.description,
                catalogue_ref=norm_def.catalogue_ref,
                topology_id=norm_def.topology_id,
                topology_revision=resolved_rev,
                adversary_profile_id=norm_def.adversary_profile_id,
                resource_profile=norm_def.resource_profile,
                seed=norm_def.seed,
                repetitions=norm_def.repetitions,
                definition=def_dict,
                definition_sha256=def_sha,
                change_note=change_note,
            )
            await AuditRepository.record(
                session,
                actor=actor,
                action="experiment.update",
                target=rec.id,
                outcome="ok",
                details={"version": rec.version, "sha256": def_sha},
            )
        return self._serialize_experiment(rec)

    async def delete_experiment(self, experiment_id: str, *, actor: str = "operator") -> None:
        async with self.db.write_session() as session:
            await ExperimentRepository.delete_experiment(session, experiment_id)
            await AuditRepository.record(
                session,
                actor=actor,
                action="experiment.delete",
                target=experiment_id,
                outcome="ok",
                details={},
            )

    async def duplicate_experiment(
        self,
        experiment_id: str,
        *,
        new_name: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        existing = await self.get_experiment(experiment_id)
        definition = ExperimentDefinitionModel.model_validate(existing["definition"])
        dup_def = definition.model_copy(update={"name": new_name or f"{definition.name} (copy)"})
        return await self.create_experiment(
            dup_def,
            change_note=f"Duplicated from {experiment_id} v{existing['version']}",
            actor=actor,
        )

    async def list_versions(self, experiment_id: str) -> list[dict[str, Any]]:
        async with self.db.read_session() as session:
            exp = await ExperimentRepository.get_experiment(session, experiment_id)
            if exp is None:
                raise NotFoundError("experiment", experiment_id)
            vers = await ExperimentRepository.list_versions(session, experiment_id)
        return [
            {
                "experiment_id": v.experiment_id,
                "version": v.version,
                "sha256": v.sha256,
                "change_note": v.change_note,
                "definition": v.definition,
                "created_at": v.created_at,
            }
            for v in vers
        ]

    async def get_version(self, experiment_id: str, version: int) -> dict[str, Any]:
        async with self.db.read_session() as session:
            v = await ExperimentRepository.get_version(session, experiment_id, version)
            if v is None:
                raise NotFoundError("experiment_version", f"{experiment_id}:v{version}")
        return {
            "experiment_id": v.experiment_id,
            "version": v.version,
            "sha256": v.sha256,
            "change_note": v.change_note,
            "definition": v.definition,
            "created_at": v.created_at,
        }

    async def export_experiment(
        self, experiment_id: str, *, fmt: Literal["json", "yaml"] = "yaml"
    ) -> tuple[str, str]:
        exp = await self.get_experiment(experiment_id)
        doc = {
            "onyx_schema": "onyx.experiment.v1",
            "id": exp["id"],
            "version": exp["version"],
            "definition_sha256": exp["definition_sha256"],
            "definition": exp["definition"],
        }
        if fmt == "json":
            return json.dumps(doc, indent=2, sort_keys=True), "application/json"
        return yaml.safe_dump(doc, sort_keys=False, allow_unicode=True), "application/x-yaml"

    async def import_experiment(
        self,
        *,
        content: str,
        fmt: Literal["json", "yaml"] = "yaml",
        topology_id_override: str | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        try:
            raw = json.loads(content) if fmt == "json" else yaml.safe_load(content)
        except Exception as exc:
            raise OnyxError(
                "INVALID_IMPORT_DOCUMENT", f"Failed to parse {fmt}: {exc}", http_status=422
            ) from exc
        if not isinstance(raw, dict):
            raise OnyxError(
                "INVALID_IMPORT_DOCUMENT", "Imported document must be a JSON/YAML object.", http_status=422
            )
        raw_def = raw.get("definition")
        def_payload: dict[str, Any] = dict(raw_def) if isinstance(raw_def, dict) else dict(raw)
        if topology_id_override:
            def_payload["topology_id"] = topology_id_override
        definition = ExperimentDefinitionModel.model_validate(def_payload)
        return await self.create_experiment(definition, change_note="Imported definition", actor=actor)

    # --- Validation ---

    async def validate_experiment(
        self, experiment_id: str, *, actor: str = "operator"
    ) -> ExperimentValidationReport:
        exp = await self.get_experiment(experiment_id)
        definition = ExperimentDefinitionModel.model_validate(exp["definition"])
        issues: list[ValidationIssueModel] = []
        caps = inspect_capabilities(self.settings)

        topo: TopologyModel | None = None
        async with self.db.read_session() as session:
            topo_rec = await TopologyRepository.get_record(session, definition.topology_id)
            if topo_rec is None:
                issues.append(
                    ValidationIssueModel(
                        level="error",
                        code="TOPOLOGY_NOT_FOUND",
                        message=f"Topology '{definition.topology_id}' does not exist.",
                        path="topology_id",
                    )
                )
            else:
                rev_rec = await TopologyRepository.get_revision(
                    session,
                    definition.topology_id,
                    definition.topology_revision,
                )
                if rev_rec is None:
                    issues.append(
                        ValidationIssueModel(
                            level="error",
                            code="TOPOLOGY_REVISION_NOT_FOUND",
                            message=f"Topology revision v{definition.topology_revision} does not exist.",
                            path="topology_revision",
                        )
                    )
                else:
                    topo = self._topology_from_revision(topo_rec, rev_rec.document, rev_rec.revision)

            if definition.adversary_profile_id:
                adv = await AdversaryProfileRepository.get(session, definition.adversary_profile_id)
                if adv is None:
                    issues.append(
                        ValidationIssueModel(
                            level="error",
                            code="ADVERSARY_PROFILE_NOT_FOUND",
                            message=f"Adversary profile '{definition.adversary_profile_id}' does not exist.",
                            path="adversary_profile_id",
                        )
                    )

        if topo is not None:
            if topo.tor_backend != definition.infrastructure.tor_backend:
                issues.append(
                    ValidationIssueModel(
                        level="warning",
                        code="BACKEND_MISMATCH",
                        message=(
                            f"Experiment requests '{definition.infrastructure.tor_backend}' backend "
                            f"but topology '{topo.name}' is configured as '{topo.tor_backend}'. "
                            "Topology backend will be used during deployment."
                        ),
                        path="infrastructure.tor_backend",
                    )
                )

            effective_backend = topo.tor_backend
            if effective_backend == "namespaced" and not caps.features["namespaced_tor"].available:
                ns_reason = caps.features["namespaced_tor"].reason
                issues.append(
                    ValidationIssueModel(
                        level="warning",
                        code="NAMESPACED_CAPABILITY_UNAVAILABLE",
                        message=f"Namespaced backend unavailable on this host: {ns_reason}",
                        path="infrastructure.tor_backend",
                    )
                )

            for idx, phase in enumerate(definition.phases):
                if phase.conditions and effective_backend != "namespaced":
                    issues.append(
                        ValidationIssueModel(
                            level="error",
                            code="EMULATION_REQUIRES_NAMESPACED",
                            message=(
                                f"Phase '{phase.name}' declares link conditions "
                                "which require the namespaced backend."
                            ),
                            path=f"phases[{idx}].conditions",
                        )
                    )
                if phase.captures and effective_backend != "namespaced":
                    issues.append(
                        ValidationIssueModel(
                            level="error",
                            code="CAPTURE_REQUIRES_NAMESPACED",
                            message=(
                                f"Phase '{phase.name}' declares live captures "
                                "which require the namespaced backend."
                            ),
                            path=f"phases[{idx}].captures",
                        )
                    )
                if phase.conditions:
                    for selector in phase.conditions:
                        matched_links = self._resolve_links(topo, selector)
                        if not matched_links:
                            issues.append(
                                ValidationIssueModel(
                                    level="error",
                                    code="LINK_SELECTOR_EMPTY",
                                    message=(
                                        f"Phase '{phase.name}' link selector "
                                        f"'{selector}' matched 0 deployed links."
                                    ),
                                    path=f"phases[{idx}].conditions.{selector}",
                                )
                            )

        if definition.catalogue_ref:
            try:
                tpl = get_catalogue_scenario(definition.catalogue_ref)
                readiness = evaluate_template_readiness(tpl, caps)
                if not readiness["ready"]:
                    for reason in readiness["reasons"]:
                        issues.append(
                            ValidationIssueModel(
                                level="warning",
                                code="CATALOGUE_PREREQUISITE_MISSING",
                                message=reason,
                                path="catalogue_ref",
                            )
                        )
            except OnyxError:
                pass

        err_count = sum(1 for i in issues if i.level == "error")
        warn_count = sum(1 for i in issues if i.level == "warning")
        valid = err_count == 0
        report = ExperimentValidationReport(
            experiment_id=experiment_id,
            version=exp["version"],
            valid=valid,
            error_count=err_count,
            warning_count=warn_count,
            issues=issues,
            checked_at=datetime.now(UTC),
        )

        async with self.db.write_session() as session:
            if valid:
                await ExperimentRepository.set_experiment_status(session, experiment_id, "validated")
            envelope = await self.bus.stage_in_tx(
                session,
                event_type="experiment.validated",
                payload=report.model_dump(mode="json"),
                source="experiments.engine",
                mode=Mode.REAL,
                severity=EventSeverity.INFO if valid else EventSeverity.WARNING,
                topology_id=definition.topology_id,
                experiment_id=experiment_id,
            )
        self.bus.fanout(envelope)
        _ = actor
        return report

    # --- Node / Link selector helpers ---

    @staticmethod
    def _resolve_links(topology: TopologyModel, selector: str) -> list[str]:
        non_logical = [lnk for lnk in topology.links if lnk.kind != "logical"]
        if selector == "all_wan":
            return [lnk.id for lnk in non_logical]
        if selector == "first_wan":
            return [non_logical[0].id] if non_logical else []
        if selector == "client_links":
            client_ids = {n.id for n in topology.nodes if n.kind == NodeKind.TOR_CLIENT}
            matched = [lnk.id for lnk in non_logical if lnk.a in client_ids or lnk.b in client_ids]
            return matched or ([non_logical[0].id] if non_logical else [])
        direct = [lnk.id for lnk in non_logical if lnk.id == selector]
        return direct

    @staticmethod
    def _resolve_node_ids(topology: TopologyModel, refs: list[str]) -> list[str]:
        resolved: list[str] = []
        by_id = {n.id: n.id for n in topology.nodes}
        by_name = {n.name: n.id for n in topology.nodes}
        clients = [n.id for n in topology.nodes if n.kind == NodeKind.TOR_CLIENT]
        guards = [n.id for n in topology.nodes if n.kind == NodeKind.GUARD]
        middles = [n.id for n in topology.nodes if n.kind == NodeKind.MIDDLE]
        exits = [n.id for n in topology.nodes if n.kind == NodeKind.EXIT]
        servers = [n.id for n in topology.nodes if n.kind == NodeKind.SERVER]
        onions = [n.id for n in topology.nodes if n.kind == NodeKind.ONION_SERVICE]

        for ref in refs:
            if ref in by_id:
                resolved.append(by_id[ref])
            elif ref in by_name:
                resolved.append(by_name[ref])
            elif ref == "all_clients":
                resolved.extend(clients)
            elif ref == "first_client" and clients:
                resolved.append(clients[0])
            elif ref == "first_guard" and guards:
                resolved.append(guards[0])
            elif ref == "first_middle" and middles:
                resolved.append(middles[0])
            elif ref == "first_exit" and exits:
                resolved.append(exits[0])
            elif ref == "first_server" and servers:
                resolved.append(servers[0])
            elif ref == "first_onion" and onions:
                resolved.append(onions[0])
        # Deduplicate while preserving order
        seen: set[str] = set()
        out: list[str] = []
        for nid in resolved:
            if nid not in seen:
                seen.add(nid)
                out.append(nid)
        return out

    # --- Runs & Execution ---

    async def start_runs(
        self,
        experiment_id: str,
        *,
        repetitions: int | None = None,
        seed: int | None = None,
        scheduled_for: datetime | None = None,
        reuse_deployment_id: str | None = None,
        parent_run_id: str | None = None,
        experiment_version: int | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        async with self.db.read_session() as session:
            exp = await ExperimentRepository.get_experiment(session, experiment_id)
            if exp is None:
                raise NotFoundError("experiment", experiment_id)
            target_ver = experiment_version or exp.version
            ver_rec = await ExperimentRepository.get_version(session, experiment_id, target_ver)
            if ver_rec is None:
                raise NotFoundError("experiment_version", f"{experiment_id}:v{target_ver}")
            definition = ExperimentDefinitionModel.model_validate(ver_rec.definition)

        total_reps = repetitions if repetitions is not None else definition.repetitions
        base_seed = seed if seed is not None else definition.seed
        batch_id = generate_prefixed_id("rbatch")
        env_snap = self.collect_environment_snapshot()
        if reuse_deployment_id:
            env_snap["reuse_deployment_id"] = reuse_deployment_id

        created_runs: list[RunRecord] = []
        async with self.db.write_session() as session:
            for rep in range(1, total_reps + 1):
                rep_seed = derive_repetition_seed(base_seed, rep)
                run_rec = await ExperimentRepository.create_run(
                    session,
                    experiment_id=experiment_id,
                    experiment_version=target_ver,
                    batch_id=batch_id,
                    parent_run_id=parent_run_id,
                    repetition=rep,
                    total_repetitions=total_reps,
                    seed=rep_seed,
                    environment=env_snap,
                    scheduled_for=scheduled_for,
                )
                created_runs.append(run_rec)
            await AuditRepository.record(
                session,
                actor=actor,
                action="experiment.start_runs",
                target=experiment_id,
                outcome="ok",
                details={
                    "batch_id": batch_id,
                    "experiment_version": target_ver,
                    "repetitions": total_reps,
                    "base_seed": base_seed,
                    "run_ids": [r.id for r in created_runs],
                },
            )

        for r in created_runs:
            self.scheduler.enqueue(
                ScheduledRunItem(
                    run_id=r.id,
                    experiment_id=experiment_id,
                    scheduled_for=scheduled_for,
                    enqueued_at=datetime.now(UTC),
                    executor=self._execute_run,
                )
            )

        return {
            "batch_id": batch_id,
            "experiment_id": experiment_id,
            "experiment_version": target_ver,
            "runs": [self._serialize_run(r) for r in created_runs],
            "scheduler": self.scheduler.status_snapshot(),
        }

    async def rerun_run(
        self,
        run_id: str,
        *,
        repetitions: int = 1,
        scheduled_for: datetime | None = None,
        actor: str = "operator",
    ) -> dict[str, Any]:
        """Re-execute a stored run using its exact immutable experiment version and stored seed."""
        async with self.db.read_session() as session:
            orig = await ExperimentRepository.get_run(session, run_id)
            if orig is None:
                raise NotFoundError("run", run_id)
        return await self.start_runs(
            orig.experiment_id,
            repetitions=repetitions,
            seed=orig.seed,
            scheduled_for=scheduled_for,
            parent_run_id=orig.id,
            experiment_version=orig.experiment_version,
            actor=actor,
        )

    async def stop_run(self, run_id: str, *, actor: str = "operator") -> dict[str, Any]:
        async with self.db.read_session() as session:
            run = await ExperimentRepository.get_run(session, run_id)
            if run is None:
                raise NotFoundError("run", run_id)

        was_queued_or_active = self.scheduler.request_stop(run_id)
        if run.status == RunStatus.QUEUED.value and was_queued_or_active:
            async with self.db.write_session() as session:
                run = await ExperimentRepository.update_run(
                    session,
                    run_id,
                    status=RunStatus.STOPPED.value,
                    cleanup_status=CleanupStatus.OK.value,
                    ended_at=datetime.now(UTC),
                )
                envelope = await self.bus.stage_in_tx(
                    session,
                    event_type="experiment.stopped",
                    payload={"run_id": run_id, "reason": "Stopped while queued", "actor": actor},
                    source="experiments.engine",
                    mode=Mode.REAL,
                    severity=EventSeverity.NOTICE,
                    experiment_id=run.experiment_id,
                    run_id=run_id,
                )
            self.bus.fanout(envelope)
        elif run.status in (RunStatus.PREFLIGHT.value, RunStatus.DEPLOYING.value, RunStatus.RUNNING.value):
            async with self.db.write_session() as session:
                run = await ExperimentRepository.update_run(
                    session,
                    run_id,
                    status=RunStatus.STOPPING.value,
                )
        return self._serialize_run(run)

    async def get_run(self, run_id: str) -> dict[str, Any]:
        async with self.db.read_session() as session:
            run = await ExperimentRepository.get_run(session, run_id)
            if run is None:
                raise NotFoundError("run", run_id)
        return self._serialize_run(run)

    async def list_runs(
        self,
        *,
        experiment_id: str | None = None,
        batch_id: str | None = None,
        status: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        async with self.db.read_session() as session:
            rows = await ExperimentRepository.list_runs(
                session,
                experiment_id=experiment_id,
                batch_id=batch_id,
                status=status,
                limit=limit,
            )
        return [self._serialize_run(r) for r in rows]

    async def get_run_measurements(
        self,
        run_id: str,
        *,
        metric: str | None = None,
        limit: int = 5000,
    ) -> list[dict[str, Any]]:
        async with self.db.read_session() as session:
            run = await ExperimentRepository.get_run(session, run_id)
            if run is None:
                raise NotFoundError("run", run_id)
            rows = await MeasurementRepository.list_measurements(
                session,
                run_id=run_id,
                metric=metric,
                limit=limit,
            )
        return [
            {
                "id": r.id,
                "deployment_id": r.deployment_id,
                "run_id": r.run_id,
                "phase": r.phase,
                "metric": r.metric,
                "value": float(r.value),
                "unit": r.unit,
                "ts": r.ts,
                "mono_ns": r.mono_ns,
                "subject": r.subject,
                "mode": r.mode,
                "conditions_emulated": r.conditions_emulated,
                "source": r.source,
                "method": r.method,
            }
            for r in rows
        ]

    async def get_run_events(self, run_id: str, *, limit: int = 2000) -> list[dict[str, Any]]:
        async with self.db.read_session() as session:
            run = await ExperimentRepository.get_run(session, run_id)
            if run is None:
                raise NotFoundError("run", run_id)
            events = await EventRepository.list_events(session, run_id=run_id, limit=limit)
        return [e.model_dump(mode="json") for e in events]

    async def get_run_playback(self, run_id: str) -> dict[str, Any]:
        async with self.db.read_session() as session:
            run = await ExperimentRepository.get_run(session, run_id)
            if run is None:
                raise NotFoundError("run", run_id)
            exp = await ExperimentRepository.get_experiment(session, run.experiment_id)
            ver = await ExperimentRepository.get_version(session, run.experiment_id, run.experiment_version)
            topo_doc: dict[str, Any] | None = None
            if ver is not None:
                defn = ExperimentDefinitionModel.model_validate(ver.definition)
                rev_rec = await TopologyRepository.get_revision(
                    session, defn.topology_id, defn.topology_revision
                )
                if rev_rec is not None:
                    topo_doc = rev_rec.document
            events = await EventRepository.list_events(session, run_id=run_id, limit=5000)
            measurements = await MeasurementRepository.list_measurements(session, run_id=run_id, limit=5000)

        return build_run_playback(
            run=run,
            experiment_name=exp.name if exp is not None else run.experiment_id,
            topology_document=topo_doc,
            events=events,
            measurements=measurements,
        )

    # --- Internal run orchestrator ---

    async def _publish_run_event(
        self,
        *,
        event_type: str,
        payload: dict[str, Any],
        experiment_id: str,
        run_id: str,
        topology_id: str | None = None,
        phase: str | None = None,
        mode: Mode = Mode.REAL,
        severity: EventSeverity = EventSeverity.INFO,
    ) -> int:
        env = await self.bus.publish(
            event_type=event_type,
            payload=payload,
            source="experiments.engine",
            mode=mode,
            severity=severity,
            topology_id=topology_id,
            experiment_id=experiment_id,
            run_id=run_id,
            phase=phase,
        )
        return env.seq

    async def _wait_for_deployment_ready(
        self,
        deployment_id: str,
        cancel_ev: asyncio.Event,
    ) -> LiveDeploymentState:
        timeout_s = float(self.settings.tor_bootstrap_timeout_s)
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if cancel_ev.is_set():
                raise asyncio.CancelledError("Run stopped during deployment bootstrap")
            state = self.tor_manager.get_active(deployment_id)
            if state is None:
                async with self.db.read_session() as session:
                    rec = await DeploymentRepository.get_deployment(session, deployment_id)
                    err = rec.error if rec else "Deployment disappeared"
                raise OnyxError(
                    "DEPLOYMENT_FAILED", f"Deployment failed during bootstrap: {err}", http_status=500
                )

            dep_view = await self.tor_manager.serialize_deployment(deployment_id)
            if dep_view.get("status") == "failed":
                raise OnyxError(
                    "DEPLOYMENT_FAILED",
                    f"Deployment failed: {dep_view.get('error')}",
                    http_status=500,
                )
            if (
                dep_view.get("status") == "running"
                and dep_view.get("consensus_ready")
                and int(dep_view.get("bootstrap_progress_pct", 0)) >= 100
                and int(dep_view.get("active_circuit_count", 0)) >= 1
            ):
                return state
            await asyncio.sleep(1.0)
        raise OnyxError(
            "TOR_BOOTSTRAP_TIMEOUT",
            f"Deployment '{deployment_id}' did not reach 100% bootstrap within {timeout_s:.0f}s.",
            http_status=504,
        )

    async def _execute_run(self, run_id: str, cancel_ev: asyncio.Event) -> None:
        async with self.db.read_session() as session:
            run = await ExperimentRepository.get_run(session, run_id)
            if run is None:
                return
            ver_rec = await ExperimentRepository.get_version(
                session, run.experiment_id, run.experiment_version
            )
            if ver_rec is None:
                return
            definition = ExperimentDefinitionModel.model_validate(ver_rec.definition)
            topo_rec = await TopologyRepository.get_record(session, definition.topology_id)
            rev_rec = await TopologyRepository.get_revision(
                session, definition.topology_id, definition.topology_revision
            )
            if topo_rec is None or rev_rec is None:
                await self._fail_run(run, "Topology revision missing", cleanup_status=CleanupStatus.OK)
                return
            topology = self._topology_from_revision(topo_rec, rev_rec.document, rev_rec.revision)

        started_at = datetime.now(UTC)
        artifacts: dict[str, Any] = {
            "torrc_hashes": {},
            "capture_ids": [],
            "analysis_result_ids": [],
            "attack_ids": [],
            "defence_ids": [],
            "host_load_samples": [],
            "warnings": [],
        }
        phase_windows: list[dict[str, Any]] = []
        deployment_id: str | None = None
        owns_deployment = False
        stopped_by_user = False

        try:
            # 1. PREFLIGHT
            async with self.db.write_session() as session:
                await ExperimentRepository.update_run(
                    session,
                    run_id,
                    status=RunStatus.PREFLIGHT.value,
                    started_at=started_at,
                )

            target_profile = ResourceProfile(definition.resource_profile)
            # Only require labd self-test when topology is namespaced
            preflight = await run_preflight_checks(
                topology=topology,
                settings=self.settings,
                profile=self.sampler.active_profile,
                labd_client=self.labd_client,
                run_labd_self_test=False,
            )
            preflight_dict = preflight.model_dump(mode="json")

            async with self.db.write_session() as session:
                await ExperimentRepository.update_run(session, run_id, preflight=preflight_dict)

            if not preflight.passed:
                await self._publish_run_event(
                    event_type="experiment.refused",
                    payload={"run_id": run_id, "preflight": preflight_dict},
                    experiment_id=run.experiment_id,
                    run_id=run_id,
                    topology_id=topology.id,
                    severity=EventSeverity.WARNING,
                )
                async with self.db.write_session() as session:
                    await ExperimentRepository.update_run(
                        session,
                        run_id,
                        status=RunStatus.REFUSED.value,
                        cleanup_status=CleanupStatus.OK.value,
                        error="Mandatory preflight check failed.",
                        ended_at=datetime.now(UTC),
                    )
                return

            await self._publish_run_event(
                event_type="experiment.preflight_passed",
                payload={
                    "run_id": run_id,
                    "isolation_level": preflight.isolation_level,
                    "tor_backend": preflight.tor_backend,
                    "requested_profile": target_profile.value,
                },
                experiment_id=run.experiment_id,
                run_id=run_id,
                topology_id=topology.id,
            )

            # 2. DEPLOYING
            if cancel_ev.is_set():
                raise asyncio.CancelledError("Stopped before deploy")

            async with self.db.write_session() as session:
                await ExperimentRepository.update_run(
                    session,
                    run_id,
                    status=RunStatus.DEPLOYING.value,
                    current_phase="deploying",
                )

            reuse_id = (
                run.environment.get("reuse_deployment_id") or definition.infrastructure.reuse_deployment_id
            )
            deploy_t0 = time.monotonic()
            state: LiveDeploymentState | None = None
            if isinstance(reuse_id, str) and reuse_id:
                existing_state = self.tor_manager.get_active(reuse_id)
                if existing_state is not None:
                    state = existing_state
                    deployment_id = existing_state.deployment_id
                    owns_deployment = False

            if state is None:
                dep_info = await self.tor_manager.deploy_topology(
                    topology_id=definition.topology_id,
                    revision=definition.topology_revision,
                    actor=f"experiment:{run.experiment_id}",
                )
                deployment_id = str(dep_info["id"])
                owns_deployment = True
                async with self.db.write_session() as session:
                    await ExperimentRepository.update_run(session, run_id, deployment_id=deployment_id)
                state = await self._wait_for_deployment_ready(deployment_id, cancel_ev)
            else:
                async with self.db.write_session() as session:
                    await ExperimentRepository.update_run(session, run_id, deployment_id=deployment_id)

            bootstrap_ms = round((time.monotonic() - deploy_t0) * 1000.0, 2)
            # Record torrc SHA-256 hashes (secrets redacted)
            torrc_hashes: dict[str, str] = {}
            for nid in state.plans:
                try:
                    tinfo = self.tor_manager.get_node_torrc(nid, deployment_id=deployment_id)
                    redacted = str(tinfo.get("torrc_redacted", ""))
                    torrc_hashes[str(tinfo.get("node_name") or nid)] = hashlib.sha256(
                        redacted.encode("utf-8")
                    ).hexdigest()
                except Exception as exc:
                    logger.debug("torrc_hash_skipped", node_id=nid, error=str(exc))
            artifacts["torrc_hashes"] = torrc_hashes

            async with self.db.write_session() as session:
                await MeasurementRepository.record(
                    session,
                    writer=REAL_INFRA_WRITER,
                    metric="bootstrap_ms",
                    value=bootstrap_ms,
                    unit="ms",
                    mode=Mode.REAL,
                    source="experiments.engine:deploy",
                    method="tor_deployment_bootstrap",
                    conditions_emulated=False,
                    deployment_id=deployment_id,
                    run_id=run_id,
                    phase="deploying",
                    subject={"deployment_id": deployment_id},
                )

            # 3. RUNNING PHASES
            async with self.db.write_session() as session:
                await ExperimentRepository.update_run(
                    session,
                    run_id,
                    status=RunStatus.RUNNING.value,
                )
            await self._publish_run_event(
                event_type="experiment.run_started",
                payload={
                    "run_id": run_id,
                    "experiment_id": run.experiment_id,
                    "experiment_version": run.experiment_version,
                    "repetition": run.repetition,
                    "seed": run.seed,
                    "deployment_id": deployment_id,
                    "phase_count": len(definition.phases),
                },
                experiment_id=run.experiment_id,
                run_id=run_id,
                topology_id=topology.id,
            )

            for phase in definition.phases:
                if cancel_ev.is_set():
                    stopped_by_user = True
                    break
                pw = await self._execute_phase(
                    run=run,
                    definition=definition,
                    topology=topology,
                    state=state,
                    phase=phase,
                    artifacts=artifacts,
                    cancel_ev=cancel_ev,
                )
                phase_windows.append(pw)
                async with self.db.write_session() as session:
                    await ExperimentRepository.update_run(
                        session,
                        run_id,
                        phase_windows=list(phase_windows),
                        artifacts=dict(artifacts),
                    )
                if cancel_ev.is_set():
                    stopped_by_user = True
                    break

            # 4. POST-PHASE ANALYSES
            if not stopped_by_user and definition.analyses:
                await self._run_post_analyses(
                    run=run,
                    definition=definition,
                    deployment_id=deployment_id,
                    artifacts=artifacts,
                )

            # 5. STOPPING & CLEANING UP (SECURITY_MODEL.md §8)
            async with self.db.write_session() as session:
                await ExperimentRepository.update_run(
                    session,
                    run_id,
                    status=RunStatus.CLEANING_UP.value,
                    current_phase="cleaning_up",
                )

            cleanup_status = await self._cleanup_run_resources(
                deployment_id=deployment_id,
                owns_deployment=owns_deployment and definition.infrastructure.auto_cleanup,
                artifacts=artifacts,
            )

            # Build run summary from persisted real measurements
            summary = await self._summarize_run(run_id, phase_windows, artifacts)

            final_status: RunStatus
            if stopped_by_user:
                final_status = RunStatus.STOPPED
            elif cleanup_status != CleanupStatus.OK:
                final_status = RunStatus.COMPLETED_WITH_CLEANUP_ERRORS
            else:
                final_status = RunStatus.COMPLETED

            async with self.db.write_session() as session:
                await ExperimentRepository.update_run(
                    session,
                    run_id,
                    status=final_status.value,
                    current_phase=None,
                    phase_windows=phase_windows,
                    artifacts=artifacts,
                    summary=summary,
                    cleanup_status=cleanup_status.value,
                    ended_at=datetime.now(UTC),
                )

            await self._publish_run_event(
                event_type="experiment.stopped" if stopped_by_user else "experiment.run_completed",
                payload={
                    "run_id": run_id,
                    "status": final_status.value,
                    "cleanup_status": cleanup_status.value,
                    "measurement_count": summary.get("measurement_count", 0),
                },
                experiment_id=run.experiment_id,
                run_id=run_id,
                topology_id=topology.id,
            )

        except asyncio.CancelledError:
            cleanup_status = await self._cleanup_run_resources(
                deployment_id=deployment_id,
                owns_deployment=owns_deployment and definition.infrastructure.auto_cleanup,
                artifacts=artifacts,
            )
            async with self.db.write_session() as session:
                await ExperimentRepository.update_run(
                    session,
                    run_id,
                    status=RunStatus.STOPPED.value,
                    current_phase=None,
                    phase_windows=phase_windows,
                    artifacts=artifacts,
                    cleanup_status=cleanup_status.value,
                    ended_at=datetime.now(UTC),
                )
            with contextlib.suppress(Exception):
                await self._publish_run_event(
                    event_type="experiment.stopped",
                    payload={"run_id": run_id, "cleanup_status": cleanup_status.value},
                    experiment_id=run.experiment_id,
                    run_id=run_id,
                    topology_id=topology.id,
                    severity=EventSeverity.NOTICE,
                )
        except Exception as exc:
            logger.exception("experiment_run_failed", run_id=run_id, error=str(exc))
            cleanup_status = await self._cleanup_run_resources(
                deployment_id=deployment_id,
                owns_deployment=owns_deployment and definition.infrastructure.auto_cleanup,
                artifacts=artifacts,
            )
            await self._fail_run(
                run,
                str(exc),
                cleanup_status=cleanup_status,
                phase_windows=phase_windows,
                artifacts=artifacts,
            )

    async def _fail_run(
        self,
        run: RunRecord,
        error: str,
        *,
        cleanup_status: CleanupStatus,
        phase_windows: list[dict[str, Any]] | None = None,
        artifacts: dict[str, Any] | None = None,
    ) -> None:
        fields: dict[str, Any] = {
            "status": RunStatus.FAILED.value,
            "current_phase": None,
            "cleanup_status": cleanup_status.value,
            "error": error,
            "ended_at": datetime.now(UTC),
        }
        if phase_windows is not None:
            fields["phase_windows"] = phase_windows
        if artifacts is not None:
            fields["artifacts"] = artifacts
        async with self.db.write_session() as session:
            await ExperimentRepository.update_run(session, run.id, **fields)
        with contextlib.suppress(Exception):
            await self._publish_run_event(
                event_type="experiment.run_failed",
                payload={"run_id": run.id, "error": error, "cleanup_status": cleanup_status.value},
                experiment_id=run.experiment_id,
                run_id=run.id,
                severity=EventSeverity.ERROR,
            )

    async def _execute_phase(
        self,
        *,
        run: RunRecord,
        definition: ExperimentDefinitionModel,
        topology: TopologyModel,
        state: LiveDeploymentState,
        phase: PhaseSpec,
        artifacts: dict[str, Any],
        cancel_ev: asyncio.Event,
    ) -> dict[str, Any]:
        dep_id = state.deployment_id
        async with self.db.write_session() as session:
            await ExperimentRepository.update_run(session, run.id, current_phase=phase.name)

        phase_started_at = datetime.now(UTC)
        phase_mono_start = time.monotonic_ns()
        phase_t0 = time.monotonic()
        start_seq = await self._publish_run_event(
            event_type="experiment.phase_started",
            payload={
                "run_id": run.id,
                "phase": phase.name,
                "duration_s": phase.duration_s,
                "warmup_s": phase.warmup_s,
                "conditions_count": len(phase.conditions),
            },
            experiment_id=run.experiment_id,
            run_id=run.id,
            topology_id=topology.id,
            phase=phase.name,
        )

        applied_links: list[str] = []
        started_capture_ids: list[str] = []
        started_attack_ids: list[str] = []
        started_defence_ids: list[str] = []
        created_partition_ids: list[str] = []
        failed_node_ids: list[str] = []
        phase_warnings: list[str] = []

        try:
            # 1. Apply phase link conditions
            client_node_ids = {n.id for n in topology.nodes if n.kind == NodeKind.TOR_CLIENT}
            for selector, cond in phase.conditions.items():
                is_uplink_sel = selector in ("client_links", "all_wan")
                scope_val: Literal["link", "uplink"] = "uplink" if is_uplink_sel else "link"
                for link_id in self._resolve_links(topology, selector):
                    eff_cond = cond
                    if selector == "client_links" and cond.direction == "both":
                        lnk_obj = next((lnk for lnk in topology.links if lnk.id == link_id), None)
                        if lnk_obj is not None:
                            if lnk_obj.a in client_node_ids and lnk_obj.b not in client_node_ids:
                                eff_cond = cond.model_copy(update={"direction": "a_to_b"})
                            elif lnk_obj.b in client_node_ids and lnk_obj.a not in client_node_ids:
                                eff_cond = cond.model_copy(update={"direction": "b_to_a"})
                    await self.emulation_service.apply_link_conditions(
                        link_id,
                        eff_cond,
                        deployment_id=dep_id,
                        scope=scope_val,
                        actor=f"experiment:{run.id}",
                    )
                    applied_links.append(link_id)

            # 2. Start phase captures
            for cap_spec in phase.captures:
                target_nodes = self._resolve_node_ids(topology, cap_spec.nodes)
                for nid in target_nodes:
                    cap_res = await self.capture_service.start_capture(
                        node_id=nid,
                        vantage=cap_spec.vantage,
                        deployment_id=dep_id,
                        run_id=run.id,
                        phase=phase.name,
                        bpf_filter=cap_spec.bpf_filter,
                        snaplen=cap_spec.snaplen,
                        actor=f"experiment:{run.id}",
                    )
                    cid = str(cap_res["id"])
                    started_capture_ids.append(cid)
                    artifacts["capture_ids"].append(cid)

            # 3. Activate phase defence
            if phase.defence is not None:
                def_targets = self._resolve_node_ids(topology, phase.defence.target_nodes)
                kind_alias_map: dict[str, str] = {
                    "network_isolation": "node_isolation",
                    "authority_rejection": "node_isolation",
                    "onyx_cover_traffic": "cover_traffic",
                    "uplink_shaping": "traffic_shaping",
                    "dos_mitigation": "dos_defense",
                }
                mapped_kind = cast(
                    Literal[
                        "node_isolation",
                        "tor_padding",
                        "cover_traffic",
                        "traffic_shaping",
                        "dos_defense",
                    ],
                    kind_alias_map.get(phase.defence.kind, phase.defence.kind),
                )
                def_res = await self.defence_service.activate_defence(
                    kind=mapped_kind,
                    deployment_id=dep_id,
                    target_node_ids=def_targets,
                    config=phase.defence.config,
                    hypothesis=phase.defence.hypothesis or None,
                    run_id=run.id,
                    phase=phase.name,
                    actor=f"experiment:{run.id}",
                )
                did = str(def_res["id"])
                started_defence_ids.append(did)
                artifacts["defence_ids"].append(did)

            # 4. Start phase attack
            if phase.attack is not None:
                if phase.attack.scenario_id == "S21":
                    sybil_req = SybilMonteCarloRequest.model_validate(
                        {**phase.attack.config, "seed": run.seed}
                    )
                    sybil_res = await self.attack_service.run_sybil_model(
                        sybil_req,
                        actor=f"experiment:{run.id}",
                    )
                    artifacts["attack_ids"].append(str(sybil_res.get("id", "sybil_model")))
                else:
                    atk_targets = self._resolve_node_ids(topology, phase.attack.target_nodes)
                    atk_res = await self.attack_service.start_attack(
                        scenario_id=phase.attack.scenario_id,
                        deployment_id=dep_id,
                        adversary_profile_id=definition.adversary_profile_id,
                        target_node_ids=atk_targets,
                        config=phase.attack.config,
                        run_id=run.id,
                        phase=phase.name,
                        actor=f"experiment:{run.id}",
                    )
                    aid = str(atk_res["id"])
                    started_attack_ids.append(aid)
                    artifacts["attack_ids"].append(aid)

            # 5. Warm-up window
            if phase.warmup_s > 0:
                await self._sleep_interruptible(float(phase.warmup_s), cancel_ev)

            # 6. Execute phase faults (with timed heal & recovery measurement)
            for fault in phase.faults:
                if cancel_ev.is_set():
                    break
                if fault.kind == "partition":
                    set_a = self._resolve_node_ids(topology, fault.set_a)
                    set_b = self._resolve_node_ids(topology, fault.set_b)
                    if set_a and set_b:
                        part_res = await self.emulation_service.create_partition(
                            set_a=set_a,
                            set_b=set_b,
                            deployment_id=dep_id,
                            actor=f"experiment:{run.id}",
                        )
                        pid = str(part_res["id"])
                        created_partition_ids.append(pid)
                        if fault.heal_after_s:
                            await self._sleep_interruptible(float(fault.heal_after_s), cancel_ev)
                            heal_t0 = time.monotonic()
                            await self.emulation_service.heal_partition(
                                pid,
                                deployment_id=dep_id,
                                actor=f"experiment:{run.id}",
                            )
                            created_partition_ids.remove(pid)
                            await self._measure_recovery_time(
                                state=state,
                                topology=topology,
                                run_id=run.id,
                                phase_name=phase.name,
                                heal_t0=heal_t0,
                                max_wait_s=max(3.0, phase.duration_s - (time.monotonic() - phase_t0)),
                            )
                elif fault.kind == "node_fail":
                    fail_targets = self._resolve_node_ids(topology, fault.target_nodes)
                    fail_method: Literal["link_down", "sigkill", "sigterm"] = (
                        "link_down" if fault.method == "interface_down" else "sigterm"
                    )
                    for nid in fail_targets:
                        await self.emulation_service.fail_node(
                            nid,
                            method=fail_method,
                            deployment_id=dep_id,
                            actor=f"experiment:{run.id}",
                        )
                        failed_node_ids.append(nid)
                    if fault.heal_after_s and failed_node_ids:
                        await self._sleep_interruptible(float(fault.heal_after_s), cancel_ev)
                        heal_t0 = time.monotonic()
                        for nid in list(failed_node_ids):
                            await self.emulation_service.recover_node(
                                nid,
                                deployment_id=dep_id,
                                actor=f"experiment:{run.id}",
                            )
                            failed_node_ids.remove(nid)
                        await self._measure_recovery_time(
                            state=state,
                            topology=topology,
                            run_id=run.id,
                            phase_name=phase.name,
                            heal_t0=heal_t0,
                            max_wait_s=max(3.0, phase.duration_s - (time.monotonic() - phase_t0)),
                        )

            # 7. Execute real phase traffic & active probes
            for tspec in phase.traffic:
                if cancel_ev.is_set():
                    break
                await self._execute_traffic_spec(
                    state=state,
                    topology=topology,
                    run_id=run.id,
                    phase_name=phase.name,
                    conditions_emulated=bool(applied_links or created_partition_ids),
                    tspec=tspec,
                    cancel_ev=cancel_ev,
                )

            # 8. Wait out remaining phase duration while sampling host CPU/RAM
            while not cancel_ev.is_set():
                elapsed = time.monotonic() - phase_t0
                cpu_pct = psutil.cpu_percent(interval=None)
                vm = psutil.virtual_memory()
                artifacts["host_load_samples"].append(
                    {
                        "ts": datetime.now(UTC).isoformat(),
                        "phase": phase.name,
                        "cpu_pct": round(cpu_pct, 2),
                        "ram_available_mib": int(vm.available // (1024**2)),
                    }
                )
                if cpu_pct > 80.0:
                    warn = (
                        f"Host CPU {cpu_pct:.1f}% > 80% during phase '{phase.name}' "
                        "(internal validity notice)."
                    )
                    if warn not in phase_warnings:
                        phase_warnings.append(warn)
                        artifacts["warnings"].append(warn)
                if elapsed >= float(phase.duration_s):
                    break
                await self._sleep_interruptible(min(1.0, float(phase.duration_s) - elapsed), cancel_ev)

        finally:
            # Clean up phase-scoped resources cleanly before next phase
            for cid in started_capture_ids:
                with contextlib.suppress(Exception):
                    await self.capture_service.stop_capture(cid, actor=f"experiment:{run.id}")
            for aid in started_attack_ids:
                with contextlib.suppress(Exception):
                    await self.attack_service.stop_attack(aid, actor=f"experiment:{run.id}")
            for did in started_defence_ids:
                with contextlib.suppress(Exception):
                    await self.defence_service.deactivate_defence(did, actor=f"experiment:{run.id}")
            for pid in created_partition_ids:
                with contextlib.suppress(Exception):
                    await self.emulation_service.heal_partition(
                        pid, deployment_id=dep_id, actor=f"experiment:{run.id}"
                    )
            for nid in failed_node_ids:
                with contextlib.suppress(Exception):
                    await self.emulation_service.recover_node(
                        nid, deployment_id=dep_id, actor=f"experiment:{run.id}"
                    )
            for lid in applied_links:
                with contextlib.suppress(Exception):
                    await self.emulation_service.clear_link_conditions(
                        lid, deployment_id=dep_id, actor=f"experiment:{run.id}"
                    )

        phase_ended_at = datetime.now(UTC)
        phase_mono_end = time.monotonic_ns()
        end_seq = await self._publish_run_event(
            event_type="experiment.phase_completed",
            payload={
                "run_id": run.id,
                "phase": phase.name,
                "start_seq": start_seq,
                "conditions_emulated": bool(applied_links),
                "warnings": phase_warnings,
            },
            experiment_id=run.experiment_id,
            run_id=run.id,
            topology_id=topology.id,
            phase=phase.name,
        )

        return {
            "name": phase.name,
            "started_at": phase_started_at.isoformat(),
            "ended_at": phase_ended_at.isoformat(),
            "mono_start_ns": phase_mono_start,
            "mono_end_ns": phase_mono_end,
            "start_seq": start_seq,
            "end_seq": end_seq,
            "warmup_s": phase.warmup_s,
            "conditions_emulated": bool(applied_links),
            "conditions_applied": {k: v.model_dump(mode="json") for k, v in phase.conditions.items()},
            "capture_ids": started_capture_ids,
            "attack_ids": started_attack_ids,
            "defence_ids": started_defence_ids,
            "warnings": phase_warnings,
        }

    async def _execute_traffic_spec(
        self,
        *,
        state: LiveDeploymentState,
        topology: TopologyModel,
        run_id: str,
        phase_name: str,
        conditions_emulated: bool,
        tspec: Any,
        cancel_ev: asyncio.Event,
    ) -> None:
        dep_id = state.deployment_id
        src_ids = self._resolve_node_ids(topology, [tspec.source_node or "first_client"])
        if not src_ids:
            return
        src_id = src_ids[0]
        dst_ids = self._resolve_node_ids(
            topology,
            [tspec.target_node or ("first_onion" if tspec.path == "onion_service" else "first_server")],
        )
        dst_id = dst_ids[0] if dst_ids else None

        if tspec.pattern == "circuit_build":
            # Measure real Tor circuits built on this deployment + trigger fresh circuits via newnym
            for i in range(tspec.probe_count):
                if cancel_ev.is_set():
                    break
                if i > 0:
                    with contextlib.suppress(Exception):
                        await self.tor_manager.send_newnym(
                            src_id, deployment_id=dep_id, actor=f"experiment:{run_id}"
                        )
                t0 = time.monotonic()
                try:
                    probe = await self.tor_manager.probe_socks(
                        client_node_id=src_id,
                        target_kind="server",
                        deployment_id=dep_id,
                        target_node_id=dst_id,
                    )
                    elapsed_ms = float(probe.get("elapsed_ms") or (time.monotonic() - t0) * 1000.0)
                    async with self.db.write_session() as session:
                        await MeasurementRepository.record(
                            session,
                            writer=REAL_INFRA_WRITER,
                            metric="ttfb_ms",
                            value=elapsed_ms,
                            unit="ms",
                            mode=Mode.REAL,
                            source="tor.socks:probe",
                            method="tor_socks_http_probe",
                            conditions_emulated=conditions_emulated,
                            deployment_id=dep_id,
                            run_id=run_id,
                            phase=phase_name,
                            subject={"deployment_id": dep_id, "node_id": src_id},
                        )
                except Exception as exc:
                    logger.debug("circuit_probe_socks_failed", run_id=run_id, error=str(exc))
                await self._sleep_interruptible(0.25, cancel_ev)

            # Record real observed circuit build times from Tor CIRC records
            circ_resp = await self.tor_manager.list_circuits(deployment_id=dep_id, controller_node_id=src_id)
            circuits = list(circ_resp.get("circuits") or [])
            async with self.db.write_session() as session:
                built_times = [
                    float(c["build_time_ms"])
                    for c in circuits
                    if isinstance(c, dict) and c.get("build_time_ms") is not None
                ]
                for bt in built_times[-max(tspec.probe_count, 10) :]:
                    await MeasurementRepository.record(
                        session,
                        writer=REAL_INFRA_WRITER,
                        metric="circ_build_ms",
                        value=bt,
                        unit="ms",
                        mode=Mode.REAL,
                        source="tor.control:CIRC",
                        method="tor_circ_lifecycle_timing",
                        conditions_emulated=conditions_emulated,
                        deployment_id=dep_id,
                        run_id=run_id,
                        phase=phase_name,
                        subject={"deployment_id": dep_id, "node_id": src_id},
                    )
                total_c = len(circuits)
                failed_c = sum(1 for c in circuits if isinstance(c, dict) and c.get("status") == "FAILED")
                if total_c > 0:
                    await MeasurementRepository.record(
                        session,
                        writer=REAL_INFRA_WRITER,
                        metric="circ_failure_rate_pct",
                        value=round(100.0 * failed_c / total_c, 3),
                        unit="%",
                        mode=Mode.REAL,
                        source="tor.control:CIRC",
                        method="circuit_failure_ratio",
                        conditions_emulated=conditions_emulated,
                        deployment_id=dep_id,
                        run_id=run_id,
                        phase=phase_name,
                        subject={"deployment_id": dep_id, "node_id": src_id},
                    )
            return

        if tspec.path == "onion_service":
            for _ in range(tspec.probe_count):
                if cancel_ev.is_set():
                    break
                with contextlib.suppress(Exception):
                    probe = await self.tor_manager.probe_socks(
                        client_node_id=src_id,
                        target_kind="onion",
                        deployment_id=dep_id,
                        target_node_id=dst_id,
                    )
                    if probe.get("ok") and probe.get("elapsed_ms") is not None:
                        async with self.db.write_session() as session:
                            await MeasurementRepository.record(
                                session,
                                writer=REAL_INFRA_WRITER,
                                metric="onion_ttfb_ms",
                                value=float(probe["elapsed_ms"]),
                                unit="ms",
                                mode=Mode.REAL,
                                source="tor.socks:onion_probe",
                                method="tor_v3_onion_http_probe",
                                conditions_emulated=conditions_emulated,
                                deployment_id=dep_id,
                                run_id=run_id,
                                phase=phase_name,
                                subject={"deployment_id": dep_id, "node_id": src_id},
                            )
                await self._sleep_interruptible(0.25, cancel_ev)
            return

        if tspec.path == "tor_socks":
            for _ in range(tspec.probe_count):
                if cancel_ev.is_set():
                    break
                with contextlib.suppress(Exception):
                    res = await self.traffic_service.run_probe(
                        probe_kind="tor_ttfb",
                        source_node_id=src_id,
                        target_node_id=dst_id,
                        deployment_id=dep_id,
                        run_id=run_id,
                        phase=phase_name,
                    )
                    probe_obj = res.get("result") or {}
                    if probe_obj.get("ttfb_ms") is not None:
                        async with self.db.write_session() as session:
                            await MeasurementRepository.record(
                                session,
                                writer=REAL_INFRA_WRITER,
                                metric="ttfb_ms",
                                value=float(probe_obj["ttfb_ms"]),
                                unit="ms",
                                mode=Mode.REAL,
                                source="probe:tor_ttfb",
                                method="tor_socks_ttfb",
                                conditions_emulated=conditions_emulated,
                                deployment_id=dep_id,
                                run_id=run_id,
                                phase=phase_name,
                                subject={"deployment_id": dep_id, "node_id": src_id},
                            )
                await self._sleep_interruptible(0.2, cancel_ev)
            return

        # Direct path probes (tcp_rtt / udp_seq / http_download)
        if tspec.pattern == "bulk":
            for _ in range(tspec.probe_count):
                if cancel_ev.is_set():
                    break
                with contextlib.suppress(Exception):
                    await self.traffic_service.run_probe(
                        probe_kind="http_download",
                        source_node_id=src_id,
                        target_node_id=dst_id,
                        download_bytes=tspec.payload_bytes,
                        deployment_id=dep_id,
                        run_id=run_id,
                        phase=phase_name,
                    )
        elif tspec.transport == "udp":
            with contextlib.suppress(Exception):
                await self.traffic_service.run_probe(
                    probe_kind="udp_seq",
                    source_node_id=src_id,
                    target_node_id=dst_id,
                    count=max(20, tspec.probe_count * 10),
                    deployment_id=dep_id,
                    run_id=run_id,
                    phase=phase_name,
                )
        else:
            # Execute individual TCP RTT probes so each sample is persisted cleanly with run_id & phase
            with contextlib.suppress(Exception):
                res = await self.traffic_service.run_probe(
                    probe_kind="tcp_rtt",
                    source_node_id=src_id,
                    target_node_id=dst_id,
                    count=max(5, tspec.probe_count),
                    deployment_id=dep_id,
                    run_id=run_id,
                    phase=phase_name,
                )
                samples = (res.get("result") or {}).get("samples_ms") or []
                if isinstance(samples, list) and len(samples) > 1:
                    async with self.db.write_session() as session:
                        for s_val in samples:
                            await MeasurementRepository.record(
                                session,
                                writer=REAL_INFRA_WRITER,
                                metric="rtt_ms",
                                value=float(s_val),
                                unit="ms",
                                mode=Mode.REAL,
                                source="probe:tcp_rtt",
                                method="tcp_connect_rtt_sample",
                                conditions_emulated=conditions_emulated,
                                deployment_id=dep_id,
                                run_id=run_id,
                                phase=phase_name,
                                subject={
                                    "deployment_id": dep_id,
                                    "node_id": src_id,
                                    "target_node_id": dst_id,
                                },
                            )

    async def _measure_recovery_time(
        self,
        *,
        state: LiveDeploymentState,
        topology: TopologyModel,
        run_id: str,
        phase_name: str,
        heal_t0: float,
        max_wait_s: float,
    ) -> None:
        clients = self._resolve_node_ids(topology, ["first_client"])
        servers = self._resolve_node_ids(topology, ["first_server"])
        if not clients or not servers:
            return
        deadline = time.monotonic() + max_wait_s
        while time.monotonic() < deadline:
            try:
                res = await self.traffic_service.run_probe(
                    probe_kind="tcp_rtt",
                    source_node_id=clients[0],
                    target_node_id=servers[0],
                    count=1,
                    deployment_id=state.deployment_id,
                )
                if (res.get("result") or {}).get("ok"):
                    rec_ms = round((time.monotonic() - heal_t0) * 1000.0, 2)
                    async with self.db.write_session() as session:
                        await MeasurementRepository.record(
                            session,
                            writer=REAL_INFRA_WRITER,
                            metric="recovery_time_ms",
                            value=rec_ms,
                            unit="ms",
                            mode=Mode.REAL,
                            source="experiments.engine:recovery_probe",
                            method="first_successful_probe_after_heal",
                            conditions_emulated=bool(state.active_conditions),
                            deployment_id=state.deployment_id,
                            run_id=run_id,
                            phase=phase_name,
                            subject={"deployment_id": state.deployment_id, "node_id": clients[0]},
                        )
                    return
            except Exception as exc:
                logger.debug("recovery_probe_retry", run_id=run_id, error=str(exc))
            await asyncio.sleep(0.5)

    async def _run_post_analyses(
        self,
        *,
        run: RunRecord,
        definition: ExperimentDefinitionModel,
        deployment_id: str | None,
        artifacts: dict[str, Any],
    ) -> None:
        for spec in definition.analyses:
            try:
                if spec.kind == "statistics":
                    metric = str(spec.params.get("metric") or "")
                    async with self.db.read_session() as session:
                        rows = await MeasurementRepository.list_measurements(
                            session,
                            run_id=run.id,
                            metric=metric or None,
                            limit=5000,
                        )
                    values = [float(r.value) for r in rows]
                    if len(values) >= 2:
                        job = await self.research_service.submit_job(
                            kind="statistics",
                            params={"values": values, "metric_name": metric or "run_metrics"},
                            seed=run.seed,
                            deployment_id=deployment_id,
                            run_id=run.id,
                            actor=f"experiment:{run.id}",
                            wait=True,
                        )
                        if job.get("result_id"):
                            artifacts["analysis_result_ids"].append(job["result_id"])
                elif spec.kind == "anomaly":
                    job = await self.research_service.submit_job(
                        kind="anomaly",
                        params=dict(spec.params),
                        seed=run.seed,
                        deployment_id=deployment_id,
                        run_id=run.id,
                        actor=f"experiment:{run.id}",
                        wait=True,
                    )
                    if job.get("result_id"):
                        artifacts["analysis_result_ids"].append(job["result_id"])
            except Exception as exc:
                artifacts["warnings"].append(f"Post-run analysis '{spec.kind}' skipped: {exc}")

    async def _cleanup_run_resources(
        self,
        *,
        deployment_id: str | None,
        owns_deployment: bool,
        artifacts: dict[str, Any],
    ) -> CleanupStatus:
        errors = 0
        if deployment_id and owns_deployment:
            try:
                await self.tor_manager.stop_deployment(deployment_id, actor="experiment:cleanup")
            except Exception as exc:
                errors += 1
                artifacts["warnings"].append(f"Cleanup error stopping deployment {deployment_id}: {exc}")
        return CleanupStatus.OK if errors == 0 else CleanupStatus.PARTIAL

    async def _summarize_run(
        self,
        run_id: str,
        phase_windows: list[dict[str, Any]],
        artifacts: dict[str, Any],
    ) -> dict[str, Any]:
        async with self.db.read_session() as session:
            rows = await MeasurementRepository.list_measurements(session, run_id=run_id, limit=5000)

        by_metric: dict[str, list[float]] = {}
        by_phase_metric: dict[str, dict[str, list[float]]] = {}
        units: dict[str, str] = {}
        modes_seen: set[str] = set()
        emulated_any = False

        for r in rows:
            by_metric.setdefault(r.metric, []).append(float(r.value))
            ph = r.phase or "unassigned"
            by_phase_metric.setdefault(ph, {}).setdefault(r.metric, []).append(float(r.value))
            units[r.metric] = r.unit
            modes_seen.add(r.mode)
            if r.conditions_emulated:
                emulated_any = True

        metric_stats: dict[str, Any] = {}
        for mname, vals in by_metric.items():
            desc = descriptive_stats(vals, seed=42)
            metric_stats[mname] = {
                "unit": units.get(mname, ""),
                "n": desc["n"],
                "mean": desc["mean"],
                "median": desc["median"],
                "std": desc["std"],
                "p95": desc["p95"],
                "min": desc["min"],
                "max": desc["max"],
                "ci_95": desc["mean_bootstrap_ci"] or desc["mean_t_ci"],
            }

        phase_stats: dict[str, dict[str, Any]] = {}
        for ph, mdict in by_phase_metric.items():
            phase_stats[ph] = {}
            for mname, vals in mdict.items():
                desc = descriptive_stats(vals)
                phase_stats[ph][mname] = {
                    "unit": units.get(mname, ""),
                    "n": desc["n"],
                    "mean": desc["mean"],
                    "median": desc["median"],
                    "std": desc["std"],
                    "p95": desc["p95"],
                }

        return {
            "measurement_count": len(rows),
            "phase_count": len(phase_windows),
            "capture_count": len(artifacts.get("capture_ids", [])),
            "analysis_count": len(artifacts.get("analysis_result_ids", [])),
            "modes_present": sorted(modes_seen),
            "conditions_emulated": emulated_any,
            "metrics": metric_stats,
            "by_phase": phase_stats,
            "warning_count": len(artifacts.get("warnings", [])),
        }

    @staticmethod
    async def _sleep_interruptible(duration_s: float, cancel_ev: asyncio.Event) -> None:
        if duration_s <= 0:
            return
        try:
            await asyncio.wait_for(cancel_ev.wait(), timeout=duration_s)
        except TimeoutError:
            return

    # --- Multi-run Statistical Comparisons ---

    async def compare_runs(
        self,
        *,
        run_ids: list[str],
        name: str | None = None,
        metrics: list[str] | None = None,
        seed: int = 424242,
        actor: str = "operator",
    ) -> dict[str, Any]:
        if len(run_ids) < 2:
            raise OnyxError(
                "COMPARISON_MIN_RUNS", "At least 2 run_ids are required for comparison.", http_status=422
            )

        ANALYTICS_WRITER.validate(
            Mode.INFERRED,
            source="experiments.comparison",
            method="multi_run_statistical_comparison",
        )

        run_records: list[RunRecord] = []
        run_measurements: dict[str, list[Any]] = {}
        exp_names: dict[str, str] = {}

        async with self.db.read_session() as session:
            for rid in run_ids:
                r = await ExperimentRepository.get_run(session, rid)
                if r is None:
                    raise NotFoundError("run", rid)
                run_records.append(r)
                if r.experiment_id not in exp_names:
                    exp = await ExperimentRepository.get_experiment(session, r.experiment_id)
                    exp_names[r.experiment_id] = exp.name if exp else r.experiment_id
                run_measurements[rid] = await MeasurementRepository.list_measurements(
                    session, run_id=rid, limit=5000
                )

        # Determine metrics to compare
        all_metric_sets = [{m.metric for m in run_measurements[rid]} for rid in run_ids]
        shared = sorted(set.intersection(*all_metric_sets)) if all_metric_sets else []
        union = sorted(set.union(*all_metric_sets)) if all_metric_sets else []
        target_metrics = metrics if metrics else (shared or union)

        per_run_summaries: dict[str, dict[str, Any]] = {}
        pairwise_results: list[dict[str, Any]] = []
        raw_p_values: list[float | None] = []
        raw_p_indices: list[int] = []

        for r in run_records:
            m_by_name: dict[str, list[float]] = {}
            u_by_name: dict[str, str] = {}
            by_phase: dict[str, dict[str, list[float]]] = {}
            for m in run_measurements[r.id]:
                m_by_name.setdefault(m.metric, []).append(float(m.value))
                u_by_name[m.metric] = m.unit
                by_phase.setdefault(m.phase or "unassigned", {}).setdefault(m.metric, []).append(
                    float(m.value)
                )

            metric_cards: dict[str, Any] = {}
            for mname in target_metrics:
                vals = m_by_name.get(mname, [])
                desc = descriptive_stats(vals, seed=seed)
                metric_cards[mname] = {
                    "unit": u_by_name.get(mname, ""),
                    "n": desc["n"],
                    "missing_count": desc["missing_count"],
                    "mean": desc["mean"],
                    "median": desc["median"],
                    "std": desc["std"],
                    "p95": desc["p95"],
                    "ci_95": desc["mean_bootstrap_ci"] or desc["mean_t_ci"],
                    "mean_t_ci": desc["mean_t_ci"],
                    "median_bootstrap_ci": desc["median_bootstrap_ci"],
                }
            per_run_summaries[r.id] = {
                "run_id": r.id,
                "experiment_id": r.experiment_id,
                "experiment_name": exp_names.get(r.experiment_id, r.experiment_id),
                "experiment_version": r.experiment_version,
                "repetition": r.repetition,
                "seed": r.seed,
                "status": r.status,
                "metrics": metric_cards,
                "phase_means": {
                    ph: {mn: descriptive_stats(vs)["mean"] for mn, vs in md.items()}
                    for ph, md in by_phase.items()
                },
            }

        # Pairwise distribution comparisons across runs for each metric
        for i in range(len(run_records)):
            for j in range(i + 1, len(run_records)):
                ra = run_records[i]
                rb = run_records[j]
                for mname in target_metrics:
                    vals_a = [float(m.value) for m in run_measurements[ra.id] if m.metric == mname]
                    vals_b = [float(m.value) for m in run_measurements[rb.id] if m.metric == mname]
                    if len(vals_a) >= 2 and len(vals_b) >= 2:
                        cmp = compare_distributions(vals_a, vals_b, seed=seed + i * 31 + j)
                        desc_a = descriptive_stats(vals_a, seed=seed)
                        desc_b = descriptive_stats(vals_b, seed=seed)
                        p_val = cmp.get("mann_whitney_p")
                        entry = {
                            "run_a": ra.id,
                            "run_b": rb.id,
                            "metric": mname,
                            "n_a": len(vals_a),
                            "n_b": len(vals_b),
                            "mean_a": desc_a["mean"],
                            "mean_b": desc_b["mean"],
                            "delta_mean": cmp["delta_mean"],
                            "delta_median": cmp["delta_median"],
                            "delta_mean_ci_95": cmp["delta_mean_ci_95"],
                            "cliffs_delta": cmp["cliffs_delta"],
                            "cliffs_magnitude": cmp["cliffs_magnitude"],
                            "cohens_d": cmp["cohens_d"],
                            "mann_whitney_u": cmp["mann_whitney_u"],
                            "mann_whitney_p": cmp["mann_whitney_p"],
                            "welch_t": cmp["welch_t"],
                            "welch_p": cmp["welch_p"],
                            "ks_stat": cmp["ks_stat"],
                            "ks_p": cmp["ks_p"],
                            "holm_adjusted_p": None,
                            "significant_holm_0_05": None,
                        }
                        if isinstance(p_val, (int, float)):
                            raw_p_indices.append(len(pairwise_results))
                            raw_p_values.append(float(p_val))
                        pairwise_results.append(entry)

        if raw_p_values:
            adjusted = holm_bonferroni(raw_p_values)
            for idx_pos, target_idx in enumerate(raw_p_indices):
                adj_p = adjusted[idx_pos]
                pairwise_results[target_idx]["holm_adjusted_p"] = adj_p
                pairwise_results[target_idx]["significant_holm_0_05"] = bool(
                    adj_p is not None and adj_p < 0.05
                )

        result_payload = {
            "mode": "inferred",
            "seed": seed,
            "metrics_compared": target_metrics,
            "runs": per_run_summaries,
            "pairwise": pairwise_results,
            "multiple_comparison_method": "holm_bonferroni",
            "caveats": [
                "Statistical comparisons across Tor runs are inferred from private lab observations.",
                (
                    "Non-deterministic Tor path selection requires repetition-level analysis "
                    "rather than single-run bit equality."
                ),
            ],
        }

        cmp_name = name or f"Comparison ({len(run_ids)} runs)"
        exp_ids = sorted({r.experiment_id for r in run_records})
        async with self.db.write_session() as session:
            rec = await ExperimentRepository.create_comparison(
                session,
                name=cmp_name,
                run_ids=run_ids,
                experiment_ids=exp_ids,
                metrics=target_metrics,
                seed=seed,
                result=result_payload,
            )
            await AuditRepository.record(
                session,
                actor=actor,
                action="experiment.compare_runs",
                target=rec.id,
                outcome="ok",
                details={"run_ids": run_ids, "metrics": target_metrics},
            )

        return {
            "id": rec.id,
            "name": rec.name,
            "run_ids": rec.run_ids,
            "experiment_ids": rec.experiment_ids,
            "metrics": rec.metrics,
            "seed": rec.seed,
            "mode": rec.mode,
            "result": rec.result,
            "created_at": rec.created_at,
        }

    async def get_comparison(self, comparison_id: str) -> dict[str, Any]:
        async with self.db.read_session() as session:
            rec = await ExperimentRepository.get_comparison(session, comparison_id)
            if rec is None:
                raise NotFoundError("comparison", comparison_id)
        return {
            "id": rec.id,
            "name": rec.name,
            "run_ids": rec.run_ids,
            "experiment_ids": rec.experiment_ids,
            "metrics": rec.metrics,
            "seed": rec.seed,
            "mode": rec.mode,
            "result": rec.result,
            "created_at": rec.created_at,
        }

    async def list_comparisons(self, *, limit: int = 100) -> list[dict[str, Any]]:
        async with self.db.read_session() as session:
            rows = await ExperimentRepository.list_comparisons(session, limit=limit)
        return [
            {
                "id": rec.id,
                "name": rec.name,
                "run_ids": rec.run_ids,
                "experiment_ids": rec.experiment_ids,
                "metrics": rec.metrics,
                "seed": rec.seed,
                "mode": rec.mode,
                "result": rec.result,
                "created_at": rec.created_at,
            }
            for rec in rows
        ]
