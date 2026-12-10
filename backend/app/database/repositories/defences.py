"""SQLAlchemy repositories for Phase 10 Defence Laboratory actions and S29 comparisons."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import DefenceComparisonRecord, DefenceRecord


class DefenceRepository:
    """Persistence operations for `defences` and `defence_comparisons` tables."""

    @staticmethod
    async def create_defence(
        session: AsyncSession,
        *,
        defence_id: str,
        deployment_id: str | None,
        run_id: str | None,
        phase: str,
        scenario_id: str,
        kind: str,
        origin: str,
        name: str,
        hypothesis: str,
        target_node_ids: list[str],
        config: dict[str, Any],
        previous_state: dict[str, Any],
        status: str,
        mode: str,
        measurements: dict[str, Any],
        results: dict[str, Any],
        limitations: list[str],
        reversal_verified: bool = False,
        activated_at: datetime | None = None,
        deactivated_at: datetime | None = None,
    ) -> DefenceRecord:
        now = datetime.now(UTC)
        rec = DefenceRecord(
            id=defence_id,
            deployment_id=deployment_id,
            run_id=run_id,
            phase=phase,
            scenario_id=scenario_id,
            kind=kind,
            origin=origin,
            name=name,
            hypothesis=hypothesis,
            target_node_ids=target_node_ids,
            config=config,
            previous_state=previous_state,
            status=status,
            mode=mode,
            measurements=measurements,
            results=results,
            limitations=limitations,
            reversal_verified=reversal_verified,
            activated_at=activated_at or now,
            deactivated_at=deactivated_at,
            created_at=now,
            updated_at=now,
        )
        session.add(rec)
        await session.flush()
        return rec

    @staticmethod
    async def get_defence(session: AsyncSession, defence_id: str) -> DefenceRecord | None:
        return await session.get(DefenceRecord, defence_id)

    @staticmethod
    async def list_defences(
        session: AsyncSession,
        *,
        deployment_id: str | None = None,
        kind: str | None = None,
        status: str | None = None,
        limit: int = 100,
    ) -> list[DefenceRecord]:
        stmt = select(DefenceRecord)
        if deployment_id is not None:
            stmt = stmt.where(DefenceRecord.deployment_id == deployment_id)
        if kind is not None:
            stmt = stmt.where(DefenceRecord.kind == kind)
        if status is not None:
            stmt = stmt.where(DefenceRecord.status == status)
        stmt = stmt.order_by(desc(DefenceRecord.created_at)).limit(limit)
        res = await session.execute(stmt)
        return list(res.scalars().all())

    @staticmethod
    async def update_defence(
        session: AsyncSession,
        defence_id: str,
        *,
        status: str | None = None,
        measurements: dict[str, Any] | None = None,
        results: dict[str, Any] | None = None,
        previous_state: dict[str, Any] | None = None,
        reversal_verified: bool | None = None,
        deactivated_at: datetime | None = None,
    ) -> DefenceRecord | None:
        rec = await session.get(DefenceRecord, defence_id)
        if rec is None:
            return None
        if status is not None:
            rec.status = status
        if measurements is not None:
            rec.measurements = measurements
        if results is not None:
            rec.results = results
        if previous_state is not None:
            rec.previous_state = previous_state
        if reversal_verified is not None:
            rec.reversal_verified = reversal_verified
        if deactivated_at is not None:
            rec.deactivated_at = deactivated_at
        rec.updated_at = datetime.now(UTC)
        await session.flush()
        return rec

    @staticmethod
    async def create_comparison(
        session: AsyncSession,
        *,
        comparison_id: str,
        deployment_id: str | None,
        scenario_id: str,
        template_kind: str,
        name: str,
        hypothesis: dict[str, Any],
        repetitions: int,
        seed: int,
        include_defence_only: bool,
        config: dict[str, Any],
        status: str,
        mode: str,
        phase_samples: dict[str, Any],
        phase_summaries: dict[str, Any],
        pairwise_stats: dict[str, Any],
        tradeoff_rows: list[dict[str, Any]],
        conclusion: dict[str, Any],
        warnings: list[str],
        limitations: list[str],
        started_at: datetime | None = None,
        ended_at: datetime | None = None,
    ) -> DefenceComparisonRecord:
        now = datetime.now(UTC)
        rec = DefenceComparisonRecord(
            id=comparison_id,
            deployment_id=deployment_id,
            scenario_id=scenario_id,
            template_kind=template_kind,
            name=name,
            hypothesis=hypothesis,
            repetitions=repetitions,
            seed=seed,
            include_defence_only=include_defence_only,
            config=config,
            status=status,
            mode=mode,
            phase_samples=phase_samples,
            phase_summaries=phase_summaries,
            pairwise_stats=pairwise_stats,
            tradeoff_rows=tradeoff_rows,
            conclusion=conclusion,
            warnings=warnings,
            limitations=limitations,
            started_at=started_at or now,
            ended_at=ended_at,
            created_at=now,
            updated_at=now,
        )
        session.add(rec)
        await session.flush()
        return rec

    @staticmethod
    async def get_comparison(
        session: AsyncSession,
        comparison_id: str,
    ) -> DefenceComparisonRecord | None:
        return await session.get(DefenceComparisonRecord, comparison_id)

    @staticmethod
    async def list_comparisons(
        session: AsyncSession,
        *,
        deployment_id: str | None = None,
        template_kind: str | None = None,
        limit: int = 50,
    ) -> list[DefenceComparisonRecord]:
        stmt = select(DefenceComparisonRecord)
        if deployment_id is not None:
            stmt = stmt.where(DefenceComparisonRecord.deployment_id == deployment_id)
        if template_kind is not None:
            stmt = stmt.where(DefenceComparisonRecord.template_kind == template_kind)
        stmt = stmt.order_by(desc(DefenceComparisonRecord.created_at)).limit(limit)
        res = await session.execute(stmt)
        return list(res.scalars().all())
