"""Phase 4 Network Architect schema: topologies, nodes, links, topology_revisions.

Revision ID: 0002_phase4_topologies
Revises: 0001_phase1_foundation
Create Date: 2026-12-09 01:15:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.database.engine import UTCDateTime

revision: str = "0002_phase4_topologies"
down_revision: str | None = "0001_phase1_foundation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "topologies",
        sa.Column("id", sa.String(length=48), primary_key=True),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("tor_backend", sa.String(length=24), nullable=False, server_default="namespaced"),
        sa.Column("lab_cidr", sa.String(length=32), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("updated_at", UTCDateTime(), nullable=False),
    )

    op.create_table(
        "nodes",
        sa.Column("id", sa.String(length=48), primary_key=True),
        sa.Column(
            "topology_id",
            sa.String(length=48),
            sa.ForeignKey("topologies.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("kind", sa.String(length=48), nullable=False),
        sa.Column("execution", sa.String(length=24), nullable=False),
        sa.Column("config", sa.JSON(), nullable=False),
        sa.Column("layout", sa.JSON(), nullable=False),
        sa.Column("tags", sa.JSON(), nullable=False),
        sa.Column("adversary_profile_id", sa.String(length=48), nullable=True),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("updated_at", UTCDateTime(), nullable=False),
    )
    op.create_index("ix_nodes_topology_id", "nodes", ["topology_id"])
    op.create_index("ix_nodes_topology_name", "nodes", ["topology_id", "name"])

    op.create_table(
        "links",
        sa.Column("id", sa.String(length=48), primary_key=True),
        sa.Column(
            "topology_id",
            sa.String(length=48),
            sa.ForeignKey("topologies.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "a_node_id",
            sa.String(length=48),
            sa.ForeignKey("nodes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "b_node_id",
            sa.String(length=48),
            sa.ForeignKey("nodes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(length=24), nullable=False, server_default="wan"),
        sa.Column("conditions", sa.JSON(), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("updated_at", UTCDateTime(), nullable=False),
    )
    op.create_index("ix_links_topology_id", "links", ["topology_id"])

    op.create_table(
        "topology_revisions",
        sa.Column(
            "topology_id",
            sa.String(length=48),
            sa.ForeignKey("topologies.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("revision", sa.Integer(), primary_key=True),
        sa.Column("label", sa.String(length=128), nullable=True),
        sa.Column("document", sa.JSON(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("topology_revisions")
    op.drop_index("ix_links_topology_id", table_name="links")
    op.drop_table("links")
    op.drop_index("ix_nodes_topology_name", table_name="nodes")
    op.drop_index("ix_nodes_topology_id", table_name="nodes")
    op.drop_table("nodes")
    op.drop_table("topologies")
