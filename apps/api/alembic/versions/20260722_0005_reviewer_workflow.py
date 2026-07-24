"""Add the Phase Five reviewer workflow.

Revision ID: 20260722_0005
Revises: 20260722_0004
Create Date: 2026-07-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "20260722_0005"
down_revision: str | None = "20260722_0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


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
    op.execute("ALTER TYPE user_role ADD VALUE IF NOT EXISTS 'reviewer'")
    op.execute("ALTER TYPE membership_role ADD VALUE IF NOT EXISTS 'reviewer'")
    op.execute("ALTER TYPE task_status ADD VALUE IF NOT EXISTS 'returned' AFTER 'awaiting_review'")
    op.add_column(
        "refresh_tokens",
        sa.Column(
            "last_activity_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=True,
        ),
    )
    op.execute(
        "UPDATE refresh_tokens SET last_activity_at = COALESCE(last_used_at, created_at, now())"
    )
    op.alter_column("refresh_tokens", "last_activity_at", nullable=False)
    op.create_unique_constraint(
        "uq_evaluation_review_context",
        "evaluation_sessions",
        ["id", "organization_id", "project_id", "task_id", "annotator_id"],
    )

    op.create_table(
        "review_assignments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("evaluation_id", sa.Uuid(), nullable=False),
        sa.Column("annotator_id", sa.Uuid(), nullable=False),
        sa.Column("reviewer_id", sa.Uuid(), nullable=False),
        sa.Column("assigned_by_id", sa.Uuid(), nullable=True),
        sa.Column("assignment_method", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("decision", sa.String(length=24), nullable=True),
        sa.Column("lock_version", sa.Integer(), nullable=False),
        sa.Column(
            "evaluation_snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "assigned_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("submission_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        *timestamps(),
        sa.CheckConstraint("reviewer_id <> annotator_id", name="ck_review_assignment_separation"),
        sa.CheckConstraint(
            "assignment_method IN ('manual', 'automatic')",
            name="ck_review_assignment_method",
        ),
        sa.CheckConstraint(
            "status IN ('assigned', 'in_progress', 'completed', 'cancelled')",
            name="ck_review_assignment_status",
        ),
        sa.CheckConstraint(
            "decision IS NULL OR decision IN ('approved', 'rejected', 'returned')",
            name="ck_review_assignment_decision",
        ),
        sa.CheckConstraint(
            "(status IN ('assigned', 'in_progress') AND decision IS NULL "
            "AND completed_at IS NULL) OR "
            "(status = 'completed' AND decision IS NOT NULL AND completed_at IS NOT NULL) OR "
            "(status = 'cancelled' AND decision IS NULL AND completed_at IS NULL)",
            name="ck_review_assignment_lifecycle",
        ),
        sa.CheckConstraint(
            "status <> 'in_progress' OR started_at IS NOT NULL",
            name="ck_review_assignment_started",
        ),
        sa.CheckConstraint("lock_version >= 0", name="ck_review_assignment_lock_version"),
        sa.ForeignKeyConstraint(["annotator_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["reviewer_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["assigned_by_id"], ["users.id"]),
        sa.ForeignKeyConstraint(
            ["evaluation_id", "organization_id", "project_id", "task_id", "annotator_id"],
            [
                "evaluation_sessions.id",
                "evaluation_sessions.organization_id",
                "evaluation_sessions.project_id",
                "evaluation_sessions.task_id",
                "evaluation_sessions.annotator_id",
            ],
            name="fk_review_assignment_evaluation_context",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("id", "reviewer_id", name="uq_review_assignment_reviewer"),
    )
    for name, columns in (
        ("ix_review_assignments_organization_id", ["organization_id"]),
        ("ix_review_assignments_project_id", ["project_id"]),
        ("ix_review_assignments_task_id", ["task_id"]),
        ("ix_review_assignments_evaluation_id", ["evaluation_id"]),
        ("ix_review_assignments_reviewer_id", ["reviewer_id"]),
        ("ix_review_reviewer_status", ["reviewer_id", "status"]),
        ("ix_review_project_status", ["project_id", "status"]),
        ("ix_review_task_decision", ["task_id", "decision"]),
    ):
        op.create_index(name, "review_assignments", columns)
    op.create_index(
        "uq_active_review_assignment",
        "review_assignments",
        ["evaluation_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('assigned', 'in_progress')"),
    )
    op.create_index(
        "uq_terminal_review_outcome",
        "review_assignments",
        ["evaluation_id"],
        unique=True,
        postgresql_where=sa.text("status = 'completed' AND decision IN ('approved', 'rejected')"),
    )

    op.create_table(
        "review_comments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("review_assignment_id", sa.Uuid(), nullable=False),
        sa.Column("author_id", sa.Uuid(), nullable=False),
        sa.Column("criterion_id", sa.Uuid(), nullable=True),
        sa.Column("comment", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("length(trim(comment)) > 0", name="ck_review_comment_not_blank"),
        sa.ForeignKeyConstraint(["author_id"], ["users.id"]),
        sa.ForeignKeyConstraint(
            ["review_assignment_id", "author_id"],
            ["review_assignments.id", "review_assignments.reviewer_id"],
            name="fk_review_comment_author",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_review_comments_review_assignment_id",
        "review_comments",
        ["review_assignment_id"],
    )
    op.create_index(
        "ix_review_comment_assignment_criterion",
        "review_comments",
        ["review_assignment_id", "criterion_id"],
    )

    op.create_table(
        "review_history",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("review_assignment_id", sa.Uuid(), nullable=False),
        sa.Column("reviewer_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(length=32), nullable=False),
        sa.Column("previous_status", sa.String(length=32), nullable=True),
        sa.Column("new_status", sa.String(length=32), nullable=False),
        sa.Column(
            "comments_snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "action IN ('assigned', 'started', 'approved', 'rejected', 'returned', 'cancelled')",
            name="ck_review_history_action",
        ),
        sa.ForeignKeyConstraint(["reviewer_id"], ["users.id"]),
        sa.ForeignKeyConstraint(
            ["review_assignment_id", "reviewer_id"],
            ["review_assignments.id", "review_assignments.reviewer_id"],
            name="fk_review_history_reviewer",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_review_history_review_assignment_id",
        "review_history",
        ["review_assignment_id"],
    )
    op.create_index(
        "ix_review_history_assignment_created",
        "review_history",
        ["review_assignment_id", "created_at"],
    )


def _rebuild_enum(name: str, table: str, column: str, values: tuple[str, ...]) -> None:
    old_name = f"{name}_phase_5"
    op.execute(f"ALTER TYPE {name} RENAME TO {old_name}")
    postgresql.ENUM(*values, name=name, create_type=False).create(op.get_bind(), checkfirst=False)
    op.execute(
        f"ALTER TABLE {table} ALTER COLUMN {column} TYPE {name} USING {column}::text::{name}"
    )
    op.execute(f"DROP TYPE {old_name}")


def downgrade() -> None:
    op.drop_table("review_history")
    op.drop_table("review_comments")
    op.drop_table("review_assignments")
    op.drop_constraint("uq_evaluation_review_context", "evaluation_sessions", type_="unique")
    op.drop_column("refresh_tokens", "last_activity_at")

    # Preserve identities while making them safe for the pre-Phase-Five role
    # model. Deactivation prevents a former reviewer from gaining annotator
    # access merely because PostgreSQL cannot retain the reviewer enum value.
    op.execute(
        "UPDATE organization_memberships SET membership_role = 'annotator', is_active = false "
        "WHERE membership_role = 'reviewer'"
    )
    op.execute("UPDATE users SET role = 'annotator', is_active = false WHERE role = 'reviewer'")
    op.execute("UPDATE tasks SET status = 'assigned' WHERE status = 'returned'")
    _rebuild_enum("user_role", "users", "role", ("admin", "annotator"))
    _rebuild_enum(
        "membership_role",
        "organization_memberships",
        "membership_role",
        ("owner", "admin", "annotator"),
    )
    _rebuild_enum(
        "task_status",
        "tasks",
        "status",
        (
            "pending",
            "assigned",
            "in_progress",
            "awaiting_review",
            "completed",
            "cancelled",
        ),
    )
