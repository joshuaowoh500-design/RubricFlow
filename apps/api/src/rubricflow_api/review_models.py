from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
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
from sqlalchemy.orm import Mapped, mapped_column

from rubricflow_api.database import Base
from rubricflow_api.domain_models import TimestampMixin, json_type
from rubricflow_api.models import utc_now


class ReviewAssignmentStatus(StrEnum):
    ASSIGNED = "assigned"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class ReviewDecision(StrEnum):
    APPROVED = "approved"
    REJECTED = "rejected"
    RETURNED = "returned"


class ReviewAssignment(TimestampMixin, Base):
    __tablename__ = "review_assignments"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(index=True, nullable=False)
    project_id: Mapped[uuid.UUID] = mapped_column(index=True, nullable=False)
    task_id: Mapped[uuid.UUID] = mapped_column(index=True, nullable=False)
    evaluation_id: Mapped[uuid.UUID] = mapped_column(index=True, nullable=False)
    annotator_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    reviewer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id"), index=True, nullable=False
    )
    assigned_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    assignment_method: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), default=ReviewAssignmentStatus.ASSIGNED.value, nullable=False
    )
    decision: Mapped[str | None] = mapped_column(String(24))
    lock_version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    evaluation_snapshot: Mapped[dict[str, Any]] = mapped_column(json_type, nullable=False)
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, server_default=func.now(), nullable=False
    )
    submission_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        ForeignKeyConstraint(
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
        CheckConstraint("reviewer_id <> annotator_id", name="ck_review_assignment_separation"),
        CheckConstraint(
            "assignment_method IN ('manual', 'automatic')",
            name="ck_review_assignment_method",
        ),
        CheckConstraint(
            "status IN ('assigned', 'in_progress', 'completed', 'cancelled')",
            name="ck_review_assignment_status",
        ),
        CheckConstraint(
            "decision IS NULL OR decision IN ('approved', 'rejected', 'returned')",
            name="ck_review_assignment_decision",
        ),
        CheckConstraint(
            "(status IN ('assigned', 'in_progress') AND decision IS NULL "
            "AND completed_at IS NULL) OR "
            "(status = 'completed' AND decision IS NOT NULL AND completed_at IS NOT NULL) OR "
            "(status = 'cancelled' AND decision IS NULL AND completed_at IS NULL)",
            name="ck_review_assignment_lifecycle",
        ),
        CheckConstraint(
            "status <> 'in_progress' OR started_at IS NOT NULL",
            name="ck_review_assignment_started",
        ),
        CheckConstraint("lock_version >= 0", name="ck_review_assignment_lock_version"),
        Index(
            "uq_active_review_assignment",
            "evaluation_id",
            unique=True,
            postgresql_where=text("status IN ('assigned', 'in_progress')"),
            sqlite_where=text("status IN ('assigned', 'in_progress')"),
        ),
        Index(
            "uq_terminal_review_outcome",
            "evaluation_id",
            unique=True,
            postgresql_where=text("status = 'completed' AND decision IN ('approved', 'rejected')"),
            sqlite_where=text("status = 'completed' AND decision IN ('approved', 'rejected')"),
        ),
        Index("ix_review_reviewer_status", "reviewer_id", "status"),
        Index("ix_review_project_status", "project_id", "status"),
        Index("ix_review_task_decision", "task_id", "decision"),
        UniqueConstraint("id", "reviewer_id", name="uq_review_assignment_reviewer"),
    )


class ReviewComment(Base):
    __tablename__ = "review_comments"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    review_assignment_id: Mapped[uuid.UUID] = mapped_column(index=True, nullable=False)
    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    criterion_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    comment: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, server_default=func.now(), nullable=False
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["review_assignment_id", "author_id"],
            ["review_assignments.id", "review_assignments.reviewer_id"],
            name="fk_review_comment_author",
            ondelete="CASCADE",
        ),
        CheckConstraint("length(trim(comment)) > 0", name="ck_review_comment_not_blank"),
        Index("ix_review_comment_assignment_criterion", "review_assignment_id", "criterion_id"),
    )


class ReviewHistory(Base):
    __tablename__ = "review_history"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    review_assignment_id: Mapped[uuid.UUID] = mapped_column(index=True, nullable=False)
    reviewer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    previous_status: Mapped[str | None] = mapped_column(String(32))
    new_status: Mapped[str] = mapped_column(String(32), nullable=False)
    comments_snapshot: Mapped[dict[str, Any]] = mapped_column(
        json_type, default=dict, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, server_default=func.now(), nullable=False
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["review_assignment_id", "reviewer_id"],
            ["review_assignments.id", "review_assignments.reviewer_id"],
            name="fk_review_history_reviewer",
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "action IN ('assigned', 'started', 'approved', 'rejected', 'returned', 'cancelled')",
            name="ck_review_history_action",
        ),
        Index("ix_review_history_assignment_created", "review_assignment_id", "created_at"),
    )
