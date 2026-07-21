"""Add organizations, projects, rubrics, tasks, and assignments.

Revision ID: 20260721_0002
Revises: 20260721_0001
Create Date: 2026-07-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "20260721_0002"
down_revision: str | None = "20260721_0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

membership_role = postgresql.ENUM(
    "owner", "admin", "annotator", name="membership_role", create_type=False
)
project_status = postgresql.ENUM(
    "draft", "active", "paused", "completed", "archived", name="project_status", create_type=False
)
project_type = postgresql.ENUM(
    "text_evaluation",
    "image_evaluation",
    "audio_evaluation",
    "video_evaluation",
    "multimodal_evaluation",
    "translation_evaluation",
    "search_quality",
    "safety_evaluation",
    "preference_evaluation",
    name="project_type",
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
batch_status = postgresql.ENUM(
    "draft", "active", "completed", "archived", name="batch_status", create_type=False
)
task_status = postgresql.ENUM(
    "pending",
    "assigned",
    "in_progress",
    "completed",
    "cancelled",
    name="task_status",
    create_type=False,
)
assignment_status = postgresql.ENUM(
    "assigned",
    "in_progress",
    "submitted",
    "returned",
    "approved",
    "cancelled",
    "expired",
    name="assignment_status",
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
    bind = op.get_bind()
    for enum_type in (
        membership_role,
        project_status,
        project_type,
        criterion_type,
        batch_status,
        task_status,
        assignment_status,
    ):
        enum_type.create(bind, checkfirst=True)

    op.create_table(
        "organizations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("slug", sa.String(length=80), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_by_id", sa.Uuid(), nullable=False),
        *timestamps(),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_organizations_slug", "organizations", ["slug"], unique=True)

    op.create_table(
        "organization_memberships",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("membership_role", membership_role, nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "user_id", name="uq_org_membership_user"),
    )
    op.create_index(
        "ix_organization_memberships_organization_id",
        "organization_memberships",
        ["organization_id"],
    )
    op.create_index("ix_organization_memberships_user_id", "organization_memberships", ["user_id"])

    op.create_table(
        "projects",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("slug", sa.String(length=80), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("project_type", project_type, nullable=False),
        sa.Column("status", project_status, nullable=False),
        sa.Column("created_by_id", sa.Uuid(), nullable=False),
        *timestamps(),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("id", "organization_id", name="uq_project_id_organization"),
        sa.UniqueConstraint("organization_id", "slug", name="uq_project_org_slug"),
    )
    op.create_index("ix_projects_organization_id", "projects", ["organization_id"])
    op.create_index("ix_projects_status", "projects", ["status"])

    op.create_table(
        "rubrics",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_by_id", sa.Uuid(), nullable=False),
        *timestamps(),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["project_id", "organization_id"],
            ["projects.id", "projects.organization_id"],
            name="fk_rubric_project_organization",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint("version >= 1", name="ck_rubric_version_positive"),
        sa.UniqueConstraint("project_id", "version", name="uq_rubric_project_version"),
    )
    op.create_index("ix_rubrics_organization_id", "rubrics", ["organization_id"])
    op.create_index("ix_rubrics_project_id", "rubrics", ["project_id"])

    op.create_table(
        "rubric_criteria",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("rubric_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("display_order", sa.Integer(), nullable=False),
        sa.Column("criterion_type", criterion_type, nullable=False),
        sa.Column("is_required", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("minimum_score", sa.Integer(), nullable=True),
        sa.Column("maximum_score", sa.Integer(), nullable=True),
        sa.Column("allowed_options", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        *timestamps(),
        sa.CheckConstraint(
            "minimum_score IS NULL OR maximum_score IS NULL OR minimum_score <= maximum_score",
            name="ck_criterion_score_range",
        ),
        sa.CheckConstraint("display_order >= 0", name="ck_criterion_display_order_nonnegative"),
        sa.ForeignKeyConstraint(["rubric_id"], ["rubrics.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("rubric_id", "display_order", name="uq_criterion_rubric_order"),
    )
    op.create_index("ix_rubric_criteria_rubric_id", "rubric_criteria", ["rubric_id"])

    op.create_table(
        "task_batches",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("status", batch_status, nullable=False),
        sa.Column("created_by_id", sa.Uuid(), nullable=False),
        *timestamps(),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("id", "project_id", name="uq_task_batch_id_project"),
    )
    op.create_index("ix_task_batches_project_id", "task_batches", ["project_id"])

    op.create_table(
        "tasks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("batch_id", sa.Uuid(), nullable=True),
        sa.Column("external_id", sa.String(length=160), nullable=False),
        sa.Column("task_type", sa.String(length=80), nullable=False),
        sa.Column("source_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", task_status, nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False),
        sa.Column("created_by_id", sa.Uuid(), nullable=False),
        *timestamps(),
        sa.CheckConstraint("priority >= 0", name="ck_task_priority_nonnegative"),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["project_id", "organization_id"],
            ["projects.id", "projects.organization_id"],
            name="fk_task_project_organization",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["batch_id", "project_id"],
            ["task_batches.id", "task_batches.project_id"],
            name="fk_task_batch_project",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", "external_id", name="uq_task_project_external_id"),
    )
    for name, columns in (
        ("ix_tasks_organization_id", ["organization_id"]),
        ("ix_tasks_project_id", ["project_id"]),
        ("ix_tasks_batch_id", ["batch_id"]),
        ("ix_tasks_external_id", ["external_id"]),
        ("ix_tasks_status", ["status"]),
        ("ix_tasks_priority", ["priority"]),
    ):
        op.create_index(name, "tasks", columns)

    op.create_table(
        "task_assignments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("annotator_id", sa.Uuid(), nullable=False),
        sa.Column("assigned_by_id", sa.Uuid(), nullable=False),
        sa.Column("status", assignment_status, nullable=False),
        sa.Column(
            "assigned_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        *timestamps(),
        sa.ForeignKeyConstraint(["annotator_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["assigned_by_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["task_id"], ["tasks.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_task_assignments_task_id", "task_assignments", ["task_id"])
    op.create_index("ix_task_assignments_annotator_id", "task_assignments", ["annotator_id"])
    op.create_index("ix_task_assignments_status", "task_assignments", ["status"])
    op.create_index("ix_task_assignments_expires_at", "task_assignments", ["expires_at"])
    op.create_index(
        "ix_assignment_annotator_status", "task_assignments", ["annotator_id", "status"]
    )
    op.create_index(
        "uq_active_task_annotator_assignment",
        "task_assignments",
        ["task_id", "annotator_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('assigned', 'in_progress', 'returned')"),
    )


def downgrade() -> None:
    op.drop_table("task_assignments")
    op.drop_table("tasks")
    op.drop_table("task_batches")
    op.drop_table("rubric_criteria")
    op.drop_table("rubrics")
    op.drop_table("projects")
    op.drop_table("organization_memberships")
    op.drop_table("organizations")
    bind = op.get_bind()
    for enum_type in (
        assignment_status,
        task_status,
        batch_status,
        criterion_type,
        project_type,
        project_status,
        membership_role,
    ):
        enum_type.drop(bind, checkfirst=True)
