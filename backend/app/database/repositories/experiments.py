"""Async repository for Phase 12 Experiments, Versions, Runs, and Comparisons."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import OnyxError
from app.core.events import generate_prefixed_id
from app.database.models import (
    ExperimentComparisonRecord,
    ExperimentRecord,
    ExperimentVersionRecord,
    RunRecord,
)


class ExperimentRepository:
    """Sole query boundary for `experiments`, `experiment_versions`, `runs`, and `experiment_comparisons`."""

    @staticmethod
    async def create_experiment(
        session: AsyncSession,
        *,
        name: str,
        objective: str,
        description: str,
        catalogue_ref: str | None,
        topology_id: str,
        topology_revision: int,
        adversary_profile_id: str | None,
        resource_profile: str,
        seed: int,
        repetitions: int,
        definition: dict[str, Any],
        definition_sha256: str,
        change_note: str | None = "Initial version",
    ) -> ExperimentRecord:
        now = datetime.now(UTC)
        exp_id = generate_prefixed_id("exp")
        rec = ExperimentRecord(
            id=exp_id,
            name=name,
            objective=objective,
            description=description,
            version=1,
            catalogue_ref=catalogue_ref,
            topology_id=topology_id,
            topology_revision=topology_revision,
            adversary_profile_id=adversary_profile_id,
            resource_profile=resource_profile,
            seed=seed,
            repetitions=repetitions,
            status="draft",
            definition=definition,
            definition_sha256=definition_sha256,
            created_at=now,
            updated_at=now,
        )
        ver = ExperimentVersionRecord(
            experiment_id=exp_id,
            version=1,
            definition=definition,
            sha256=definition_sha256,
            change_note=change_note,
            created_at=now,
        )
        session.add(rec)
        session.add(ver)
        await session.flush()
        return rec

    @staticmethod
    async def get_experiment(session: AsyncSession, experiment_id: str) -> ExperimentRecord | None:
        return await session.get(ExperimentRecord, experiment_id)

    @staticmethod
    async def list_experiments(
        session: AsyncSession,
        *,
        status: str | None = None,
        catalogue_ref: str | None = None,
        limit: int = 100,
    ) -> list[ExperimentRecord]:
        stmt = select(ExperimentRecord)
        if status:
            stmt = stmt.where(ExperimentRecord.status == status)
        if catalogue_ref:
            stmt = stmt.where(ExperimentRecord.catalogue_ref == catalogue_ref)
        stmt = stmt.order_by(desc(ExperimentRecord.updated_at)).limit(max(1, min(limit, 500)))
        return list((await session.execute(stmt)).scalars().all())

    @staticmethod
    async def update_experiment(
        session: AsyncSession,
        experiment_id: str,
        *,
        expected_version: int | None,
        name: str,
        objective: str,
        description: str,
        catalogue_ref: str | None,
        topology_id: str,
        topology_revision: int,
        adversary_profile_id: str | None,
        resource_profile: str,
        seed: int,
        repetitions: int,
        definition: dict[str, Any],
        definition_sha256: str,
        change_note: str | None = None,
    ) -> ExperimentRecord:
        rec = await session.get(ExperimentRecord, experiment_id)
        if rec is None:
            raise OnyxError(
                "EXPERIMENT_NOT_FOUND", f"Experiment '{experiment_id}' not found.", http_status=404
            )
        if expected_version is not None and rec.version != expected_version:
            raise OnyxError(
                "EXPERIMENT_VERSION_CONFLICT",
                f"Expected experiment version {expected_version}, but current version is {rec.version}.",
                http_status=409,
                extra={"current_version": rec.version, "expected_version": expected_version},
            )
        now = datetime.now(UTC)
        new_version = rec.version + 1
        rec.name = name
        rec.objective = objective
        rec.description = description
        rec.version = new_version
        rec.catalogue_ref = catalogue_ref
        rec.topology_id = topology_id
        rec.topology_revision = topology_revision
        rec.adversary_profile_id = adversary_profile_id
        rec.resource_profile = resource_profile
        rec.seed = seed
        rec.repetitions = repetitions
        rec.status = "draft"
        rec.definition = definition
        rec.definition_sha256 = definition_sha256
        rec.updated_at = now
        ver = ExperimentVersionRecord(
            experiment_id=rec.id,
            version=new_version,
            definition=definition,
            sha256=definition_sha256,
            change_note=change_note or f"Updated to v{new_version}",
            created_at=now,
        )
        session.add(ver)
        await session.flush()
        return rec

    @staticmethod
    async def set_experiment_status(
        session: AsyncSession,
        experiment_id: str,
        status: str,
    ) -> ExperimentRecord:
        rec = await session.get(ExperimentRecord, experiment_id)
        if rec is None:
            raise OnyxError(
                "EXPERIMENT_NOT_FOUND", f"Experiment '{experiment_id}' not found.", http_status=404
            )
        rec.status = status
        rec.updated_at = datetime.now(UTC)
        await session.flush()
        return rec

    @staticmethod
    async def delete_experiment(session: AsyncSession, experiment_id: str) -> None:
        rec = await session.get(ExperimentRecord, experiment_id)
        if rec is None:
            raise OnyxError(
                "EXPERIMENT_NOT_FOUND", f"Experiment '{experiment_id}' not found.", http_status=404
            )
        await session.delete(rec)
        await session.flush()

    @staticmethod
    async def list_versions(session: AsyncSession, experiment_id: str) -> list[ExperimentVersionRecord]:
        stmt = (
            select(ExperimentVersionRecord)
            .where(ExperimentVersionRecord.experiment_id == experiment_id)
            .order_by(desc(ExperimentVersionRecord.version))
        )
        return list((await session.execute(stmt)).scalars().all())

    @staticmethod
    async def get_version(
        session: AsyncSession,
        experiment_id: str,
        version: int,
    ) -> ExperimentVersionRecord | None:
        return await session.get(ExperimentVersionRecord, (experiment_id, version))

    # --- Runs ---

    @staticmethod
    async def create_run(
        session: AsyncSession,
        *,
        experiment_id: str,
        experiment_version: int,
        batch_id: str | None,
        parent_run_id: str | None,
        repetition: int,
        total_repetitions: int,
        seed: int,
        environment: dict[str, Any],
        scheduled_for: datetime | None = None,
    ) -> RunRecord:
        now = datetime.now(UTC)
        run = RunRecord(
            id=generate_prefixed_id("run"),
            experiment_id=experiment_id,
            experiment_version=experiment_version,
            batch_id=batch_id,
            parent_run_id=parent_run_id,
            repetition=repetition,
            total_repetitions=total_repetitions,
            seed=seed,
            status="queued",
            current_phase=None,
            deployment_id=None,
            environment=environment,
            preflight=None,
            phase_windows=[],
            artifacts={
                "torrc_hashes": {},
                "capture_ids": [],
                "analysis_result_ids": [],
                "attack_ids": [],
                "defence_ids": [],
                "host_load_samples": [],
                "warnings": [],
            },
            summary={},
            cleanup_status="pending",
            error=None,
            scheduled_for=scheduled_for,
            started_at=None,
            ended_at=None,
            created_at=now,
            updated_at=now,
        )
        session.add(run)
        await session.flush()
        return run

    @staticmethod
    async def get_run(session: AsyncSession, run_id: str) -> RunRecord | None:
        return await session.get(RunRecord, run_id)

    @staticmethod
    async def list_runs(
        session: AsyncSession,
        *,
        experiment_id: str | None = None,
        batch_id: str | None = None,
        status: str | None = None,
        limit: int = 100,
    ) -> list[RunRecord]:
        stmt = select(RunRecord)
        if experiment_id:
            stmt = stmt.where(RunRecord.experiment_id == experiment_id)
        if batch_id:
            stmt = stmt.where(RunRecord.batch_id == batch_id)
        if status:
            stmt = stmt.where(RunRecord.status == status)
        stmt = stmt.order_by(desc(RunRecord.created_at)).limit(max(1, min(limit, 500)))
        return list((await session.execute(stmt)).scalars().all())

    @staticmethod
    async def update_run(session: AsyncSession, run_id: str, **fields: Any) -> RunRecord:
        run = await session.get(RunRecord, run_id)
        if run is None:
            raise OnyxError("RUN_NOT_FOUND", f"Run '{run_id}' not found.", http_status=404)
        for key, value in fields.items():
            if hasattr(run, key):
                setattr(run, key, value)
        run.updated_at = datetime.now(UTC)
        await session.flush()
        return run

    @staticmethod
    async def reconcile_interrupted_runs(session: AsyncSession) -> list[str]:
        """Crash recovery: mark any in-flight runs from a previous process as failed/interrupted."""
        active_statuses = ("queued", "preflight", "deploying", "running", "stopping", "cleaning_up")
        stmt = select(RunRecord).where(RunRecord.status.in_(active_statuses))
        rows = list((await session.execute(stmt)).scalars().all())
        now = datetime.now(UTC)
        reconciled: list[str] = []
        for row in rows:
            row.status = "failed"
            row.error = "interrupted: backend restarted while run was in flight"
            row.cleanup_status = "partial" if row.cleanup_status == "pending" else row.cleanup_status
            row.ended_at = row.ended_at or now
            row.updated_at = now
            reconciled.append(row.id)
        await session.flush()
        return reconciled

    # --- Comparisons ---

    @staticmethod
    async def create_comparison(
        session: AsyncSession,
        *,
        name: str,
        run_ids: list[str],
        experiment_ids: list[str],
        metrics: list[str],
        seed: int,
        result: dict[str, Any],
    ) -> ExperimentComparisonRecord:
        rec = ExperimentComparisonRecord(
            id=generate_prefixed_id("cmp"),
            name=name,
            run_ids=list(run_ids),
            experiment_ids=list(experiment_ids),
            metrics=list(metrics),
            seed=seed,
            mode="inferred",
            result=result,
            created_at=datetime.now(UTC),
        )
        session.add(rec)
        await session.flush()
        return rec

    @staticmethod
    async def get_comparison(session: AsyncSession, comparison_id: str) -> ExperimentComparisonRecord | None:
        return await session.get(ExperimentComparisonRecord, comparison_id)

    @staticmethod
    async def list_comparisons(
        session: AsyncSession,
        *,
        limit: int = 100,
    ) -> list[ExperimentComparisonRecord]:
        stmt = (
            select(ExperimentComparisonRecord)
            .order_by(desc(ExperimentComparisonRecord.created_at))
            .limit(max(1, min(limit, 500)))
        )
        return list((await session.execute(stmt)).scalars().all())
