"""Phase 9 adversary_profiles and attacks persistence tables.

Revision ID: 0006_phase9_attacks
Revises: 0005_phase8_captures
Create Date: 2026-12-10 04:30:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0006_phase9_attacks"
down_revision = "0005_phase8_captures"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "adversary_profiles",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("document", sa.JSON(), nullable=False),
        sa.Column("builtin", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "attacks",
        sa.Column("id", sa.String(length=48), nullable=False),
        sa.Column("deployment_id", sa.String(length=48), nullable=True),
        sa.Column("run_id", sa.String(length=48), nullable=True),
        sa.Column("phase", sa.String(length=48), nullable=False, server_default="attack"),
        sa.Column("scenario_id", sa.String(length=32), nullable=False),
        sa.Column("kind", sa.String(length=48), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("objective", sa.Text(), nullable=False),
        sa.Column("adversary_profile_id", sa.String(length=64), nullable=True),
        sa.Column("config", sa.JSON(), nullable=False),
        sa.Column("safety_validation", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("mode", sa.String(length=16), nullable=False, server_default="real"),
        sa.Column("observations", sa.JSON(), nullable=False),
        sa.Column("measurements", sa.JSON(), nullable=False),
        sa.Column("results", sa.JSON(), nullable=False),
        sa.Column("limitations", sa.JSON(), nullable=False),
        sa.Column("watchdog_tripped", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("watchdog_reason", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_attacks_deployment_id", "attacks", ["deployment_id"])
    op.create_index("ix_attacks_run_id", "attacks", ["run_id"])
    op.create_index("ix_attacks_scenario_id", "attacks", ["scenario_id"])
    op.create_index("ix_attacks_kind", "attacks", ["kind"])
    op.create_index("ix_attacks_status", "attacks", ["status"])
    op.create_index("ix_attacks_created_at", "attacks", ["created_at"])
    op.create_index("ix_attacks_deployment_status", "attacks", ["deployment_id", "status"])


def downgrade() -> None:
    op.drop_index("ix_attacks_deployment_status", table_name="attacks")
    op.drop_index("ix_attacks_created_at", table_name="attacks")
    op.drop_index("ix_attacks_status", table_name="attacks")
    op.drop_index("ix_attacks_kind", table_name="attacks")
    op.drop_index("ix_attacks_scenario_id", table_name="attacks")
    op.drop_index("ix_attacks_run_id", table_name="attacks")
    op.drop_index("ix_attacks_deployment_id", table_name="attacks")
    op.drop_table("attacks")
    op.drop_table("adversary_profiles")
