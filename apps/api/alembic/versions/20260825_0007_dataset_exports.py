"""Add immutable dataset export jobs and artifacts.

Revision ID: 20260825_0007
Revises: 20260724_0006
Create Date: 2026-08-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "20260825_0007"
down_revision: str | None = "20260724_0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "dataset_exports",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("requested_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("format", sa.String(length=16), nullable=False),
        sa.Column("schema_version", sa.String(length=16), nullable=False),
        sa.Column("filters_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("total_records", sa.Integer(), nullable=False),
        sa.Column("exported_records", sa.Integer(), nullable=False),
        sa.Column("artifact_content", sa.LargeBinary(), nullable=True),
        sa.Column("artifact_filename", sa.String(length=255), nullable=True),
        sa.Column("artifact_size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("checksum_algorithm", sa.String(length=16), nullable=True),
        sa.Column("checksum", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failure_reason", sa.String(length=500), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending', 'processing', 'completed', 'failed')",
            name="ck_dataset_export_status",
        ),
        sa.CheckConstraint("format = 'jsonl'", name="ck_dataset_export_format"),
        sa.CheckConstraint(
            "total_records >= 0 AND exported_records >= 0",
            name="ck_dataset_export_record_counts",
        ),
        sa.CheckConstraint(
            "(status = 'completed' AND completed_at IS NOT NULL "
            "AND artifact_content IS NOT NULL AND artifact_filename IS NOT NULL "
            "AND checksum_algorithm IS NOT NULL AND checksum IS NOT NULL "
            "AND failure_reason IS NULL) OR "
            "(status = 'failed' AND failed_at IS NOT NULL AND failure_reason IS NOT NULL "
            "AND completed_at IS NULL AND artifact_content IS NULL) OR "
            "(status IN ('pending', 'processing') AND completed_at IS NULL "
            "AND failed_at IS NULL AND artifact_content IS NULL)",
            name="ck_dataset_export_lifecycle",
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "organization_id"],
            ["projects.id", "projects.organization_id"],
            name="fk_dataset_export_project_organization",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["requested_by_user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_dataset_exports_organization_id", "dataset_exports", ["organization_id"])
    op.create_index("ix_dataset_exports_project_id", "dataset_exports", ["project_id"])
    op.create_index(
        "ix_dataset_exports_requested_by_user_id", "dataset_exports", ["requested_by_user_id"]
    )
    op.create_index("ix_dataset_exports_status", "dataset_exports", ["status"])
    op.create_index("ix_dataset_exports_created_at", "dataset_exports", ["created_at"])
    op.create_index(
        "ix_dataset_export_project_created",
        "dataset_exports",
        ["project_id", "created_at", "id"],
    )
    op.execute(
        """
        CREATE FUNCTION prevent_completed_dataset_export_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $trigger$
        BEGIN
            IF OLD.status = 'completed' AND NEW IS DISTINCT FROM OLD THEN
                RAISE EXCEPTION 'Completed dataset exports are immutable';
            END IF;
            RETURN NEW;
        END;
        $trigger$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_dataset_exports_completed_immutable
        BEFORE UPDATE ON dataset_exports
        FOR EACH ROW
        EXECUTE FUNCTION prevent_completed_dataset_export_mutation();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_dataset_exports_completed_immutable ON dataset_exports")
    op.execute("DROP FUNCTION IF EXISTS prevent_completed_dataset_export_mutation()")
    op.drop_index("ix_dataset_export_project_created", table_name="dataset_exports")
    op.drop_index("ix_dataset_exports_created_at", table_name="dataset_exports")
    op.drop_index("ix_dataset_exports_status", table_name="dataset_exports")
    op.drop_index("ix_dataset_exports_requested_by_user_id", table_name="dataset_exports")
    op.drop_index("ix_dataset_exports_project_id", table_name="dataset_exports")
    op.drop_index("ix_dataset_exports_organization_id", table_name="dataset_exports")
    op.drop_table("dataset_exports")
