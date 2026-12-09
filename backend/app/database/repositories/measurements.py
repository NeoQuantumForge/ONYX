"""Async repository for persisted performance measurements with provenance enforcement."""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.events import generate_prefixed_id
from app.core.provenance import Mode, ProvenanceWriter
from app.database.models import MeasurementRecord


class MeasurementRepository:
    """Stores and queries time-stamped measurements while enforcing module provenance boundaries."""

    @staticmethod
    async def record(
        session: AsyncSession,
        *,
        writer: ProvenanceWriter,
        metric: str,
        value: float,
        unit: str,
        mode: Mode,
        source: str,
        method: str,
        conditions_emulated: bool = False,
        deployment_id: str | None = None,
        run_id: str | None = None,
        phase: str | None = None,
        subject: dict[str, Any] | None = None,
        ts: datetime | None = None,
        mono_ns: int | None = None,
    ) -> MeasurementRecord:
        tag = writer.validate(
            mode,
            source=source,
            method=method,
            conditions_emulated=conditions_emulated,
        )
        row = MeasurementRecord(
            id=generate_prefixed_id("msr"),
            deployment_id=deployment_id,
            run_id=run_id,
            phase=phase,
            metric=metric,
            value=float(value),
            unit=unit,
            ts=ts or datetime.now(UTC),
            mono_ns=mono_ns if mono_ns is not None else time.monotonic_ns(),
            subject=dict(subject or {}),
            mode=tag.mode.value,
            conditions_emulated=tag.conditions_emulated,
            source=tag.source,
            method=tag.method or method,
        )
        session.add(row)
        await session.flush()
        return row

    @staticmethod
    async def list_measurements(
        session: AsyncSession,
        *,
        deployment_id: str | None = None,
        run_id: str | None = None,
        metric: str | None = None,
        limit: int = 500,
    ) -> list[MeasurementRecord]:
        stmt = select(MeasurementRecord)
        if deployment_id is not None:
            stmt = stmt.where(MeasurementRecord.deployment_id == deployment_id)
        if run_id is not None:
            stmt = stmt.where(MeasurementRecord.run_id == run_id)
        if metric is not None:
            stmt = stmt.where(MeasurementRecord.metric == metric)
        stmt = stmt.order_by(desc(MeasurementRecord.ts)).limit(max(1, min(limit, 5000)))
        result = await session.execute(stmt)
        rows = list(result.scalars().all())
        rows.reverse()  # chronological order for charts
        return rows
