"""Phase 8 packet capture metadata and analysis persistence table.

Revision ID: 0005_phase8_captures
Revises: 0004_phase7_measurements
Create Date: 2026-12-10 02:15:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0005_phase8_captures"
down_revision = "0004_phase7_measurements"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "captures",
        sa.Column("id", sa.String(length=48), nullable=False),
        sa.Column("deployment_id", sa.String(length=48), nullable=True),
        sa.Column("run_id", sa.String(length=48), nullable=True),
        sa.Column("phase", sa.String(length=48), nullable=True),
        sa.Column("node_id", sa.String(length=48), nullable=True),
        sa.Column("node_name", sa.String(length=128), nullable=True),
        sa.Column("node_ip", sa.String(length=64), nullable=True),
        sa.Column("netns", sa.String(length=64), nullable=True),
        sa.Column("interface", sa.String(length=32), nullable=True),
        sa.Column("vantage", sa.String(length=32), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False, server_default="live"),
        sa.Column("bpf_filter", sa.String(length=512), nullable=False, server_default=""),
        sa.Column("snaplen", sa.Integer(), nullable=False, server_default="65535"),
        sa.Column("max_bytes", sa.BigInteger(), nullable=False, server_default="268435456"),
        sa.Column("max_seconds", sa.Integer(), nullable=False, server_default="3600"),
        sa.Column("rotate_bytes", sa.BigInteger(), nullable=True),
        sa.Column("ring_files", sa.Integer(), nullable=False, server_default="5"),
        sa.Column("path", sa.String(length=512), nullable=False),
        sa.Column("ring_paths", sa.JSON(), nullable=False),
        sa.Column("parquet_path", sa.String(length=512), nullable=True),
        sa.Column("format", sa.String(length=16), nullable=False, server_default="pcapng"),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("packets", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("wire_bytes", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("sha256", sa.String(length=64), nullable=True),
        sa.Column("wall_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("wall_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("mono_start", sa.BigInteger(), nullable=True),
        sa.Column("mono_end", sa.BigInteger(), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="capturing"),
        sa.Column("conditions_emulated", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("offloads_disabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("iface_counters_start", sa.JSON(), nullable=True),
        sa.Column("iface_counters_end", sa.JSON(), nullable=True),
        sa.Column("tor_node_directory", sa.JSON(), nullable=False),
        sa.Column("analysis_summary", sa.JSON(), nullable=True),
        sa.Column("original_filename", sa.String(length=256), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_captures_deployment_id", "captures", ["deployment_id"])
    op.create_index("ix_captures_run_id", "captures", ["run_id"])
    op.create_index("ix_captures_node_id", "captures", ["node_id"])
    op.create_index("ix_captures_status", "captures", ["status"])
    op.create_index("ix_captures_created_at", "captures", ["created_at"])
    op.create_index("ix_captures_source_status", "captures", ["source", "status"])


def downgrade() -> None:
    op.drop_index("ix_captures_source_status", table_name="captures")
    op.drop_index("ix_captures_created_at", table_name="captures")
    op.drop_index("ix_captures_status", table_name="captures")
    op.drop_index("ix_captures_node_id", table_name="captures")
    op.drop_index("ix_captures_run_id", table_name="captures")
    op.drop_index("ix_captures_deployment_id", table_name="captures")
    op.drop_table("captures")
