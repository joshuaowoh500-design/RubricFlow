"""Add the snapshot-driven evaluation engine.

Revision ID: 20260722_0003
Revises: 20260721_0002
Create Date: 2026-07-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "20260722_0003"
down_revision: str | None = "20260721_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

evaluation_status = postgresql.ENUM(
    "draft",
    "in_progress",
    "submitted",
    "rejected",
    name="evaluation_status",
    create_type=False,
)
criterion_type = postgresql.ENUM(
    "numeric_score",
    "single_select",
    "multi_select",
    "boolean",
    "text",
    "rejection_reason",
    name="criterion_type",
    create_type=False,
)


def timestamps() -> list[sa.Column]:
    return [
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    ]


def upgrade() -> None:
    evaluation_status.create(op.get_bind(), checkfirst=True)
    op.add_column(
        "rubrics",
        sa.Column(
            "instructions",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column(
        "rubric_criteria",
        sa.Column(
            "configuration",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )
    op.alter_column("rubrics", "instructions", server_default=None)
    op.alter_column("rubric_criteria", "configuration", server_default=None)
    op.create_unique_constraint(
        "uq_rubric_context", "rubrics", ["id", "project_id", "organization_id"]
    )
    op.create_unique_constraint("uq_task_context", "tasks", ["id", "project_id", "organization_id"])
    op.create_unique_constraint(
        "uq_assignment_context", "task_assignments", ["id", "task_id", "annotator_id"]
    )
    op.create_index(
        "ix_audit_logs_evaluation_id",
        "audit_logs",
        [sa.text("(details ->> 'evaluation_id')")],
    )

    op.create_table(
        "evaluation_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("assignment_id", sa.Uuid(), nullable=False),
        sa.Column("annotator_id", sa.Uuid(), nullable=False),
        sa.Column("rubric_id", sa.Uuid(), nullable=False),
        sa.Column("rubric_version", sa.Integer(), nullable=False),
        sa.Column("snapshot_schema_version", sa.Integer(), nullable=False),
        sa.Column("task_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("media_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("rubric_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", evaluation_status, nullable=False),
        sa.Column("lock_version", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_saved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejected_at", sa.DateTime(timezone=True), nullable=True),
        *timestamps(),
        sa.CheckConstraint("rubric_version >= 1", name="ck_evaluation_rubric_version"),
        sa.CheckConstraint(
            "snapshot_schema_version >= 1", name="ck_evaluation_snapshot_schema_version"
        ),
        sa.CheckConstraint("lock_version >= 0", name="ck_evaluation_lock_version"),
        sa.ForeignKeyConstraint(
            ["task_id", "project_id", "organization_id"],
            ["tasks.id", "tasks.project_id", "tasks.organization_id"],
            name="fk_evaluation_task_context",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["assignment_id", "task_id", "annotator_id"],
            ["task_assignments.id", "task_assignments.task_id", "task_assignments.annotator_id"],
            name="fk_evaluation_assignment_context",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["rubric_id", "project_id", "organization_id"],
            ["rubrics.id", "rubrics.project_id", "rubrics.organization_id"],
            name="fk_evaluation_rubric_context",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("assignment_id", name="uq_evaluation_assignment"),
    )
    for name, columns in (
        ("ix_evaluation_sessions_organization_id", ["organization_id"]),
        ("ix_evaluation_sessions_project_id", ["project_id"]),
        ("ix_evaluation_sessions_task_id", ["task_id"]),
        ("ix_evaluation_sessions_assignment_id", ["assignment_id"]),
        ("ix_evaluation_sessions_annotator_id", ["annotator_id"]),
        ("ix_evaluation_sessions_rubric_id", ["rubric_id"]),
        ("ix_evaluation_sessions_status", ["status"]),
        ("ix_evaluation_sessions_submitted_at", ["submitted_at"]),
        ("ix_evaluation_sessions_rejected_at", ["rejected_at"]),
        ("ix_evaluation_project_status", ["project_id", "status"]),
        ("ix_evaluation_annotator_status", ["annotator_id", "status"]),
    ):
        op.create_index(name, "evaluation_sessions", columns)

    op.create_table(
        "evaluation_responses",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("evaluation_session_id", sa.Uuid(), nullable=False),
        sa.Column("criterion_id", sa.Uuid(), nullable=False),
        sa.Column("criterion_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("response_type", criterion_type, nullable=False),
        sa.Column("numeric_value", sa.Integer(), nullable=True),
        sa.Column("boolean_value", sa.Boolean(), nullable=True),
        sa.Column("text_value", sa.Text(), nullable=True),
        sa.Column("selected_options", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        *timestamps(),
        sa.CheckConstraint(
            "(response_type = 'numeric_score' AND numeric_value IS NOT NULL "
            "AND boolean_value IS NULL AND text_value IS NULL AND selected_options IS NULL) OR "
            "(response_type = 'boolean' AND numeric_value IS NULL "
            "AND boolean_value IS NOT NULL AND text_value IS NULL "
            "AND selected_options IS NULL) OR "
            "(response_type IN ('text', 'rejection_reason') AND numeric_value IS NULL "
            "AND boolean_value IS NULL AND text_value IS NOT NULL "
            "AND selected_options IS NULL) OR "
            "(response_type = 'single_select' AND numeric_value IS NULL "
            "AND boolean_value IS NULL "
            "AND selected_options IS NOT NULL) OR "
            "(response_type = 'multi_select' AND numeric_value IS NULL "
            "AND boolean_value IS NULL AND selected_options IS NOT NULL)",
            name="ck_evaluation_response_typed_value",
        ),
        sa.ForeignKeyConstraint(
            ["evaluation_session_id"], ["evaluation_sessions.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "evaluation_session_id",
            "criterion_id",
            name="uq_evaluation_response_criterion",
        ),
    )
    op.create_index(
        "ix_evaluation_responses_evaluation_session_id",
        "evaluation_responses",
        ["evaluation_session_id"],
    )
    op.create_index(
        "ix_evaluation_response_lookup",
        "evaluation_responses",
        ["evaluation_session_id", "criterion_id"],
    )

    op.create_table(
        "evaluation_rejections",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("evaluation_session_id", sa.Uuid(), nullable=False),
        sa.Column("rejection_reason", sa.String(length=160), nullable=False),
        sa.Column("additional_comment", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["evaluation_session_id"], ["evaluation_sessions.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("evaluation_session_id"),
    )


def downgrade() -> None:
    op.drop_table("evaluation_rejections")
    op.drop_table("evaluation_responses")
    op.drop_table("evaluation_sessions")
    op.drop_index("ix_audit_logs_evaluation_id", table_name="audit_logs")
    op.drop_constraint("uq_assignment_context", "task_assignments", type_="unique")
    op.drop_constraint("uq_task_context", "tasks", type_="unique")
    op.drop_constraint("uq_rubric_context", "rubrics", type_="unique")
    op.drop_column("rubric_criteria", "configuration")
    op.drop_column("rubrics", "instructions")
    evaluation_status.drop(op.get_bind(), checkfirst=True)
