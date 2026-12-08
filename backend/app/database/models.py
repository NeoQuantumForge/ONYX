"""SQLAlchemy 2.x ORM models for Phase 1 foundation (SQLite & PostgreSQL portable)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, BigInteger, Index, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.database.engine import UTCDateTime


class Base(DeclarativeBase):
    """Declarative base for all ONYX relational tables."""


class EventRecord(Base):
    """Ordered, immutable event log backing the transactional outbox and WebSocket replay."""

    __tablename__ = "events"

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(48), unique=True, nullable=False)
    event_type: Mapped[str] = mapped_column(String(96), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    mode: Mapped[str] = mapped_column(String(16), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    mono_ns: Mapped[int] = mapped_column(BigInteger, nullable=False)
    topology_id: Mapped[str | None] = mapped_column(String(48), nullable=True)
    topology_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    experiment_id: Mapped[str | None] = mapped_column(String(48), nullable=True)
    run_id: Mapped[str | None] = mapped_column(String(48), nullable=True)
    phase: Mapped[str | None] = mapped_column(String(48), nullable=True)
    subject: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    source: Mapped[str] = mapped_column(String(128), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)

    __table_args__ = (
        Index("ix_events_experiment_seq", "experiment_id", "seq"),
        Index("ix_events_category_seq", "category", "seq"),
    )


class AuditLogRecord(Base):
    """Immutable audit trail for state-changing operations, emergency stop, and lab actions."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, index=True)
    actor: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(96), nullable=False, index=True)
    target: Mapped[str] = mapped_column(String(128), nullable=False)
    outcome: Mapped[str] = mapped_column(String(32), nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)


class BackgroundJobRecord(Base):
    """Tracks asynchronous worker-pool jobs with crash-recovery reconciliation."""

    __tablename__ = "background_jobs"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    kind: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    params: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class SystemSettingRecord(Base):
    """Persisted operator settings (e.g. active resource profile) across restarts."""

    __tablename__ = "system_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
