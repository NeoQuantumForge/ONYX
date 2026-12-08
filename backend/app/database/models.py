"""SQLAlchemy 2.x ORM models for Phase 1 foundation (SQLite & PostgreSQL portable)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, BigInteger, ForeignKey, Index, Integer, String, Text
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


class TopologyRecord(Base):
    """Versioned network topology root metadata (editable working draft)."""

    __tablename__ = "topologies"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    tor_backend: Mapped[str] = mapped_column(String(24), nullable=False, default="namespaced")
    lab_cidr: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)


class NodeRecord(Base):
    """Normalized editable node belonging to a topology."""

    __tablename__ = "nodes"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    topology_id: Mapped[str] = mapped_column(
        String(48),
        ForeignKey("topologies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    kind: Mapped[str] = mapped_column(String(48), nullable=False)
    execution: Mapped[str] = mapped_column(String(24), nullable=False)
    config: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    layout: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    tags: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    adversary_profile_id: Mapped[str | None] = mapped_column(String(48), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)

    __table_args__ = (Index("ix_nodes_topology_name", "topology_id", "name"),)


class LinkRecord(Base):
    """Normalized editable link connecting two nodes within a topology."""

    __tablename__ = "links"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    topology_id: Mapped[str] = mapped_column(
        String(48),
        ForeignKey("topologies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    a_node_id: Mapped[str] = mapped_column(
        String(48),
        ForeignKey("nodes.id", ondelete="CASCADE"),
        nullable=False,
    )
    b_node_id: Mapped[str] = mapped_column(
        String(48),
        ForeignKey("nodes.id", ondelete="CASCADE"),
        nullable=False,
    )
    kind: Mapped[str] = mapped_column(String(24), nullable=False, default="wan")
    conditions: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)


class TopologyRevisionRecord(Base):
    """Immutable versioned topology snapshot with canonical SHA-256 hash."""

    __tablename__ = "topology_revisions"

    topology_id: Mapped[str] = mapped_column(
        String(48),
        ForeignKey("topologies.id", ondelete="CASCADE"),
        primary_key=True,
    )
    revision: Mapped[int] = mapped_column(Integer, primary_key=True)
    label: Mapped[str | None] = mapped_column(String(128), nullable=True)
    document: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
