"""Repository for packet capture sessions and imported PCAP/PCAPNG artefacts."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import CaptureRecord


class CaptureRepository:
    """Async repository managing the `captures` table."""

    @staticmethod
    async def create(session: AsyncSession, record: CaptureRecord) -> CaptureRecord:
        session.add(record)
        await session.flush()
        return record

    @staticmethod
    async def get(session: AsyncSession, capture_id: str) -> CaptureRecord | None:
        return await session.get(CaptureRecord, capture_id)

    @staticmethod
    async def list_captures(
        session: AsyncSession,
        *,
        deployment_id: str | None = None,
        run_id: str | None = None,
        node_id: str | None = None,
        source: str | None = None,
        status: str | None = None,
        limit: int = 100,
    ) -> list[CaptureRecord]:
        stmt = select(CaptureRecord)
        if deployment_id is not None:
            stmt = stmt.where(CaptureRecord.deployment_id == deployment_id)
        if run_id is not None:
            stmt = stmt.where(CaptureRecord.run_id == run_id)
        if node_id is not None:
            stmt = stmt.where(CaptureRecord.node_id == node_id)
        if source is not None:
            stmt = stmt.where(CaptureRecord.source == source)
        if status is not None:
            stmt = stmt.where(CaptureRecord.status == status)
        stmt = stmt.order_by(CaptureRecord.created_at.desc()).limit(limit)
        result = await session.execute(stmt)
        return list(result.scalars().all())

    @staticmethod
    async def update_fields(
        session: AsyncSession,
        capture_id: str,
        **fields: Any,
    ) -> CaptureRecord | None:
        record = await session.get(CaptureRecord, capture_id)
        if record is None:
            return None
        for key, value in fields.items():
            setattr(record, key, value)
        record.updated_at = datetime.now(UTC)
        await session.flush()
        return record

    @staticmethod
    async def delete(session: AsyncSession, capture_id: str) -> CaptureRecord | None:
        record = await session.get(CaptureRecord, capture_id)
        if record is None:
            return None
        await session.delete(record)
        await session.flush()
        return record

    @staticmethod
    async def total_stored_bytes(session: AsyncSession) -> int:
        stmt = select(func.coalesce(func.sum(CaptureRecord.size_bytes), 0))
        val = await session.scalar(stmt)
        return int(val or 0)
