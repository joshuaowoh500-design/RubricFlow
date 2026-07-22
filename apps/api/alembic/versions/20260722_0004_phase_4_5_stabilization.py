"""Add rubric publishing and project completion policies.

Revision ID: 20260722_0004
Revises: 20260722_0003
Create Date: 2026-07-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "20260722_0004"
down_revision: str | None = "20260722_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

rubric_status = postgresql.ENUM(
    "draft",
    "published",
    "archived",
    name="rubric_status",
    create_type=False,
)
completion_policy = postgresql.ENUM(
    "all_assigned",
    "minimum_required",
    "first_valid_submission",
    name="completion_policy",
    create_type=False,
)
phase_four_task_status = postgresql.ENUM(
    "pending",
    "assigned",
    "in_progress",
    "completed",
    "cancelled",
    name="task_status",
    create_type=False,
)


def upgrade() -> None:
    bind = op.get_bind()
    rubric_status.create(bind, checkfirst=True)
    completion_policy.create(bind, checkfirst=True)
    op.execute(
        "ALTER TYPE task_status ADD VALUE IF NOT EXISTS 'awaiting_review' AFTER 'in_progress'"
    )

    op.add_column(
        "projects",
        sa.Column(
            "required_annotations_per_task",
            sa.Integer(),
            server_default=sa.text("1"),
            nullable=False,
        ),
    )
    op.add_column(
        "projects",
        sa.Column(
            "review_required",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
    )
    op.add_column(
        "projects",
        sa.Column(
            "completion_policy",
            completion_policy,
            server_default=sa.text("'all_assigned'"),
            nullable=False,
        ),
    )
    op.add_column(
        "projects",
        sa.Column(
            "rejected_evaluations_count_as_valid",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )
    op.create_check_constraint(
        "ck_project_required_annotations_positive",
        "projects",
        "required_annotations_per_task >= 1",
    )

    op.add_column(
        "rubrics",
        sa.Column(
            "status",
            rubric_status,
            server_default=sa.text("'draft'"),
            nullable=False,
        ),
    )
    op.execute(
        "UPDATE rubrics SET status = CASE WHEN is_active "
        "THEN 'published'::rubric_status ELSE 'archived'::rubric_status END"
    )
    op.create_index("ix_rubrics_status", "rubrics", ["status"])
    op.drop_column("rubrics", "is_active")


def downgrade() -> None:
    bind = op.get_bind()
    op.add_column(
        "rubrics",
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
    )
    op.execute("UPDATE rubrics SET is_active = (status = 'published')")
    op.drop_index("ix_rubrics_status", table_name="rubrics")
    op.drop_column("rubrics", "status")

    op.drop_constraint(
        "ck_project_required_annotations_positive",
        "projects",
        type_="check",
    )
    op.drop_column("projects", "rejected_evaluations_count_as_valid")
    op.drop_column("projects", "completion_policy")
    op.drop_column("projects", "review_required")
    op.drop_column("projects", "required_annotations_per_task")
    completion_policy.drop(bind, checkfirst=True)
    rubric_status.drop(bind, checkfirst=True)

    # PostgreSQL cannot remove one enum value in place. Map the new state to a
    # safe Phase Four terminal state, then rebuild the type without it.
    op.execute("UPDATE tasks SET status = 'completed' WHERE status = 'awaiting_review'")
    op.execute("ALTER TYPE task_status RENAME TO task_status_phase_4_5")
    phase_four_task_status.create(bind, checkfirst=False)
    op.execute(
        "ALTER TABLE tasks ALTER COLUMN status TYPE task_status USING status::text::task_status"
    )
    op.execute("DROP TYPE task_status_phase_4_5")
