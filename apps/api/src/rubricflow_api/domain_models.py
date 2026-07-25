from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from rubricflow_api.database import Base
from rubricflow_api.models import utc_now

json_type = JSON(none_as_null=True).with_variant(JSONB(none_as_null=True), "postgresql")


class MembershipRole(StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    ANNOTATOR = "annotator"
    REVIEWER = "reviewer"


class ProjectMembershipRole(StrEnum):
    ADMIN = "admin"
    ANNOTATOR = "annotator"
    REVIEWER = "reviewer"


class ProjectStatus(StrEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    PAUSED = "paused"
    COMPLETED = "completed"
    ARCHIVED = "archived"


class ProjectType(StrEnum):
    TEXT_EVALUATION = "text_evaluation"
    IMAGE_EVALUATION = "image_evaluation"
    AUDIO_EVALUATION = "audio_evaluation"
    VIDEO_EVALUATION = "video_evaluation"
    MULTIMODAL_EVALUATION = "multimodal_evaluation"
    TRANSLATION_EVALUATION = "translation_evaluation"
    SEARCH_QUALITY = "search_quality"
    SAFETY_EVALUATION = "safety_evaluation"
    PREFERENCE_EVALUATION = "preference_evaluation"


class CompletionPolicy(StrEnum):
    ALL_ASSIGNED = "all_assigned"
    MINIMUM_REQUIRED = "minimum_required"
    FIRST_VALID_SUBMISSION = "first_valid_submission"


class RubricStatus(StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"
    ARCHIVED = "archived"


class CriterionType(StrEnum):
    NUMERIC_SCORE = "numeric_score"
    SINGLE_SELECT = "single_select"
    MULTI_SELECT = "multi_select"
    BOOLEAN = "boolean"
    TEXT = "text"
    REJECTION_REASON = "rejection_reason"


class BatchStatus(StrEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    COMPLETED = "completed"
    ARCHIVED = "archived"


class TaskStatus(StrEnum):
    PENDING = "pending"
    ASSIGNED = "assigned"
    IN_PROGRESS = "in_progress"
    AWAITING_REVIEW = "awaiting_review"
    RETURNED = "returned"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class TaskType(StrEnum):
    TEXT = "text"
    IMAGE = "image"
    AUDIO = "audio"
    VIDEO = "video"
    MULTIMODAL = "multimodal"
    TRANSLATION = "translation"
    PREFERENCE_COMPARISON = "preference_comparison"


class AssignmentStatus(StrEnum):
    ASSIGNED = "assigned"
    IN_PROGRESS = "in_progress"
    SUBMITTED = "submitted"
    RETURNED = "returned"
    APPROVED = "approved"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        onupdate=utc_now,
        server_default=func.now(),
        nullable=False,
    )


class Organization(TimestampMixin, Base):
    __tablename__ = "organizations"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    slug: Mapped[str] = mapped_column(String(80), unique=True, index=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", nullable=False
    )
    created_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)


class OrganizationMembership(Base):
    __tablename__ = "organization_memberships"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    membership_role: Mapped[MembershipRole] = mapped_column(
        Enum(
            MembershipRole,
            name="membership_role",
            values_callable=lambda values: [v.value for v in values],
        ),
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, server_default=func.now(), nullable=False
    )
    __table_args__ = (
        UniqueConstraint("organization_id", "user_id", name="uq_org_membership_user"),
    )


class Project(TimestampMixin, Base):
    __tablename__ = "projects"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    slug: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    project_type: Mapped[ProjectType] = mapped_column(
        Enum(
            ProjectType,
            name="project_type",
            values_callable=lambda values: [v.value for v in values],
        ),
        nullable=False,
    )
    status: Mapped[ProjectStatus] = mapped_column(
        Enum(
            ProjectStatus,
            name="project_status",
            values_callable=lambda values: [v.value for v in values],
        ),
        default=ProjectStatus.DRAFT,
        nullable=False,
        index=True,
    )
    required_annotations_per_task: Mapped[int] = mapped_column(
        Integer, default=1, server_default="1", nullable=False
    )
    review_required: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", nullable=False
    )
    completion_policy: Mapped[CompletionPolicy] = mapped_column(
        Enum(
            CompletionPolicy,
            name="completion_policy",
            values_callable=lambda values: [v.value for v in values],
        ),
        default=CompletionPolicy.ALL_ASSIGNED,
        server_default=CompletionPolicy.ALL_ASSIGNED.value,
        nullable=False,
    )
    rejected_evaluations_count_as_valid: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    created_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    __table_args__ = (
        UniqueConstraint("organization_id", "slug", name="uq_project_org_slug"),
        UniqueConstraint("id", "organization_id", name="uq_project_id_organization"),
        CheckConstraint(
            "required_annotations_per_task >= 1",
            name="ck_project_required_annotations_positive",
        ),
    )


class ProjectMembership(Base):
    __tablename__ = "project_memberships"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(index=True, nullable=False)
    project_id: Mapped[uuid.UUID] = mapped_column(index=True, nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(index=True, nullable=False)
    project_role: Mapped[ProjectMembershipRole] = mapped_column(
        Enum(
            ProjectMembershipRole,
            name="project_membership_role",
            values_callable=lambda values: [v.value for v in values],
        ),
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        onupdate=utc_now,
        server_default=func.now(),
        nullable=False,
    )
    __table_args__ = (
        ForeignKeyConstraint(
            ["project_id", "organization_id"],
            ["projects.id", "projects.organization_id"],
            name="fk_project_membership_project_organization",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["organization_id", "user_id"],
            ["organization_memberships.organization_id", "organization_memberships.user_id"],
            name="fk_project_membership_organization_member",
            ondelete="CASCADE",
        ),
        UniqueConstraint("project_id", "user_id", name="uq_project_membership_user"),
        Index("ix_project_membership_user_active", "user_id", "is_active"),
        Index("ix_project_membership_project_role", "project_id", "project_role", "is_active"),
    )


class Rubric(TimestampMixin, Base):
    __tablename__ = "rubrics"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    project_id: Mapped[uuid.UUID] = mapped_column(index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    instructions: Mapped[dict[str, Any]] = mapped_column(json_type, default=dict, nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[RubricStatus] = mapped_column(
        Enum(
            RubricStatus,
            name="rubric_status",
            values_callable=lambda values: [v.value for v in values],
        ),
        default=RubricStatus.DRAFT,
        server_default=RubricStatus.DRAFT.value,
        index=True,
        nullable=False,
    )
    created_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    __table_args__ = (
        UniqueConstraint("project_id", "version", name="uq_rubric_project_version"),
        CheckConstraint("version >= 1", name="ck_rubric_version_positive"),
        ForeignKeyConstraint(
            ["project_id", "organization_id"],
            ["projects.id", "projects.organization_id"],
            name="fk_rubric_project_organization",
            ondelete="CASCADE",
        ),
        UniqueConstraint("id", "project_id", "organization_id", name="uq_rubric_context"),
    )


class RubricCriterion(TimestampMixin, Base):
    __tablename__ = "rubric_criteria"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    rubric_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("rubrics.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False)
    criterion_type: Mapped[CriterionType] = mapped_column(
        Enum(
            CriterionType,
            name="criterion_type",
            values_callable=lambda values: [v.value for v in values],
        ),
        nullable=False,
    )
    is_required: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", nullable=False
    )
    minimum_score: Mapped[int | None] = mapped_column(Integer)
    maximum_score: Mapped[int | None] = mapped_column(Integer)
    allowed_options: Mapped[list[str] | None] = mapped_column(json_type)
    configuration: Mapped[dict[str, Any]] = mapped_column(json_type, default=dict, nullable=False)
    __table_args__ = (
        UniqueConstraint("rubric_id", "display_order", name="uq_criterion_rubric_order"),
        CheckConstraint(
            "minimum_score IS NULL OR maximum_score IS NULL OR minimum_score <= maximum_score",
            name="ck_criterion_score_range",
        ),
        CheckConstraint("display_order >= 0", name="ck_criterion_display_order_nonnegative"),
    )


class TaskBatch(TimestampMixin, Base):
    __tablename__ = "task_batches"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[BatchStatus] = mapped_column(
        Enum(
            BatchStatus,
            name="batch_status",
            values_callable=lambda values: [v.value for v in values],
        ),
        default=BatchStatus.DRAFT,
        nullable=False,
    )
    created_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    __table_args__ = (UniqueConstraint("id", "project_id", name="uq_task_batch_id_project"),)


class Task(TimestampMixin, Base):
    __tablename__ = "tasks"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    project_id: Mapped[uuid.UUID] = mapped_column(index=True, nullable=False)
    batch_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    external_id: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    task_type: Mapped[str] = mapped_column(String(80), nullable=False)
    source_payload: Mapped[dict[str, Any]] = mapped_column(json_type, nullable=False)
    task_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata", json_type, default=dict, nullable=False
    )
    status: Mapped[TaskStatus] = mapped_column(
        Enum(
            TaskStatus, name="task_status", values_callable=lambda values: [v.value for v in values]
        ),
        default=TaskStatus.PENDING,
        index=True,
        nullable=False,
    )
    priority: Mapped[int] = mapped_column(Integer, default=0, index=True, nullable=False)
    created_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    __table_args__ = (
        UniqueConstraint("project_id", "external_id", name="uq_task_project_external_id"),
        CheckConstraint("priority >= 0", name="ck_task_priority_nonnegative"),
        ForeignKeyConstraint(
            ["project_id", "organization_id"],
            ["projects.id", "projects.organization_id"],
            name="fk_task_project_organization",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["batch_id", "project_id"],
            ["task_batches.id", "task_batches.project_id"],
            name="fk_task_batch_project",
        ),
        UniqueConstraint("id", "project_id", "organization_id", name="uq_task_context"),
    )


class TaskAssignment(TimestampMixin, Base):
    __tablename__ = "task_assignments"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    task_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tasks.id", ondelete="CASCADE"), index=True, nullable=False
    )
    annotator_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id"), index=True, nullable=False
    )
    assigned_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    status: Mapped[AssignmentStatus] = mapped_column(
        Enum(
            AssignmentStatus,
            name="assignment_status",
            values_callable=lambda values: [v.value for v in values],
        ),
        default=AssignmentStatus.ASSIGNED,
        index=True,
        nullable=False,
    )
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, server_default=func.now(), nullable=False
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    __table_args__ = (
        Index(
            "uq_active_task_annotator_assignment",
            "task_id",
            "annotator_id",
            unique=True,
            postgresql_where=text("status IN ('assigned', 'in_progress', 'returned')"),
            sqlite_where=text("status IN ('assigned', 'in_progress', 'returned')"),
        ),
        Index("ix_assignment_annotator_status", "annotator_id", "status"),
        UniqueConstraint("id", "task_id", "annotator_id", name="uq_assignment_context"),
    )
