"""Async repository for Phase 12 Reports persistence."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import OnyxError
from app.core.events import generate_prefixed_id
from app.database.models import ReportRecord


class ReportRepository:
    """Sole query boundary for the `reports` table."""

    @staticmethod
    async def create_report(
        session: AsyncSession,
        *,
        title: str,
        run_ids: list[str],
        comparison_id: str | None,
        fmt: str,
        schema_version: str = "1.0.0",
    ) -> ReportRecord:
        rec = ReportRecord(
            id=generate_prefixed_id("rep"),
            title=title,
            run_ids=list(run_ids),
            comparison_id=comparison_id,
            format=fmt,
            status="queued",
            path="",
            size_bytes=0,
            sha256=None,
            schema_version=schema_version,
            sections_included=[],
            pcap_bundle=[],
            metadata_json={},
            error=None,
            created_at=datetime.now(UTC),
            completed_at=None,
        )
        session.add(rec)
        await session.flush()
        return rec

    @staticmethod
    async def get_report(session: AsyncSession, report_id: str) -> ReportRecord | None:
        return await session.get(ReportRecord, report_id)

    @staticmethod
    async def list_reports(
        session: AsyncSession,
        *,
        fmt: str | None = None,
        status: str | None = None,
        limit: int = 100,
    ) -> list[ReportRecord]:
        stmt = select(ReportRecord)
        if fmt:
            stmt = stmt.where(ReportRecord.format == fmt)
        if status:
            stmt = stmt.where(ReportRecord.status == status)
        stmt = stmt.order_by(desc(ReportRecord.created_at)).limit(max(1, min(limit, 500)))
        return list((await session.execute(stmt)).scalars().all())

    @staticmethod
    async def update_report(session: AsyncSession, report_id: str, **fields: Any) -> ReportRecord:
        rec = await session.get(ReportRecord, report_id)
        if rec is None:
            raise OnyxError("REPORT_NOT_FOUND", f"Report '{report_id}' not found.", http_status=404)
        for key, value in fields.items():
            if hasattr(rec, key):
                setattr(rec, key, value)
        await session.flush()
        return rec

    @staticmethod
    async def delete_report(session: AsyncSession, report_id: str) -> ReportRecord:
        rec = await session.get(ReportRecord, report_id)
        if rec is None:
            raise OnyxError("REPORT_NOT_FOUND", f"Report '{report_id}' not found.", http_status=404)
        await session.delete(rec)
        await session.flush()
        return rec
