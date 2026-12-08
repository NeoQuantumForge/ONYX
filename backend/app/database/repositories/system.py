"""Repositories for audit logs, background jobs, and persisted system settings."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import AuditLogRecord, BackgroundJobRecord, SystemSettingRecord


class AuditRepository:
    """Sole query boundary for `audit_log`."""

    @staticmethod
    async def record(
        session: AsyncSession,
        *,
        actor: str,
        action: str,
        target: str,
        outcome: str,
        details: dict[str, Any] | None = None,
    ) -> AuditLogRecord:
        entry = AuditLogRecord(
            ts=datetime.now(UTC),
            actor=actor,
            action=action,
            target=target,
            outcome=outcome,
            details=details or {},
        )
        session.add(entry)
        await session.flush()
        return entry

    @staticmethod
    async def list_recent(session: AsyncSession, *, limit: int = 100) -> list[AuditLogRecord]:
        stmt = select(AuditLogRecord).order_by(AuditLogRecord.id.desc()).limit(limit)
        return list((await session.execute(stmt)).scalars().all())


class JobRepository:
    """Sole query boundary for `background_jobs`."""

    @staticmethod
    async def create(
        session: AsyncSession,
        *,
        job_id: str,
        kind: str,
        params: dict[str, Any],
    ) -> BackgroundJobRecord:
        rec = BackgroundJobRecord(
            id=job_id,
            kind=kind,
            status="queued",
            params=params,
            result=None,
            error=None,
            created_at=datetime.now(UTC),
            started_at=None,
            ended_at=None,
        )
        session.add(rec)
        await session.flush()
        return rec

    @staticmethod
    async def mark_running(session: AsyncSession, job_id: str) -> None:
        stmt = (
            update(BackgroundJobRecord)
            .where(BackgroundJobRecord.id == job_id)
            .values(status="running", started_at=datetime.now(UTC))
        )
        await session.execute(stmt)

    @staticmethod
    async def mark_finished(
        session: AsyncSession,
        job_id: str,
        *,
        status: str,
        result: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> None:
        stmt = (
            update(BackgroundJobRecord)
            .where(BackgroundJobRecord.id == job_id)
            .values(status=status, result=result, error=error, ended_at=datetime.now(UTC))
        )
        await session.execute(stmt)

    @staticmethod
    async def reconcile_orphans(session: AsyncSession) -> int:
        """Mark jobs left in queued/running across an ungraceful restart as failed(interrupted)."""
        stmt = (
            update(BackgroundJobRecord)
            .where(BackgroundJobRecord.status.in_(["queued", "running"]))
            .values(
                status="failed",
                error="interrupted: backend restarted before job finished",
                ended_at=datetime.now(UTC),
            )
        )
        res = await session.execute(stmt)
        return int(getattr(res, "rowcount", 0) or 0)

    @staticmethod
    async def get(session: AsyncSession, job_id: str) -> BackgroundJobRecord | None:
        return await session.get(BackgroundJobRecord, job_id)


class SystemSettingsRepository:
    """Sole query boundary for `system_settings`."""

    @staticmethod
    async def get_value(session: AsyncSession, key: str) -> dict[str, Any] | None:
        rec = await session.get(SystemSettingRecord, key)
        return rec.value if rec is not None else None

    @staticmethod
    async def set_value(session: AsyncSession, key: str, value: dict[str, Any]) -> None:
        existing = await session.get(SystemSettingRecord, key)
        now = datetime.now(UTC)
        if existing is None:
            session.add(SystemSettingRecord(key=key, value=value, updated_at=now))
        else:
            existing.value = value
            existing.updated_at = now
        await session.flush()
