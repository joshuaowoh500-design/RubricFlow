"""Add workforce identities and project memberships.

Revision ID: 20260724_0006
Revises: 20260722_0005
Create Date: 2026-07-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "20260724_0006"
down_revision: str | None = "20260722_0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

project_membership_role = postgresql.ENUM(
    "admin",
    "annotator",
    "reviewer",
    name="project_membership_role",
    create_type=False,
)


def upgrade() -> None:
    op.add_column("users", sa.Column("display_name", sa.String(length=160), nullable=True))
    op.add_column("users", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE users SET display_name = username WHERE display_name IS NULL")
    op.alter_column("users", "display_name", nullable=False)
    op.create_index("ix_users_deleted_at", "users", ["deleted_at"])

    project_membership_role.create(op.get_bind(), checkfirst=True)
    op.create_table(
        "project_memberships",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("project_role", project_membership_role, nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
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
        sa.ForeignKeyConstraint(
            ["project_id", "organization_id"],
            ["projects.id", "projects.organization_id"],
            name="fk_project_membership_project_organization",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "user_id"],
            ["organization_memberships.organization_id", "organization_memberships.user_id"],
            name="fk_project_membership_organization_member",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", "user_id", name="uq_project_membership_user"),
    )
    op.create_index(
        "ix_project_memberships_organization_id",
        "project_memberships",
        ["organization_id"],
    )
    op.create_index(
        "ix_project_memberships_project_id",
        "project_memberships",
        ["project_id"],
    )
    op.create_index(
        "ix_project_memberships_user_id",
        "project_memberships",
        ["user_id"],
    )
    op.create_index(
        "ix_project_membership_user_active",
        "project_memberships",
        ["user_id", "is_active"],
    )
    op.create_index(
        "ix_project_membership_project_role",
        "project_memberships",
        ["project_id", "project_role", "is_active"],
    )


def downgrade() -> None:
    op.drop_index("ix_project_membership_project_role", table_name="project_memberships")
    op.drop_index("ix_project_membership_user_active", table_name="project_memberships")
    op.drop_index("ix_project_memberships_user_id", table_name="project_memberships")
    op.drop_index("ix_project_memberships_project_id", table_name="project_memberships")
    op.drop_index("ix_project_memberships_organization_id", table_name="project_memberships")
    op.drop_table("project_memberships")
    project_membership_role.drop(op.get_bind(), checkfirst=True)
    op.drop_index("ix_users_deleted_at", table_name="users")
    op.drop_column("users", "deleted_at")
    op.drop_column("users", "display_name")
