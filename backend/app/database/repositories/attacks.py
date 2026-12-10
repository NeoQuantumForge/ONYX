"""Relational repositories for Phase 9 adversary profiles and attack execution records."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import AdversaryProfileRecord, AttackRecord


class AdversaryProfileRepository:
    """Persistence boundary for built-in and user-defined adversary profiles."""

    @staticmethod
    async def list_all(session: AsyncSession) -> list[AdversaryProfileRecord]:
        stmt = select(AdversaryProfileRecord).order_by(
            AdversaryProfileRecord.builtin.desc(),
            AdversaryProfileRecord.name.asc(),
        )
        return list((await session.execute(stmt)).scalars().all())

    @staticmethod
    async def get(session: AsyncSession, profile_id: str) -> AdversaryProfileRecord | None:
        return await session.get(AdversaryProfileRecord, profile_id)

    @staticmethod
    async def upsert(
        session: AsyncSession,
        *,
        profile_id: str,
        name: str,
        document: dict[str, Any],
        builtin: bool = False,
    ) -> AdversaryProfileRecord:
        now = datetime.now(UTC)
        rec = await session.get(AdversaryProfileRecord, profile_id)
        if rec is None:
            rec = AdversaryProfileRecord(
                id=profile_id,
                name=name,
                document=document,
                builtin=builtin,
                created_at=now,
                updated_at=now,
            )
            session.add(rec)
        else:
            rec.name = name
            rec.document = document
            rec.builtin = builtin
            rec.updated_at = now
        await session.flush()
        return rec

    @staticmethod
    async def delete(session: AsyncSession, profile_id: str) -> bool:
        rec = await session.get(AdversaryProfileRecord, profile_id)
        if rec is None:
            return False
        await session.delete(rec)
        await session.flush()
        return True


class AttackRepository:
    """Persistence boundary for Attack Laboratory scenario runs."""

    @staticmethod
    async def create(
        session: AsyncSession,
        *,
        attack_id: str,
        deployment_id: str | None,
        run_id: str | None,
        phase: str,
        scenario_id: str,
        kind: str,
        name: str,
        objective: str,
        adversary_profile_id: str | None,
        config: dict[str, Any],
        safety_validation: dict[str, Any],
        status: str,
        mode: str,
        observations: dict[str, Any],
        measurements: dict[str, Any],
        results: dict[str, Any],
        limitations: list[str],
        started_at: datetime | None = None,
        ended_at: datetime | None = None,
        watchdog_tripped: bool = False,
        watchdog_reason: str | None = None,
    ) -> AttackRecord:
        now = datetime.now(UTC)
        rec = AttackRecord(
            id=attack_id,
            deployment_id=deployment_id,
            run_id=run_id,
            phase=phase,
            scenario_id=scenario_id,
            kind=kind,
            name=name,
            objective=objective,
            adversary_profile_id=adversary_profile_id,
            config=config,
            safety_validation=safety_validation,
            status=status,
            mode=mode,
            observations=observations,
            measurements=measurements,
            results=results,
            limitations=limitations,
            watchdog_tripped=watchdog_tripped,
            watchdog_reason=watchdog_reason,
            started_at=started_at or now,
            ended_at=ended_at,
            created_at=now,
            updated_at=now,
        )
        session.add(rec)
        await session.flush()
        return rec

    @staticmethod
    async def get(session: AsyncSession, attack_id: str) -> AttackRecord | None:
        return await session.get(AttackRecord, attack_id)

    @staticmethod
    async def list_attacks(
        session: AsyncSession,
        *,
        deployment_id: str | None = None,
        scenario_id: str | None = None,
        status: str | None = None,
        limit: int = 100,
    ) -> list[AttackRecord]:
        stmt = select(AttackRecord)
        if deployment_id is not None:
            stmt = stmt.where(AttackRecord.deployment_id == deployment_id)
        if scenario_id is not None:
            stmt = stmt.where(AttackRecord.scenario_id == scenario_id)
        if status is not None:
            stmt = stmt.where(AttackRecord.status == status)
        stmt = stmt.order_by(AttackRecord.created_at.desc()).limit(limit)
        return list((await session.execute(stmt)).scalars().all())

    @staticmethod
    async def update(
        session: AsyncSession,
        attack_id: str,
        *,
        status: str | None = None,
        observations: dict[str, Any] | None = None,
        measurements: dict[str, Any] | None = None,
        results: dict[str, Any] | None = None,
        limitations: list[str] | None = None,
        watchdog_tripped: bool | None = None,
        watchdog_reason: str | None = None,
        ended_at: datetime | None = None,
    ) -> AttackRecord | None:
        rec = await session.get(AttackRecord, attack_id)
        if rec is None:
            return None
        if status is not None:
            rec.status = status
        if observations is not None:
            rec.observations = observations
        if measurements is not None:
            rec.measurements = measurements
        if results is not None:
            rec.results = results
        if limitations is not None:
            rec.limitations = limitations
        if watchdog_tripped is not None:
            rec.watchdog_tripped = watchdog_tripped
        if watchdog_reason is not None:
            rec.watchdog_reason = watchdog_reason
        if ended_at is not None:
            rec.ended_at = ended_at
        rec.updated_at = datetime.now(UTC)
        await session.flush()
        return rec

    @staticmethod
    async def mark_interrupted_on_boot(session: AsyncSession) -> int:
        active_states = ("starting", "running")
        now = datetime.now(UTC)
        rows = (
            (await session.execute(select(AttackRecord).where(AttackRecord.status.in_(active_states))))
            .scalars()
            .all()
        )
        for row in rows:
            row.status = "interrupted"
            row.ended_at = now
            row.updated_at = now
        await session.flush()
        return len(rows)
