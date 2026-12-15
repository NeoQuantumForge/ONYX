"""Phase 12 Experiment Management, Runs, Comparisons, and Reports tables.

Revision ID: 0009_phase12_experiments_reports
Revises: 0008_phase11_research
Create Date: 2026-12-15 07:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0009_phase12_experiments_reports"
down_revision = "0008_phase11_research"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "experiments",
        sa.Column("id", sa.String(length=48), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("objective", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("catalogue_ref", sa.String(length=96), nullable=True),
        sa.Column("topology_id", sa.String(length=48), nullable=False),
        sa.Column("topology_revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("adversary_profile_id", sa.String(length=64), nullable=True),
        sa.Column("resource_profile", sa.String(length=24), nullable=False, server_default="lightweight"),
        sa.Column("seed", sa.Integer(), nullable=False, server_default="424242"),
        sa.Column("repetitions", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="draft"),
        sa.Column("definition", sa.JSON(), nullable=False),
        sa.Column("definition_sha256", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_experiments_catalogue_ref", "experiments", ["catalogue_ref"])
    op.create_index("ix_experiments_topology_id", "experiments", ["topology_id"])
    op.create_index("ix_experiments_status", "experiments", ["status"])
    op.create_index("ix_experiments_created_at", "experiments", ["created_at"])

    op.create_table(
        "experiment_versions",
        sa.Column("experiment_id", sa.String(length=48), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("definition", sa.JSON(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("change_note", sa.String(length=256), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["experiment_id"], ["experiments.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("experiment_id", "version"),
    )

    op.create_table(
        "runs",
        sa.Column("id", sa.String(length=48), nullable=False),
        sa.Column("experiment_id", sa.String(length=48), nullable=False),
        sa.Column("experiment_version", sa.Integer(), nullable=False),
        sa.Column("batch_id", sa.String(length=48), nullable=True),
        sa.Column("parent_run_id", sa.String(length=48), nullable=True),
        sa.Column("repetition", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("total_repetitions", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("seed", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=36), nullable=False, server_default="queued"),
        sa.Column("current_phase", sa.String(length=64), nullable=True),
        sa.Column("deployment_id", sa.String(length=48), nullable=True),
        sa.Column("environment", sa.JSON(), nullable=False),
        sa.Column("preflight", sa.JSON(), nullable=True),
        sa.Column("phase_windows", sa.JSON(), nullable=False),
        sa.Column("artifacts", sa.JSON(), nullable=False),
        sa.Column("summary", sa.JSON(), nullable=False),
        sa.Column("cleanup_status", sa.String(length=24), nullable=False, server_default="pending"),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("scheduled_for", sa.DateTime(timezone=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["experiment_id"], ["experiments.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_runs_experiment_id", "runs", ["experiment_id"])
    op.create_index("ix_runs_batch_id", "runs", ["batch_id"])
    op.create_index("ix_runs_status", "runs", ["status"])
    op.create_index("ix_runs_deployment_id", "runs", ["deployment_id"])
    op.create_index("ix_runs_created_at", "runs", ["created_at"])
    op.create_index("ix_runs_exp_status", "runs", ["experiment_id", "status"])

    op.create_table(
        "experiment_comparisons",
        sa.Column("id", sa.String(length=48), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("run_ids", sa.JSON(), nullable=False),
        sa.Column("experiment_ids", sa.JSON(), nullable=False),
        sa.Column("metrics", sa.JSON(), nullable=False),
        sa.Column("seed", sa.Integer(), nullable=False, server_default="424242"),
        sa.Column("mode", sa.String(length=16), nullable=False, server_default="inferred"),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_experiment_comparisons_created_at", "experiment_comparisons", ["created_at"])

    op.create_table(
        "reports",
        sa.Column("id", sa.String(length=48), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("run_ids", sa.JSON(), nullable=False),
        sa.Column("comparison_id", sa.String(length=48), nullable=True),
        sa.Column("format", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="queued"),
        sa.Column("path", sa.String(length=512), nullable=False, server_default=""),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("sha256", sa.String(length=64), nullable=True),
        sa.Column("schema_version", sa.String(length=32), nullable=False, server_default="1.0.0"),
        sa.Column("sections_included", sa.JSON(), nullable=False),
        sa.Column("pcap_bundle", sa.JSON(), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_reports_format", "reports", ["format"])
    op.create_index("ix_reports_status", "reports", ["status"])
    op.create_index("ix_reports_created_at", "reports", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_reports_created_at", table_name="reports")
    op.drop_index("ix_reports_status", table_name="reports")
    op.drop_index("ix_reports_format", table_name="reports")
    op.drop_table("reports")

    op.drop_index("ix_experiment_comparisons_created_at", table_name="experiment_comparisons")
    op.drop_table("experiment_comparisons")

    op.drop_index("ix_runs_exp_status", table_name="runs")
    op.drop_index("ix_runs_created_at", table_name="runs")
    op.drop_index("ix_runs_deployment_id", table_name="runs")
    op.drop_index("ix_runs_status", table_name="runs")
    op.drop_index("ix_runs_batch_id", table_name="runs")
    op.drop_index("ix_runs_experiment_id", table_name="runs")
    op.drop_table("runs")

    op.drop_table("experiment_versions")

    op.drop_index("ix_experiments_created_at", table_name="experiments")
    op.drop_index("ix_experiments_status", table_name="experiments")
    op.drop_index("ix_experiments_topology_id", table_name="experiments")
    op.drop_index("ix_experiments_catalogue_ref", table_name="experiments")
    op.drop_table("experiments")
