from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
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
)
from sqlalchemy.orm import Mapped, mapped_column

from rubricflow_api.database import Base
from rubricflow_api.domain_models import CriterionType, TimestampMixin, json_type
from rubricflow_api.models import utc_now


class EvaluationStatus(StrEnum):
    DRAFT = "draft"
    IN_PROGRESS = "in_progress"
    SUBMITTED = "submitted"
    REJECTED = "rejected"


class EvaluationSession(TimestampMixin, Base):
    __tablename__ = "evaluation_sessions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(index=True, nullable=False)
    project_id: Mapped[uuid.UUID] = mapped_column(index=True, nullable=False)
    task_id: Mapped[uuid.UUID] = mapped_column(index=True, nullable=False)
    assignment_id: Mapped[uuid.UUID] = mapped_column(index=True, nullable=False)
    annotator_id: Mapped[uuid.UUID] = mapped_column(index=True, nullable=False)
    rubric_id: Mapped[uuid.UUID] = mapped_column(index=True, nullable=False)
    rubric_version: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot_schema_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    task_snapshot: Mapped[dict[str, Any]] = mapped_column(json_type, nullable=False)
    media_snapshot: Mapped[dict[str, Any]] = mapped_column(json_type, nullable=False)
    rubric_snapshot: Mapped[dict[str, Any]] = mapped_column(json_type, nullable=False)
    status: Mapped[EvaluationStatus] = mapped_column(
        Enum(
            EvaluationStatus,
            name="evaluation_status",
            values_callable=lambda values: [value.value for value in values],
        ),
        default=EvaluationStatus.DRAFT,
        index=True,
        nullable=False,
    )
    lock_version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_saved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    rejected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)

    __table_args__ = (
        UniqueConstraint("assignment_id", name="uq_evaluation_assignment"),
        UniqueConstraint(
            "id",
            "organization_id",
            "project_id",
            "task_id",
            "annotator_id",
            name="uq_evaluation_review_context",
        ),
        CheckConstraint("rubric_version >= 1", name="ck_evaluation_rubric_version"),
        CheckConstraint(
            "snapshot_schema_version >= 1", name="ck_evaluation_snapshot_schema_version"
        ),
        CheckConstraint("lock_version >= 0", name="ck_evaluation_lock_version"),
        ForeignKeyConstraint(
            ["task_id", "project_id", "organization_id"],
            ["tasks.id", "tasks.project_id", "tasks.organization_id"],
            name="fk_evaluation_task_context",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["assignment_id", "task_id", "annotator_id"],
            ["task_assignments.id", "task_assignments.task_id", "task_assignments.annotator_id"],
            name="fk_evaluation_assignment_context",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["rubric_id", "project_id", "organization_id"],
            ["rubrics.id", "rubrics.project_id", "rubrics.organization_id"],
            name="fk_evaluation_rubric_context",
        ),
        Index("ix_evaluation_project_status", "project_id", "status"),
        Index("ix_evaluation_annotator_status", "annotator_id", "status"),
    )


class EvaluationResponse(TimestampMixin, Base):
    __tablename__ = "evaluation_responses"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    evaluation_session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("evaluation_sessions.id", ondelete="CASCADE"), index=True, nullable=False
    )
    criterion_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    criterion_snapshot: Mapped[dict[str, Any]] = mapped_column(json_type, nullable=False)
    response_type: Mapped[CriterionType] = mapped_column(
        Enum(
            CriterionType,
            name="criterion_type",
            values_callable=lambda values: [value.value for value in values],
        ),
        nullable=False,
    )
    numeric_value: Mapped[int | None] = mapped_column(Integer)
    boolean_value: Mapped[bool | None] = mapped_column(Boolean)
    text_value: Mapped[str | None] = mapped_column(Text)
    selected_options: Mapped[list[str] | None] = mapped_column(json_type)

    __table_args__ = (
        UniqueConstraint(
            "evaluation_session_id",
            "criterion_id",
            name="uq_evaluation_response_criterion",
        ),
        CheckConstraint(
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
        Index(
            "ix_evaluation_response_lookup",
            "evaluation_session_id",
            "criterion_id",
        ),
    )


class EvaluationRejection(Base):
    __tablename__ = "evaluation_rejections"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    evaluation_session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("evaluation_sessions.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    rejection_reason: Mapped[str] = mapped_column(String(160), nullable=False)
    additional_comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, server_default=func.now(), nullable=False
    )
