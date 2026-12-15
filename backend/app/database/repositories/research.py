"""Database repository for Phase 11 Research Engine analysis jobs and results."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import AnalysisJobRecord, AnalysisResultRecord


class ResearchRepository:
    """CRUD helpers for `analysis_jobs` and `analysis_results`."""

    @staticmethod
    async def create_job(
        session: AsyncSession,
        *,
        job_id: str,
        kind: str,
        deployment_id: str | None,
        run_id: str | None,
        adversary_profile_id: str | None,
        inputs: list[dict[str, Any]],
        input_manifest_sha256: str,
        params: dict[str, Any],
        seed: int,
    ) -> AnalysisJobRecord:
        now = datetime.now(UTC)
        rec = AnalysisJobRecord(
            id=job_id,
            kind=kind,
            status="queued",
            deployment_id=deployment_id,
            run_id=run_id,
            adversary_profile_id=adversary_profile_id,
            inputs=inputs,
            input_manifest_sha256=input_manifest_sha256,
            params=params,
            seed=seed,
            result_id=None,
            error=None,
            created_at=now,
            started_at=None,
            ended_at=None,
        )
        session.add(rec)
        await session.flush()
        return rec

    @staticmethod
    async def mark_running(session: AsyncSession, job_id: str) -> AnalysisJobRecord | None:
        rec = await session.get(AnalysisJobRecord, job_id)
        if rec is None:
            return None
        rec.status = "running"
        rec.started_at = datetime.now(UTC)
        await session.flush()
        return rec

    @staticmethod
    async def mark_completed(
        session: AsyncSession,
        job_id: str,
        *,
        result_id: str,
        inputs: list[dict[str, Any]] | None = None,
        input_manifest_sha256: str | None = None,
    ) -> AnalysisJobRecord | None:
        rec = await session.get(AnalysisJobRecord, job_id)
        if rec is None:
            return None
        rec.status = "completed"
        rec.result_id = result_id
        rec.error = None
        if inputs is not None:
            rec.inputs = inputs
        if input_manifest_sha256 is not None:
            rec.input_manifest_sha256 = input_manifest_sha256
        rec.ended_at = datetime.now(UTC)
        await session.flush()
        return rec

    @staticmethod
    async def mark_failed(session: AsyncSession, job_id: str, error: str) -> AnalysisJobRecord | None:
        rec = await session.get(AnalysisJobRecord, job_id)
        if rec is None:
            return None
        rec.status = "failed"
        rec.error = error
        rec.ended_at = datetime.now(UTC)
        await session.flush()
        return rec

    @staticmethod
    async def get_job(session: AsyncSession, job_id: str) -> AnalysisJobRecord | None:
        return await session.get(AnalysisJobRecord, job_id)

    @staticmethod
    async def list_jobs(
        session: AsyncSession,
        *,
        kind: str | None = None,
        status: str | None = None,
        limit: int = 100,
    ) -> list[AnalysisJobRecord]:
        stmt = select(AnalysisJobRecord).order_by(desc(AnalysisJobRecord.created_at)).limit(limit)
        if kind:
            stmt = stmt.where(AnalysisJobRecord.kind == kind)
        if status:
            stmt = stmt.where(AnalysisJobRecord.status == status)
        res = await session.execute(stmt)
        return list(res.scalars().all())

    @staticmethod
    async def create_result(
        session: AsyncSession,
        *,
        result_id: str,
        job_id: str,
        kind: str,
        mode: str,
        inputs: list[dict[str, Any]],
        input_manifest_sha256: str,
        params: dict[str, Any],
        seed: int,
        environment: dict[str, Any],
        result: dict[str, Any],
        limitations: list[str],
    ) -> AnalysisResultRecord:
        now = datetime.now(UTC)
        rec = AnalysisResultRecord(
            id=result_id,
            job_id=job_id,
            kind=kind,
            mode=mode,
            inputs=inputs,
            input_manifest_sha256=input_manifest_sha256,
            params=params,
            seed=seed,
            environment=environment,
            result=result,
            limitations=limitations,
            created_at=now,
        )
        session.add(rec)
        await session.flush()
        return rec

    @staticmethod
    async def get_result(session: AsyncSession, result_id: str) -> AnalysisResultRecord | None:
        return await session.get(AnalysisResultRecord, result_id)

    @staticmethod
    async def list_results(
        session: AsyncSession,
        *,
        kind: str | None = None,
        limit: int = 100,
    ) -> list[AnalysisResultRecord]:
        stmt = select(AnalysisResultRecord).order_by(desc(AnalysisResultRecord.created_at)).limit(limit)
        if kind:
            stmt = stmt.where(AnalysisResultRecord.kind == kind)
        res = await session.execute(stmt)
        return list(res.scalars().all())
