from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from rubricflow_api.evaluation_schemas import EvaluationRead, StrictModel
from rubricflow_api.review_models import ReviewAssignmentStatus, ReviewDecision


class ManualReviewAssignment(StrictModel):
    reviewer_id: uuid.UUID


class ReviewReassignment(ManualReviewAssignment):
    version: int = Field(ge=0)


class ReviewVersion(StrictModel):
    version: int = Field(ge=0)


class ReviewCommentWrite(StrictModel):
    criterion_id: uuid.UUID | None = None
    comment: str = Field(min_length=1, max_length=10_000)

    @model_validator(mode="after")
    def strip_comment(self):
        self.comment = self.comment.strip()
        if not self.comment:
            raise ValueError("Comment cannot be blank")
        return self


class ReviewCommentsWrite(ReviewVersion):
    comments: list[ReviewCommentWrite] = Field(min_length=1, max_length=100)


class ReviewDecisionWrite(ReviewVersion):
    comments: list[ReviewCommentWrite] = Field(default_factory=list, max_length=100)


class ReviewReasonWrite(ReviewDecisionWrite):
    reason: str = Field(min_length=1, max_length=10_000)
    comments: list[ReviewCommentWrite] = Field(default_factory=list, max_length=99)

    @model_validator(mode="after")
    def include_reason(self):
        self.reason = self.reason.strip()
        if not self.reason:
            raise ValueError("Review reason cannot be blank")
        self.comments = [ReviewCommentWrite(comment=self.reason), *self.comments]
        return self


class ReviewRejectWrite(ReviewReasonWrite):
    pass


class ReviewReturnWrite(ReviewReasonWrite):
    pass


class ReviewCommentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    author_id: uuid.UUID
    author_display_name: str
    criterion_id: uuid.UUID | None
    comment: str
    created_at: datetime


class ReviewHistoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    reviewer_id: uuid.UUID
    reviewer_display_name: str
    action: str
    previous_status: str | None
    new_status: str
    comments_snapshot: dict
    created_at: datetime


class ReviewAssignmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)
    id: uuid.UUID
    organization_id: uuid.UUID
    project_id: uuid.UUID
    task_id: uuid.UUID
    evaluation_id: uuid.UUID
    annotator_id: uuid.UUID
    reviewer_id: uuid.UUID
    assigned_by_id: uuid.UUID | None
    assignment_method: str
    status: ReviewAssignmentStatus
    decision: ReviewDecision | None
    version: int = Field(validation_alias="lock_version")
    assigned_at: datetime
    submission_time: datetime
    started_at: datetime | None
    completed_at: datetime | None


class ReviewQueueItem(ReviewAssignmentRead):
    priority: int
    project_name: str
    rubric_name: str
    rubric_version: int
    task_external_id: str
    annotator_display_name: str
    annotator_username: str


class ReviewDetail(ReviewAssignmentRead):
    project_name: str
    task_external_id: str
    annotator_display_name: str
    annotator_username: str
    reviewer_display_name: str
    reviewer_username: str
    evaluation: EvaluationRead
    comments: list[ReviewCommentRead]
    history: list[ReviewHistoryRead]


RecoveryReason = Literal[
    "no_eligible_reviewer",
    "automatic_assignment_failed",
    "reviewer_inactive",
    "reviewer_membership_removed",
    "reviewer_ineligible",
    "review_assignment_cancelled",
    "stale_review_assignment",
    "awaiting_review_without_active_reviewer",
]


class ReviewRecoveryItem(BaseModel):
    evaluation_id: uuid.UUID
    organization_id: uuid.UUID
    project_id: uuid.UUID
    project_name: str
    task_id: uuid.UUID
    task_external_id: str
    task_status: str
    evaluation_status: str
    annotator_id: uuid.UUID
    annotator_display_name: str
    annotator_username: str
    active_review_id: uuid.UUID | None
    active_review_version: int | None
    current_reviewer_id: uuid.UUID | None
    current_reviewer_display_name: str | None
    previous_reviewer_display_name: str | None
    review_status: str | None
    recovery_reason: RecoveryReason
    recovery_detail: str
    evaluation_created_at: datetime
    last_assignment_attempt: datetime | None
    review_cycle: int
    can_retry_automatic: bool
    can_assign_manually: bool
    can_reassign: bool


class ReviewRecoveryReviewer(BaseModel):
    reviewer_id: uuid.UUID
    display_name: str
    username: str
    email: str
    active_review_count: int
