"""Phase 6 Tor Infrastructure schema: deployments, node_runtime, circuits, streams.

Revision ID: 0003_phase6_tor_deployments
Revises: 0002_phase4_topologies
Create Date: 2026-12-09 02:50:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.database.engine import UTCDateTime

revision: str = "0003_phase6_tor_deployments"
down_revision: str | None = "0002_phase4_topologies"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "deployments",
        sa.Column("id", sa.String(length=48), primary_key=True),
        sa.Column(
            "topology_id",
            sa.String(length=48),
            sa.ForeignKey("topologies.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("tor_backend", sa.String(length=24), nullable=False, server_default="loopback"),
        sa.Column(
            "isolation_level", sa.String(length=32), nullable=False, server_default="process_only"
        ),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("lab_cidr", sa.String(length=32), nullable=False),
        sa.Column("runtime_path", sa.String(length=256), nullable=False),
        sa.Column("consensus_ready", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("bootstrap_progress_pct", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("started_at", UTCDateTime(), nullable=False),
        sa.Column("stopped_at", UTCDateTime(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
    )
    op.create_index("ix_deployments_topology_id", "deployments", ["topology_id"])
    op.create_index("ix_deployments_status", "deployments", ["status"])

    op.create_table(
        "node_runtime",
        sa.Column(
            "deployment_id",
            sa.String(length=48),
            sa.ForeignKey("deployments.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("node_id", sa.String(length=48), primary_key=True),
        sa.Column("node_name", sa.String(length=128), nullable=False),
        sa.Column("kind", sa.String(length=48), nullable=False),
        sa.Column("execution", sa.String(length=24), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("netns", sa.String(length=64), nullable=True),
        sa.Column("addresses", sa.JSON(), nullable=False),
        sa.Column("pid", sa.Integer(), nullable=True),
        sa.Column("or_port", sa.Integer(), nullable=True),
        sa.Column("dir_port", sa.Integer(), nullable=True),
        sa.Column("socks_port", sa.Integer(), nullable=True),
        sa.Column("pt_port", sa.Integer(), nullable=True),
        sa.Column("control_socket", sa.String(length=160), nullable=True),
        sa.Column("tor_fingerprint", sa.String(length=64), nullable=True),
        sa.Column("tor_flags", sa.JSON(), nullable=False),
        sa.Column("bootstrap_pct", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("onion_address", sa.String(length=128), nullable=True),
        sa.Column("bridge_line", sa.Text(), nullable=True),
        sa.Column("simulated_compromise", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("last_heartbeat", UTCDateTime(), nullable=True),
        sa.Column("updated_at", UTCDateTime(), nullable=False),
    )
    op.create_index("ix_node_runtime_deployment", "node_runtime", ["deployment_id"])

    op.create_table(
        "circuits",
        sa.Column("id", sa.String(length=48), primary_key=True),
        sa.Column(
            "deployment_id",
            sa.String(length=48),
            sa.ForeignKey("deployments.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("controller_node_id", sa.String(length=48), nullable=False),
        sa.Column("tor_circ_id", sa.String(length=32), nullable=False),
        sa.Column("purpose", sa.String(length=64), nullable=True),
        sa.Column("hs_state", sa.String(length=64), nullable=True),
        sa.Column("rend_query", sa.String(length=128), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("path", sa.JSON(), nullable=False),
        sa.Column("build_flags", sa.JSON(), nullable=False),
        sa.Column("path_selection", sa.String(length=24), nullable=False, server_default="default"),
        sa.Column("build_time_ms", sa.Float(), nullable=True),
        sa.Column("bytes_read", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("bytes_written", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("status_history", sa.JSON(), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("built_at", UTCDateTime(), nullable=True),
        sa.Column("closed_at", UTCDateTime(), nullable=True),
        sa.Column("reason", sa.String(length=64), nullable=True),
        sa.Column("remote_reason", sa.String(length=64), nullable=True),
    )
    op.create_index("ix_circuits_deployment_status", "circuits", ["deployment_id", "status"])
    op.create_index(
        "ix_circuits_dep_ctrl_torid",
        "circuits",
        ["deployment_id", "controller_node_id", "tor_circ_id"],
    )

    op.create_table(
        "streams",
        sa.Column("id", sa.String(length=48), primary_key=True),
        sa.Column(
            "deployment_id",
            sa.String(length=48),
            sa.ForeignKey("deployments.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("controller_node_id", sa.String(length=48), nullable=False),
        sa.Column("circuit_id", sa.String(length=48), nullable=True),
        sa.Column("tor_circ_id", sa.String(length=32), nullable=True),
        sa.Column("tor_stream_id", sa.String(length=32), nullable=False),
        sa.Column("target", sa.String(length=256), nullable=False),
        sa.Column("purpose", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("reason", sa.String(length=64), nullable=True),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("updated_at", UTCDateTime(), nullable=False),
        sa.Column("closed_at", UTCDateTime(), nullable=True),
    )
    op.create_index("ix_streams_circuit_id", "streams", ["circuit_id"])
    op.create_index("ix_streams_deployment_status", "streams", ["deployment_id", "status"])


def downgrade() -> None:
    op.drop_index("ix_streams_deployment_status", table_name="streams")
    op.drop_index("ix_streams_circuit_id", table_name="streams")
    op.drop_table("streams")
    op.drop_index("ix_circuits_dep_ctrl_torid", table_name="circuits")
    op.drop_index("ix_circuits_deployment_status", table_name="circuits")
    op.drop_table("circuits")
    op.drop_index("ix_node_runtime_deployment", table_name="node_runtime")
    op.drop_table("node_runtime")
    op.drop_index("ix_deployments_status", table_name="deployments")
    op.drop_index("ix_deployments_topology_id", table_name="deployments")
    op.drop_table("deployments")
