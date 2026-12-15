"""Phase 11 Research Engine analysis_jobs and analysis_results persistence tables.

Revision ID: 0008_phase11_research
Revises: 0007_phase10_defences
Create Date: 2026-12-15 06:15:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0008_phase11_research"
down_revision = "0007_phase10_defences"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "analysis_jobs",
        sa.Column("id", sa.String(length=48), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("deployment_id", sa.String(length=48), nullable=True),
        sa.Column("run_id", sa.String(length=48), nullable=True),
        sa.Column("adversary_profile_id", sa.String(length=64), nullable=True),
        sa.Column("inputs", sa.JSON(), nullable=False),
        sa.Column("input_manifest_sha256", sa.String(length=64), nullable=False),
        sa.Column("params", sa.JSON(), nullable=False),
        sa.Column("seed", sa.Integer(), nullable=False),
        sa.Column("result_id", sa.String(length=48), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_analysis_jobs_kind", "analysis_jobs", ["kind"])
    op.create_index("ix_analysis_jobs_status", "analysis_jobs", ["status"])
    op.create_index("ix_analysis_jobs_deployment_id", "analysis_jobs", ["deployment_id"])
    op.create_index("ix_analysis_jobs_run_id", "analysis_jobs", ["run_id"])
    op.create_index("ix_analysis_jobs_input_manifest_sha256", "analysis_jobs", ["input_manifest_sha256"])
    op.create_index("ix_analysis_jobs_result_id", "analysis_jobs", ["result_id"])
    op.create_index("ix_analysis_jobs_created_at", "analysis_jobs", ["created_at"])

    op.create_table(
        "analysis_results",
        sa.Column("id", sa.String(length=48), nullable=False),
        sa.Column("job_id", sa.String(length=48), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("mode", sa.String(length=16), nullable=False, server_default="inferred"),
        sa.Column("inputs", sa.JSON(), nullable=False),
        sa.Column("input_manifest_sha256", sa.String(length=64), nullable=False),
        sa.Column("params", sa.JSON(), nullable=False),
        sa.Column("seed", sa.Integer(), nullable=False),
        sa.Column("environment", sa.JSON(), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("limitations", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["analysis_jobs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_analysis_results_job_id", "analysis_results", ["job_id"])
    op.create_index("ix_analysis_results_kind", "analysis_results", ["kind"])
    op.create_index(
        "ix_analysis_results_input_manifest_sha256", "analysis_results", ["input_manifest_sha256"]
    )
    op.create_index("ix_analysis_results_created_at", "analysis_results", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_analysis_results_created_at", table_name="analysis_results")
    op.drop_index("ix_analysis_results_input_manifest_sha256", table_name="analysis_results")
    op.drop_index("ix_analysis_results_kind", table_name="analysis_results")
    op.drop_index("ix_analysis_results_job_id", table_name="analysis_results")
    op.drop_table("analysis_results")

    op.drop_index("ix_analysis_jobs_created_at", table_name="analysis_jobs")
    op.drop_index("ix_analysis_jobs_result_id", table_name="analysis_jobs")
    op.drop_index("ix_analysis_jobs_input_manifest_sha256", table_name="analysis_jobs")
    op.drop_index("ix_analysis_jobs_run_id", table_name="analysis_jobs")
    op.drop_index("ix_analysis_jobs_deployment_id", table_name="analysis_jobs")
    op.drop_index("ix_analysis_jobs_status", table_name="analysis_jobs")
    op.drop_index("ix_analysis_jobs_kind", table_name="analysis_jobs")
    op.drop_table("analysis_jobs")
