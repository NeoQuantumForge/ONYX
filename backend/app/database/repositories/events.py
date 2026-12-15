"""Repository queries for the ordered event store."""

from __future__ import annotations

from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.event_types import EventCategory, EventEnvelope, EventSeverity, SubjectRef
from app.core.provenance import Mode
from app.database.models import EventRecord


def record_to_envelope(record: EventRecord) -> EventEnvelope:
    return EventEnvelope(
        event_id=record.event_id,
        seq=record.seq,
        event_type=record.event_type,
        category=EventCategory(record.category),
        mode=Mode(record.mode),
        severity=EventSeverity(record.severity),
        timestamp=record.timestamp,
        mono_ns=record.mono_ns,
        topology_id=record.topology_id,
        topology_version=record.topology_version,
        experiment_id=record.experiment_id,
        run_id=record.run_id,
        phase=record.phase,
        subject=SubjectRef.model_validate(record.subject),
        source=record.source,
        payload=record.payload,
    )


class EventRepository:
    """Sole query boundary for the `events` table."""

    @staticmethod
    async def insert(session: AsyncSession, record: EventRecord) -> EventEnvelope:
        session.add(record)
        await session.flush()
        return record_to_envelope(record)

    @staticmethod
    async def bounds(session: AsyncSession) -> tuple[int | None, int]:
        """Return (min_seq, max_seq), where max_seq is 0 when the table is empty."""
        stmt = select(func.min(EventRecord.seq), func.max(EventRecord.seq))
        row = (await session.execute(stmt)).one()
        min_seq: int | None = row[0]
        max_seq: int = int(row[1] or 0)
        return min_seq, max_seq

    @staticmethod
    async def list_events(
        session: AsyncSession,
        *,
        since_seq: int = 0,
        category: str | None = None,
        severity: str | None = None,
        mode: str | None = None,
        experiment_id: str | None = None,
        run_id: str | None = None,
        limit: int = 200,
    ) -> list[EventEnvelope]:
        stmt: Select[EventRecord] = select(EventRecord).where(EventRecord.seq > since_seq)
        if category:
            stmt = stmt.where(EventRecord.category == category)
        if severity:
            stmt = stmt.where(EventRecord.severity == severity)
        if mode:
            stmt = stmt.where(EventRecord.mode == mode)
        if experiment_id:
            stmt = stmt.where(EventRecord.experiment_id == experiment_id)
        if run_id:
            stmt = stmt.where(EventRecord.run_id == run_id)
        stmt = stmt.order_by(EventRecord.seq.asc()).limit(limit)
        rows = (await session.execute(stmt)).scalars().all()
        return [record_to_envelope(r) for r in rows]

    @staticmethod
    async def list_events_range(
        session: AsyncSession,
        *,
        start_seq: int,
        end_seq: int,
        limit: int = 5000,
    ) -> list[EventEnvelope]:
        stmt: Select[EventRecord] = (
            select(EventRecord)
            .where(EventRecord.seq >= start_seq)
            .where(EventRecord.seq <= end_seq)
            .order_by(EventRecord.seq.asc())
            .limit(limit)
        )
        rows = (await session.execute(stmt)).scalars().all()
        return [record_to_envelope(r) for r in rows]

    @staticmethod
    async def latest_events(
        session: AsyncSession,
        *,
        category: str | None = None,
        severity: str | None = None,
        mode: str | None = None,
        experiment_id: str | None = None,
        limit: int = 200,
    ) -> list[EventEnvelope]:
        stmt: Select[EventRecord] = select(EventRecord)
        if category:
            stmt = stmt.where(EventRecord.category == category)
        if severity:
            stmt = stmt.where(EventRecord.severity == severity)
        if mode:
            stmt = stmt.where(EventRecord.mode == mode)
        if experiment_id:
            stmt = stmt.where(EventRecord.experiment_id == experiment_id)
        stmt = stmt.order_by(EventRecord.seq.desc()).limit(limit)
        rows = list((await session.execute(stmt)).scalars().all())
        rows.reverse()
        return [record_to_envelope(r) for r in rows]

    @staticmethod
    async def count(session: AsyncSession) -> int:
        row = await session.execute(select(func.count()).select_from(EventRecord))
        return int(row.scalar_one() or 0)

    @staticmethod
    def build_record(**kwargs: Any) -> EventRecord:
        return EventRecord(**kwargs)
