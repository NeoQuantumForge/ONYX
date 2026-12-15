"""SQLAlchemy 2.x ORM models for Phase 1 foundation (SQLite & PostgreSQL portable)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, BigInteger, Boolean, Float, ForeignKey, Index, Integer, String, Text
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


class DeploymentRecord(Base):
    """Running or historical deployment of a topology revision (Phase 6 loopback / Phase 7 namespaced)."""

    __tablename__ = "deployments"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    topology_id: Mapped[str] = mapped_column(
        String(48),
        ForeignKey("topologies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    tor_backend: Mapped[str] = mapped_column(String(24), nullable=False, default="loopback")
    isolation_level: Mapped[str] = mapped_column(String(32), nullable=False, default="process_only")
    status: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    lab_cidr: Mapped[str] = mapped_column(String(32), nullable=False)
    runtime_path: Mapped[str] = mapped_column(String(256), nullable=False)
    consensus_ready: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    bootstrap_progress_pct: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    stopped_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)


class NodeRuntimeRecord(Base):
    """Live per-node runtime state for a deployment (never stored inside Topology)."""

    __tablename__ = "node_runtime"

    deployment_id: Mapped[str] = mapped_column(
        String(48),
        ForeignKey("deployments.id", ondelete="CASCADE"),
        primary_key=True,
    )
    node_id: Mapped[str] = mapped_column(String(48), primary_key=True)
    node_name: Mapped[str] = mapped_column(String(128), nullable=False)
    kind: Mapped[str] = mapped_column(String(48), nullable=False)
    execution: Mapped[str] = mapped_column(String(24), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    netns: Mapped[str | None] = mapped_column(String(64), nullable=True)
    addresses: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    pid: Mapped[int | None] = mapped_column(Integer, nullable=True)
    or_port: Mapped[int | None] = mapped_column(Integer, nullable=True)
    dir_port: Mapped[int | None] = mapped_column(Integer, nullable=True)
    socks_port: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pt_port: Mapped[int | None] = mapped_column(Integer, nullable=True)
    control_socket: Mapped[str | None] = mapped_column(String(160), nullable=True)
    tor_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    tor_flags: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    bootstrap_pct: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    onion_address: Mapped[str | None] = mapped_column(String(128), nullable=True)
    bridge_line: Mapped[str | None] = mapped_column(Text, nullable=True)
    simulated_compromise: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    last_heartbeat: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)

    __table_args__ = (Index("ix_node_runtime_deployment", "deployment_id"),)


class CircuitRecord(Base):
    """Normalized Tor circuit record mapped to topology nodes via relay fingerprints."""

    __tablename__ = "circuits"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    deployment_id: Mapped[str] = mapped_column(
        String(48),
        ForeignKey("deployments.id", ondelete="CASCADE"),
        nullable=False,
    )
    controller_node_id: Mapped[str] = mapped_column(String(48), nullable=False)
    tor_circ_id: Mapped[str] = mapped_column(String(32), nullable=False)
    purpose: Mapped[str | None] = mapped_column(String(64), nullable=True)
    hs_state: Mapped[str | None] = mapped_column(String(64), nullable=True)
    rend_query: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    path: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    build_flags: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    path_selection: Mapped[str] = mapped_column(String(24), nullable=False, default="default")
    build_time_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    bytes_read: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    bytes_written: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    status_history: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    built_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    remote_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)

    __table_args__ = (
        Index("ix_circuits_deployment_status", "deployment_id", "status"),
        Index("ix_circuits_dep_ctrl_torid", "deployment_id", "controller_node_id", "tor_circ_id"),
    )


class StreamRecord(Base):
    """Normalized Tor stream attached to a circuit."""

    __tablename__ = "streams"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    deployment_id: Mapped[str] = mapped_column(
        String(48),
        ForeignKey("deployments.id", ondelete="CASCADE"),
        nullable=False,
    )
    controller_node_id: Mapped[str] = mapped_column(String(48), nullable=False)
    circuit_id: Mapped[str | None] = mapped_column(String(48), nullable=True, index=True)
    tor_circ_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    tor_stream_id: Mapped[str] = mapped_column(String(32), nullable=False)
    target: Mapped[str] = mapped_column(String(256), nullable=False)
    purpose: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    __table_args__ = (Index("ix_streams_deployment_status", "deployment_id", "status"),)


class MeasurementRecord(Base):
    """Time-stamped real, simulated, or inferred performance measurement (TECHNICAL_DESIGN.md §7)."""

    __tablename__ = "measurements"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    deployment_id: Mapped[str | None] = mapped_column(String(48), nullable=True, index=True)
    run_id: Mapped[str | None] = mapped_column(String(48), nullable=True)
    phase: Mapped[str | None] = mapped_column(String(48), nullable=True)
    metric: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    value: Mapped[float] = mapped_column(Float, nullable=False)
    unit: Mapped[str] = mapped_column(String(24), nullable=False)
    ts: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    mono_ns: Mapped[int] = mapped_column(BigInteger, nullable=False)
    subject: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    mode: Mapped[str] = mapped_column(String(16), nullable=False)
    conditions_emulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    source: Mapped[str] = mapped_column(String(96), nullable=False)
    method: Mapped[str] = mapped_column(String(96), nullable=False)

    __table_args__ = (
        Index("ix_measurements_run_metric_ts", "run_id", "metric", "ts"),
        Index("ix_measurements_dep_metric_ts", "deployment_id", "metric", "ts"),
    )


class CaptureRecord(Base):
    """Packet capture session or imported PCAP/PCAPNG artefact (TECHNICAL_DESIGN.md §7)."""

    __tablename__ = "captures"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    deployment_id: Mapped[str | None] = mapped_column(String(48), nullable=True, index=True)
    run_id: Mapped[str | None] = mapped_column(String(48), nullable=True, index=True)
    phase: Mapped[str | None] = mapped_column(String(48), nullable=True)
    node_id: Mapped[str | None] = mapped_column(String(48), nullable=True, index=True)
    node_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    node_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    netns: Mapped[str | None] = mapped_column(String(64), nullable=True)
    interface: Mapped[str | None] = mapped_column(String(32), nullable=True)
    vantage: Mapped[str] = mapped_column(String(32), nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="live")
    bpf_filter: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    snaplen: Mapped[int] = mapped_column(Integer, nullable=False, default=65535)
    max_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=268_435_456)
    max_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=3600)
    rotate_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    ring_files: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    path: Mapped[str] = mapped_column(String(512), nullable=False)
    ring_paths: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    parquet_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    format: Mapped[str] = mapped_column(String(16), nullable=False, default="pcapng")
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    packets: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    wire_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    wall_start: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    wall_end: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    mono_start: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    mono_end: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="capturing", index=True)
    conditions_emulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    offloads_disabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    iface_counters_start: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    iface_counters_end: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    tor_node_directory: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    analysis_summary: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    original_filename: Mapped[str | None] = mapped_column(String(256), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)

    __table_args__ = (
        Index("ix_captures_created_at", "created_at"),
        Index("ix_captures_source_status", "source", "status"),
    )


class AdversaryProfileRecord(Base):
    """Persisted Adversary Model Engine profile (built-in or researcher-authored)."""

    __tablename__ = "adversary_profiles"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    document: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    builtin: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)


class AttackRecord(Base):
    """Executed or active Attack Laboratory scenario record (S13-S23)."""

    __tablename__ = "attacks"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    deployment_id: Mapped[str | None] = mapped_column(String(48), nullable=True, index=True)
    run_id: Mapped[str | None] = mapped_column(String(48), nullable=True, index=True)
    phase: Mapped[str] = mapped_column(String(48), nullable=False, default="attack")
    scenario_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    objective: Mapped[str] = mapped_column(Text, nullable=False)
    adversary_profile_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    config: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    safety_validation: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    mode: Mapped[str] = mapped_column(String(16), nullable=False, default="real")
    observations: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    measurements: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    results: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    limitations: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    watchdog_tripped: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    watchdog_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)

    __table_args__ = (
        Index("ix_attacks_created_at", "created_at"),
        Index("ix_attacks_deployment_status", "deployment_id", "status"),
    )


class DefenceRecord(Base):
    """Active or historical Defence Laboratory action record (S24-S30)."""

    __tablename__ = "defences"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    deployment_id: Mapped[str | None] = mapped_column(String(48), nullable=True, index=True)
    run_id: Mapped[str | None] = mapped_column(String(48), nullable=True, index=True)
    phase: Mapped[str] = mapped_column(String(48), nullable=False, default="defence")
    scenario_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    origin: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    hypothesis: Mapped[str] = mapped_column(Text, nullable=False)
    target_node_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    config: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    previous_state: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    mode: Mapped[str] = mapped_column(String(16), nullable=False, default="real")
    measurements: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    results: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    limitations: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    reversal_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    activated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    deactivated_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)

    __table_args__ = (
        Index("ix_defences_created_at", "created_at"),
        Index("ix_defences_deployment_status", "deployment_id", "status"),
    )


class DefenceComparisonRecord(Base):
    """Phased Attack-versus-Defence comparison experiment record (S29)."""

    __tablename__ = "defence_comparisons"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    deployment_id: Mapped[str | None] = mapped_column(String(48), nullable=True, index=True)
    scenario_id: Mapped[str] = mapped_column(String(32), nullable=False, default="S29")
    template_kind: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    hypothesis: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    repetitions: Mapped[int] = mapped_column(Integer, nullable=False)
    seed: Mapped[int] = mapped_column(Integer, nullable=False)
    include_defence_only: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    config: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    mode: Mapped[str] = mapped_column(String(16), nullable=False, default="inferred")
    phase_samples: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    phase_summaries: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    pairwise_stats: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    tradeoff_rows: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    conclusion: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    warnings: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    limitations: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)

    __table_args__ = (Index("ix_defence_comparisons_created_at", "created_at"),)


class AnalysisJobRecord(Base):
    """Research Engine analysis job record (Phase 11, TECHNICAL_DESIGN.md §7)."""

    __tablename__ = "analysis_jobs"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    kind: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    deployment_id: Mapped[str | None] = mapped_column(String(48), nullable=True, index=True)
    run_id: Mapped[str | None] = mapped_column(String(48), nullable=True, index=True)
    adversary_profile_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    inputs: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    input_manifest_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    params: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    seed: Mapped[int] = mapped_column(Integer, nullable=False)
    result_id: Mapped[str | None] = mapped_column(String(48), nullable=True, index=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    __table_args__ = (Index("ix_analysis_jobs_created_at", "created_at"),)


class AnalysisResultRecord(Base):
    """Immutable Research Engine analysis result with input hashes and inferred provenance."""

    __tablename__ = "analysis_results"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    job_id: Mapped[str] = mapped_column(
        String(48),
        ForeignKey("analysis_jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    mode: Mapped[str] = mapped_column(String(16), nullable=False, default="inferred")
    inputs: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    input_manifest_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    params: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    seed: Mapped[int] = mapped_column(Integer, nullable=False)
    environment: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    result: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    limitations: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)

    __table_args__ = (Index("ix_analysis_results_created_at", "created_at"),)


class ExperimentRecord(Base):
    """Versioned experiment definition root record (Phase 12, TECHNICAL_DESIGN.md §7)."""

    __tablename__ = "experiments"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    objective: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    catalogue_ref: Mapped[str | None] = mapped_column(String(96), nullable=True, index=True)
    topology_id: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    topology_revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    adversary_profile_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    resource_profile: Mapped[str] = mapped_column(String(24), nullable=False, default="lightweight")
    seed: Mapped[int] = mapped_column(Integer, nullable=False, default=424242)
    repetitions: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft", index=True)
    definition: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    definition_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)

    __table_args__ = (Index("ix_experiments_created_at", "created_at"),)


class ExperimentVersionRecord(Base):
    """Immutable version snapshot of an ExperimentDefinition."""

    __tablename__ = "experiment_versions"

    experiment_id: Mapped[str] = mapped_column(
        String(48),
        ForeignKey("experiments.id", ondelete="CASCADE"),
        primary_key=True,
    )
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    definition: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    change_note: Mapped[str | None] = mapped_column(String(256), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)


class RunRecord(Base):
    """Single repetition execution of an immutable ExperimentDefinition version."""

    __tablename__ = "runs"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    experiment_id: Mapped[str] = mapped_column(
        String(48),
        ForeignKey("experiments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    experiment_version: Mapped[int] = mapped_column(Integer, nullable=False)
    batch_id: Mapped[str | None] = mapped_column(String(48), nullable=True, index=True)
    parent_run_id: Mapped[str | None] = mapped_column(String(48), nullable=True)
    repetition: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    total_repetitions: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    seed: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(36), nullable=False, default="queued", index=True)
    current_phase: Mapped[str | None] = mapped_column(String(64), nullable=True)
    deployment_id: Mapped[str | None] = mapped_column(String(48), nullable=True, index=True)
    environment: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    preflight: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    phase_windows: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    artifacts: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    summary: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    cleanup_status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    scheduled_for: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)

    __table_args__ = (
        Index("ix_runs_created_at", "created_at"),
        Index("ix_runs_exp_status", "experiment_id", "status"),
    )


class ExperimentComparisonRecord(Base):
    """Statistical comparison across 2+ experiment runs (mode='inferred')."""

    __tablename__ = "experiment_comparisons"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    run_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    experiment_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    metrics: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    seed: Mapped[int] = mapped_column(Integer, nullable=False, default=424242)
    mode: Mapped[str] = mapped_column(String(16), nullable=False, default="inferred")
    result: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)

    __table_args__ = (Index("ix_experiment_comparisons_created_at", "created_at"),)


class ReportRecord(Base):
    """Generated PDF/CSV/JSON research report with SHA-256 integrity and PCAP manifest."""

    __tablename__ = "reports"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    run_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    comparison_id: Mapped[str | None] = mapped_column(String(48), nullable=True)
    format: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="queued", index=True)
    path: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    schema_version: Mapped[str] = mapped_column(String(32), nullable=False, default="1.0.0")
    sections_included: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    pcap_bundle: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    __table_args__ = (Index("ix_reports_created_at", "created_at"),)
