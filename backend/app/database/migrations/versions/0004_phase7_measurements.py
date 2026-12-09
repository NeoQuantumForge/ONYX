"""Phase 7 performance measurements persistence table.

Revision ID: 0004_phase7_measurements
Revises: 0003_phase6_tor_deployments
Create Date: 2026-12-09 19:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0004_phase7_measurements"
down_revision = "0003_phase6_tor_deployments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "measurements",
        sa.Column("id", sa.String(length=48), nullable=False),
        sa.Column("deployment_id", sa.String(length=48), nullable=True),
        sa.Column("run_id", sa.String(length=48), nullable=True),
        sa.Column("phase", sa.String(length=48), nullable=True),
        sa.Column("metric", sa.String(length=64), nullable=False),
        sa.Column("value", sa.Float(), nullable=False),
        sa.Column("unit", sa.String(length=24), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("mono_ns", sa.BigInteger(), nullable=False),
        sa.Column("subject", sa.JSON(), nullable=False),
        sa.Column("mode", sa.String(length=16), nullable=False),
        sa.Column("conditions_emulated", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("source", sa.String(length=96), nullable=False),
        sa.Column("method", sa.String(length=96), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_measurements_deployment_id", "measurements", ["deployment_id"])
    op.create_index("ix_measurements_metric", "measurements", ["metric"])
    op.create_index("ix_measurements_run_metric_ts", "measurements", ["run_id", "metric", "ts"])
    op.create_index("ix_measurements_dep_metric_ts", "measurements", ["deployment_id", "metric", "ts"])


def downgrade() -> None:
    op.drop_index("ix_measurements_dep_metric_ts", table_name="measurements")
    op.drop_index("ix_measurements_run_metric_ts", table_name="measurements")
    op.drop_index("ix_measurements_metric", table_name="measurements")
    op.drop_index("ix_measurements_deployment_id", table_name="measurements")
    op.drop_table("measurements")
