"""Phase 10 defences and defence_comparisons persistence tables.

Revision ID: 0007_phase10_defences
Revises: 0006_phase9_attacks
Create Date: 2026-12-10 06:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0007_phase10_defences"
down_revision = "0006_phase9_attacks"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "defences",
        sa.Column("id", sa.String(length=48), nullable=False),
        sa.Column("deployment_id", sa.String(length=48), nullable=True),
        sa.Column("run_id", sa.String(length=48), nullable=True),
        sa.Column("phase", sa.String(length=48), nullable=False, server_default="defence"),
        sa.Column("scenario_id", sa.String(length=32), nullable=False),
        sa.Column("kind", sa.String(length=48), nullable=False),
        sa.Column("origin", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("hypothesis", sa.Text(), nullable=False),
        sa.Column("target_node_ids", sa.JSON(), nullable=False),
        sa.Column("config", sa.JSON(), nullable=False),
        sa.Column("previous_state", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("mode", sa.String(length=16), nullable=False, server_default="real"),
        sa.Column("measurements", sa.JSON(), nullable=False),
        sa.Column("results", sa.JSON(), nullable=False),
        sa.Column("limitations", sa.JSON(), nullable=False),
        sa.Column("reversal_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deactivated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_defences_deployment_id", "defences", ["deployment_id"])
    op.create_index("ix_defences_run_id", "defences", ["run_id"])
    op.create_index("ix_defences_scenario_id", "defences", ["scenario_id"])
    op.create_index("ix_defences_kind", "defences", ["kind"])
    op.create_index("ix_defences_status", "defences", ["status"])
    op.create_index("ix_defences_created_at", "defences", ["created_at"])
    op.create_index("ix_defences_deployment_status", "defences", ["deployment_id", "status"])

    op.create_table(
        "defence_comparisons",
        sa.Column("id", sa.String(length=48), nullable=False),
        sa.Column("deployment_id", sa.String(length=48), nullable=True),
        sa.Column("scenario_id", sa.String(length=32), nullable=False, server_default="S29"),
        sa.Column("template_kind", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("hypothesis", sa.JSON(), nullable=False),
        sa.Column("repetitions", sa.Integer(), nullable=False),
        sa.Column("seed", sa.Integer(), nullable=False),
        sa.Column("include_defence_only", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("config", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("mode", sa.String(length=16), nullable=False, server_default="inferred"),
        sa.Column("phase_samples", sa.JSON(), nullable=False),
        sa.Column("phase_summaries", sa.JSON(), nullable=False),
        sa.Column("pairwise_stats", sa.JSON(), nullable=False),
        sa.Column("tradeoff_rows", sa.JSON(), nullable=False),
        sa.Column("conclusion", sa.JSON(), nullable=False),
        sa.Column("warnings", sa.JSON(), nullable=False),
        sa.Column("limitations", sa.JSON(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_defence_comparisons_deployment_id", "defence_comparisons", ["deployment_id"])
    op.create_index("ix_defence_comparisons_template_kind", "defence_comparisons", ["template_kind"])
    op.create_index("ix_defence_comparisons_status", "defence_comparisons", ["status"])
    op.create_index("ix_defence_comparisons_created_at", "defence_comparisons", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_defence_comparisons_created_at", table_name="defence_comparisons")
    op.drop_index("ix_defence_comparisons_status", table_name="defence_comparisons")
    op.drop_index("ix_defence_comparisons_template_kind", table_name="defence_comparisons")
    op.drop_index("ix_defence_comparisons_deployment_id", table_name="defence_comparisons")
    op.drop_table("defence_comparisons")

    op.drop_index("ix_defences_deployment_status", table_name="defences")
    op.drop_index("ix_defences_created_at", table_name="defences")
    op.drop_index("ix_defences_status", table_name="defences")
    op.drop_index("ix_defences_kind", table_name="defences")
    op.drop_index("ix_defences_scenario_id", table_name="defences")
    op.drop_index("ix_defences_run_id", table_name="defences")
    op.drop_index("ix_defences_deployment_id", table_name="defences")
    op.drop_table("defences")
