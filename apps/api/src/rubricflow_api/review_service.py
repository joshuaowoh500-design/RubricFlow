from __future__ import annotations

import uuid
from collections.abc import Iterable

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from rubricflow_api.assignment_services import recalculate_task_status
from rubricflow_api.audit import record_audit_event
from rubricflow_api.domain_models import (
    AssignmentStatus,
    MembershipRole,
    Organization,
    OrganizationMembership,
    Project,
    ProjectMembership,
    ProjectMembershipRole,
    Task,
    TaskAssignment,
    TaskStatus,
)
from rubricflow_api.evaluation_models import (
    EvaluationRejection,
    EvaluationSession,
    EvaluationStatus,
)
from rubricflow_api.evaluation_schemas import RubricSnapshot
from rubricflow_api.models import User, UserRole, utc_now
from rubricflow_api.review_models import (
    ReviewAssignment,
    ReviewAssignmentStatus,
    ReviewComment,
    ReviewDecision,
    ReviewHistory,
)
from rubricflow_api.review_schemas import ReviewCommentWrite

ACTIVE_REVIEW_STATUSES = (
    ReviewAssignmentStatus.ASSIGNED.value,
    ReviewAssignmentStatus.IN_PROGRESS.value,
)


def eligible_reviewer(
    db: Session,
    organization_id: uuid.UUID,
    reviewer_id: uuid.UUID,
    *,
    project_id: uuid.UUID,
) -> User:
    user = db.scalar(
        select(User)
        .where(
            User.id == reviewer_id,
            User.role == UserRole.REVIEWER,
            User.is_active.is_(True),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    membership = db.scalar(
        select(OrganizationMembership)
        .where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == reviewer_id,
            OrganizationMembership.membership_role == MembershipRole.REVIEWER,
            OrganizationMembership.is_active.is_(True),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    project_membership = db.scalar(
        select(ProjectMembership)
        .where(
            ProjectMembership.organization_id == organization_id,
            ProjectMembership.project_id == project_id,
            ProjectMembership.user_id == reviewer_id,
            ProjectMembership.project_role == ProjectMembershipRole.REVIEWER,
            ProjectMembership.is_active.is_(True),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if user is None or membership is None or project_membership is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Reviewer must be an active organization and project member",
        )
    return user


def active_review_for_evaluation(db: Session, evaluation_id: uuid.UUID) -> ReviewAssignment | None:
    return db.scalar(
        select(ReviewAssignment).where(
            ReviewAssignment.evaluation_id == evaluation_id,
            ReviewAssignment.status.in_(ACTIVE_REVIEW_STATUSES),
        )
    )


def terminal_review_for_evaluation(
    db: Session, evaluation_id: uuid.UUID
) -> ReviewAssignment | None:
    return db.scalar(
        select(ReviewAssignment).where(
            ReviewAssignment.evaluation_id == evaluation_id,
            ReviewAssignment.status == ReviewAssignmentStatus.COMPLETED.value,
            ReviewAssignment.decision.in_(
                (ReviewDecision.APPROVED.value, ReviewDecision.REJECTED.value)
            ),
        )
    )


def record_history(
    db: Session,
    review: ReviewAssignment,
    *,
    action: str,
    previous_status: str | None,
    new_status: str,
    comments_snapshot: dict | None = None,
) -> None:
    db.add(
        ReviewHistory(
            review_assignment_id=review.id,
            reviewer_id=review.reviewer_id,
            action=action,
            previous_status=previous_status,
            new_status=new_status,
            comments_snapshot=comments_snapshot or {},
        )
    )


def create_review_assignment(
    db: Session,
    *,
    evaluation: EvaluationSession,
    reviewer_id: uuid.UUID,
    assigned_by_id: uuid.UUID | None,
    method: str,
    ip_address: str | None,
) -> ReviewAssignment:
    db.scalar(
        select(Organization).where(Organization.id == evaluation.organization_id).with_for_update()
    )
    # This lock is shared with project-settings updates. It prevents a review
    # from being created from a stale `review_required=true` read while review
    # is concurrently disabled for the project.
    project = db.scalar(
        select(Project)
        .where(Project.id == evaluation.project_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if project is None or not project.review_required:
        raise HTTPException(status_code=409, detail="Evaluation does not require review")
    evaluation = db.scalar(
        select(EvaluationSession)
        .where(EvaluationSession.id == evaluation.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if evaluation is None:
        raise HTTPException(status_code=404, detail="Evaluation not found")
    if (
        evaluation.status is EvaluationStatus.REJECTED
        and not project.rejected_evaluations_count_as_valid
    ):
        raise HTTPException(status_code=409, detail="Rejected evaluation does not require review")
    if evaluation.status not in (EvaluationStatus.SUBMITTED, EvaluationStatus.REJECTED):
        raise HTTPException(status_code=409, detail="Evaluation is not ready for review")
    if reviewer_id == evaluation.annotator_id:
        raise HTTPException(status_code=422, detail="Annotators cannot review their own work")
    eligible_reviewer(
        db,
        evaluation.organization_id,
        reviewer_id,
        project_id=evaluation.project_id,
    )
    if active_review_for_evaluation(db, evaluation.id) is not None:
        raise HTTPException(status_code=409, detail="Evaluation already has an active review")
    if terminal_review_for_evaluation(db, evaluation.id) is not None:
        raise HTTPException(status_code=409, detail="Evaluation review is already terminal")
    # A review cycle owns the exact submission presented to its reviewer.
    # Returned evaluations may later be edited, so reading the live evaluation
    # would otherwise rewrite the historical evidence for the earlier cycle.
    from rubricflow_api.evaluation_service import evaluation_read

    review = ReviewAssignment(
        organization_id=evaluation.organization_id,
        project_id=evaluation.project_id,
        task_id=evaluation.task_id,
        evaluation_id=evaluation.id,
        annotator_id=evaluation.annotator_id,
        reviewer_id=reviewer_id,
        assigned_by_id=assigned_by_id,
        assignment_method=method,
        status=ReviewAssignmentStatus.ASSIGNED.value,
        lock_version=0,
        evaluation_snapshot=evaluation_read(db, evaluation).model_dump(mode="json"),
        submission_time=(
            evaluation.submitted_at or evaluation.rejected_at or evaluation.updated_at
        ),
    )
    db.add(review)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409, detail="Evaluation already has an active review"
        ) from None
    record_history(
        db,
        review,
        action="assigned",
        previous_status=None,
        new_status=ReviewAssignmentStatus.ASSIGNED.value,
    )
    record_audit_event(
        db,
        "review_assigned",
        True,
        user_id=assigned_by_id,
        ip_address=ip_address,
        details={
            "review_assignment_id": str(review.id),
            "evaluation_id": str(evaluation.id),
            "reviewer_id": str(reviewer_id),
            "assignment_method": method,
        },
    )
    return review


def least_loaded_reviewer(
    db: Session,
    *,
    organization_id: uuid.UUID,
    project_id: uuid.UUID,
    annotator_id: uuid.UUID,
) -> User | None:
    # The organization lock serializes automatic selection, making workload
    # counts stable across concurrent submissions in one tenant.
    db.scalar(select(Organization).where(Organization.id == organization_id).with_for_update())
    candidates = list(
        db.scalars(
            select(User)
            .join(OrganizationMembership, OrganizationMembership.user_id == User.id)
            .join(ProjectMembership, ProjectMembership.user_id == User.id)
            .where(
                User.role == UserRole.REVIEWER,
                User.is_active.is_(True),
                User.id != annotator_id,
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.membership_role == MembershipRole.REVIEWER,
                OrganizationMembership.is_active.is_(True),
                ProjectMembership.organization_id == organization_id,
                ProjectMembership.project_id == project_id,
                ProjectMembership.project_role == ProjectMembershipRole.REVIEWER,
                ProjectMembership.is_active.is_(True),
            )
            .order_by(OrganizationMembership.created_at, User.id)
        )
    )
    if not candidates:
        return None
    workloads = dict(
        db.execute(
            select(ReviewAssignment.reviewer_id, func.count(ReviewAssignment.id))
            .where(
                ReviewAssignment.reviewer_id.in_([candidate.id for candidate in candidates]),
                ReviewAssignment.status.in_(ACTIVE_REVIEW_STATUSES),
            )
            .group_by(ReviewAssignment.reviewer_id)
        ).all()
    )
    return min(
        candidates, key=lambda candidate: (workloads.get(candidate.id, 0), str(candidate.id))
    )


def ensure_automatic_review_assignment(
    db: Session,
    *,
    evaluation_id: uuid.UUID,
    ip_address: str | None,
) -> ReviewAssignment | None:
    evaluation = db.scalar(
        select(EvaluationSession)
        .where(EvaluationSession.id == evaluation_id)
        .execution_options(populate_existing=True)
    )
    if evaluation is None:
        return None
    project = db.get(Project, evaluation.project_id)
    if project is None or not project.review_required:
        return None
    if (
        evaluation.status is EvaluationStatus.REJECTED
        and not project.rejected_evaluations_count_as_valid
    ):
        return None
    existing = active_review_for_evaluation(db, evaluation.id)
    if existing is not None:
        return existing
    reviewer = least_loaded_reviewer(
        db,
        organization_id=evaluation.organization_id,
        project_id=evaluation.project_id,
        annotator_id=evaluation.annotator_id,
    )
    if reviewer is None:
        return None
    return create_review_assignment(
        db,
        evaluation=evaluation,
        reviewer_id=reviewer.id,
        assigned_by_id=None,
        method="automatic",
        ip_address=ip_address,
    )


def owned_review(
    db: Session, review_id: uuid.UUID, reviewer_id: uuid.UUID, *, for_update: bool = False
) -> ReviewAssignment:
    statement = (
        select(ReviewAssignment)
        .join(
            OrganizationMembership,
            (OrganizationMembership.organization_id == ReviewAssignment.organization_id)
            & (OrganizationMembership.user_id == reviewer_id),
        )
        .join(
            ProjectMembership,
            (ProjectMembership.project_id == ReviewAssignment.project_id)
            & (ProjectMembership.user_id == reviewer_id),
        )
        .where(
            ReviewAssignment.id == review_id,
            ReviewAssignment.reviewer_id == reviewer_id,
            OrganizationMembership.membership_role == MembershipRole.REVIEWER,
            OrganizationMembership.is_active.is_(True),
            ProjectMembership.project_role == ProjectMembershipRole.REVIEWER,
            ProjectMembership.is_active.is_(True),
        )
    )
    if for_update:
        statement = statement.with_for_update(of=ReviewAssignment).execution_options(
            populate_existing=True
        )
    review = db.scalar(statement)
    if review is None:
        raise HTTPException(status_code=404, detail="Review not found")
    return review


def lock_review_for_mutation(
    db: Session, review_id: uuid.UUID, reviewer_id: uuid.UUID
) -> ReviewAssignment:
    scope = owned_review(db, review_id, reviewer_id)
    db.scalar(
        select(Organization).where(Organization.id == scope.organization_id).with_for_update()
    )
    project = db.scalar(
        select(Project)
        .where(Project.id == scope.project_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if project is None or not project.review_required:
        raise HTTPException(status_code=409, detail="Project review is disabled")
    return owned_review(db, review_id, reviewer_id, for_update=True)


def reassign_review(
    db: Session,
    *,
    review_id: uuid.UUID,
    reviewer_id: uuid.UUID,
    expected_version: int,
    assigned_by_id: uuid.UUID,
    ip_address: str | None,
    method: str = "manual",
) -> ReviewAssignment:
    scope = db.get(ReviewAssignment, review_id)
    if scope is None:
        raise HTTPException(status_code=404, detail="Review not found")
    db.scalar(
        select(Organization).where(Organization.id == scope.organization_id).with_for_update()
    )
    project = db.scalar(
        select(Project)
        .where(Project.id == scope.project_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if project is None or not project.review_required:
        raise HTTPException(status_code=409, detail="Project review is disabled")
    if reviewer_id == scope.reviewer_id:
        raise HTTPException(status_code=409, detail="Select a different Reviewer")
    eligible_reviewer(
        db,
        scope.organization_id,
        reviewer_id,
        project_id=scope.project_id,
    )
    review = db.scalar(
        select(ReviewAssignment)
        .where(ReviewAssignment.id == review_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if review is None:
        raise HTTPException(status_code=404, detail="Review not found")
    require_review_version(review, expected_version)
    require_active_review(review)
    evaluation = db.scalar(
        select(EvaluationSession)
        .where(EvaluationSession.id == review.evaluation_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if evaluation is None:
        raise HTTPException(status_code=404, detail="Evaluation not found")
    if terminal_review_for_evaluation(db, evaluation.id) is not None:
        raise HTTPException(status_code=409, detail="Evaluation review is already terminal")
    previous_status = review.status
    review.status = ReviewAssignmentStatus.CANCELLED.value
    review.lock_version += 1
    record_history(
        db,
        review,
        action="cancelled",
        previous_status=previous_status,
        new_status=review.status,
        comments_snapshot=comments_snapshot(db, review.id),
    )
    record_audit_event(
        db,
        "review_reassigned_previous_cancelled",
        True,
        user_id=assigned_by_id,
        ip_address=ip_address,
        details={"review_assignment_id": str(review.id), "reviewer_id": str(review.reviewer_id)},
    )
    db.flush()
    successor = create_review_assignment(
        db,
        evaluation=evaluation,
        reviewer_id=reviewer_id,
        assigned_by_id=assigned_by_id,
        method=method,
        ip_address=ip_address,
    )
    record_audit_event(
        db,
        "review_reassigned",
        True,
        user_id=assigned_by_id,
        ip_address=ip_address,
        details={
            "previous_review_assignment_id": str(review.id),
            "review_assignment_id": str(successor.id),
            "evaluation_id": str(evaluation.id),
        },
    )
    return successor


def require_review_version(review: ReviewAssignment, expected_version: int) -> None:
    if review.lock_version != expected_version:
        raise HTTPException(status_code=409, detail="Review version conflict")


def require_active_review(review: ReviewAssignment) -> None:
    if review.status not in ACTIVE_REVIEW_STATUSES:
        raise HTTPException(status_code=409, detail="Review is not active")


def start_review(
    db: Session,
    *,
    review_id: uuid.UUID,
    reviewer_id: uuid.UUID,
    expected_version: int,
    ip_address: str | None,
) -> ReviewAssignment:
    review = lock_review_for_mutation(db, review_id, reviewer_id)
    require_review_version(review, expected_version)
    if review.status != ReviewAssignmentStatus.ASSIGNED.value:
        raise HTTPException(status_code=409, detail="Review cannot be started")
    evaluation = db.get(EvaluationSession, review.evaluation_id)
    if evaluation is None or evaluation.status not in (
        EvaluationStatus.SUBMITTED,
        EvaluationStatus.REJECTED,
    ):
        raise HTTPException(status_code=409, detail="Evaluation is not ready for review")
    previous = review.status
    review.status = ReviewAssignmentStatus.IN_PROGRESS.value
    review.started_at = review.started_at or utc_now()
    review.lock_version += 1
    record_history(
        db,
        review,
        action="started",
        previous_status=previous,
        new_status=review.status,
    )
    record_audit_event(
        db,
        "review_started",
        True,
        user_id=reviewer_id,
        ip_address=ip_address,
        details={
            "review_assignment_id": str(review.id),
            "evaluation_id": str(review.evaluation_id),
        },
    )
    db.commit()
    db.refresh(review)
    return review


def validate_and_add_comments(
    db: Session,
    review: ReviewAssignment,
    writes: Iterable[ReviewCommentWrite],
) -> list[ReviewComment]:
    evaluation = db.get(EvaluationSession, review.evaluation_id)
    if evaluation is None:
        raise HTTPException(status_code=404, detail="Evaluation not found")
    criterion_ids = {
        criterion.id
        for criterion in RubricSnapshot.model_validate(evaluation.rubric_snapshot).criteria
    }
    comments: list[ReviewComment] = []
    for write in writes:
        if write.criterion_id is not None and write.criterion_id not in criterion_ids:
            raise HTTPException(
                status_code=422,
                detail="Comment criterion is not in the evaluation snapshot",
            )
        comment = ReviewComment(
            review_assignment_id=review.id,
            author_id=review.reviewer_id,
            criterion_id=write.criterion_id,
            comment=write.comment,
        )
        db.add(comment)
        comments.append(comment)
    db.flush()
    return comments


def add_review_comments(
    db: Session,
    *,
    review_id: uuid.UUID,
    reviewer_id: uuid.UUID,
    expected_version: int,
    writes: list[ReviewCommentWrite],
    ip_address: str | None,
) -> ReviewAssignment:
    review = lock_review_for_mutation(db, review_id, reviewer_id)
    require_review_version(review, expected_version)
    require_active_review(review)
    validate_and_add_comments(db, review, writes)
    review.lock_version += 1
    record_audit_event(
        db,
        "review_comments_added",
        True,
        user_id=reviewer_id,
        ip_address=ip_address,
        details={"review_assignment_id": str(review.id), "comment_count": len(writes)},
    )
    db.commit()
    db.refresh(review)
    return review


def comments_snapshot(db: Session, review_id: uuid.UUID) -> dict:
    comments = list(
        db.scalars(
            select(ReviewComment)
            .where(ReviewComment.review_assignment_id == review_id)
            .order_by(ReviewComment.created_at, ReviewComment.id)
        )
    )
    return {
        "comments": [
            {
                "criterion_id": str(comment.criterion_id) if comment.criterion_id else None,
                "comment": comment.comment,
                "created_at": comment.created_at.isoformat(),
            }
            for comment in comments
        ]
    }


def decide_review(
    db: Session,
    *,
    review_id: uuid.UUID,
    reviewer_id: uuid.UUID,
    expected_version: int,
    decision: ReviewDecision,
    writes: list[ReviewCommentWrite],
    ip_address: str | None,
) -> ReviewAssignment:
    review = lock_review_for_mutation(db, review_id, reviewer_id)
    require_review_version(review, expected_version)
    require_active_review(review)
    evaluation = db.scalar(
        select(EvaluationSession)
        .where(EvaluationSession.id == review.evaluation_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    assignment = db.scalar(
        select(TaskAssignment)
        .where(TaskAssignment.id == evaluation.assignment_id if evaluation else False)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if evaluation is None or assignment is None:
        raise HTTPException(status_code=404, detail="Evaluation not found")
    if evaluation.status not in (EvaluationStatus.SUBMITTED, EvaluationStatus.REJECTED):
        raise HTTPException(status_code=409, detail="Evaluation is not ready for review")
    if assignment.status is not AssignmentStatus.SUBMITTED:
        raise HTTPException(status_code=409, detail="Annotation assignment is not reviewable")
    task = db.scalar(
        select(Task)
        .where(Task.id == review.task_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    if decision is ReviewDecision.RETURNED and task.status in (
        TaskStatus.COMPLETED,
        TaskStatus.CANCELLED,
    ):
        raise HTTPException(status_code=409, detail="Terminal task cannot be returned")
    validate_and_add_comments(db, review, writes)
    previous = review.status
    now = utc_now()
    if decision is ReviewDecision.APPROVED:
        assignment.status = AssignmentStatus.APPROVED
    elif decision is ReviewDecision.REJECTED:
        evaluation.status = EvaluationStatus.REJECTED
        evaluation.rejected_at = now
        evaluation.lock_version += 1
        assignment.status = AssignmentStatus.SUBMITTED
    else:
        evaluation.status = EvaluationStatus.IN_PROGRESS
        evaluation.submitted_at = None
        evaluation.rejected_at = None
        evaluation.lock_version += 1
        existing_rejection = db.scalar(
            select(EvaluationRejection).where(
                EvaluationRejection.evaluation_session_id == evaluation.id
            )
        )
        if existing_rejection is not None:
            db.delete(existing_rejection)
        assignment.status = AssignmentStatus.RETURNED
        assignment.submitted_at = None
    review.status = ReviewAssignmentStatus.COMPLETED.value
    review.decision = decision.value
    review.completed_at = now
    review.lock_version += 1
    db.flush()
    snapshot = comments_snapshot(db, review.id)
    record_history(
        db,
        review,
        action=decision.value,
        previous_status=previous,
        new_status=review.status,
        comments_snapshot=snapshot,
    )
    recalculate_task_status(db, review.task_id)
    record_audit_event(
        db,
        f"review_{decision.value}",
        True,
        user_id=reviewer_id,
        ip_address=ip_address,
        details={
            "review_assignment_id": str(review.id),
            "evaluation_id": str(evaluation.id),
            "task_id": str(review.task_id),
        },
    )
    db.commit()
    db.refresh(review)
    return review


def cancel_reviews_for_removed_member(
    db: Session,
    *,
    organization_id: uuid.UUID,
    reviewer_id: uuid.UUID,
    actor_id: uuid.UUID,
    ip_address: str | None,
) -> list[ReviewAssignment]:
    reviews = list(
        db.scalars(
            select(ReviewAssignment)
            .where(
                ReviewAssignment.organization_id == organization_id,
                ReviewAssignment.reviewer_id == reviewer_id,
                ReviewAssignment.status.in_(ACTIVE_REVIEW_STATUSES),
            )
            .order_by(ReviewAssignment.id)
            .with_for_update()
        )
    )
    for review in reviews:
        previous = review.status
        review.status = ReviewAssignmentStatus.CANCELLED.value
        review.lock_version += 1
        record_history(
            db,
            review,
            action="cancelled",
            previous_status=previous,
            new_status=ReviewAssignmentStatus.CANCELLED.value,
            comments_snapshot=comments_snapshot(db, review.id),
        )
        record_audit_event(
            db,
            "review_cancelled_membership_removed",
            True,
            user_id=actor_id,
            ip_address=ip_address,
            details={"review_assignment_id": str(review.id), "reviewer_id": str(reviewer_id)},
        )
    return reviews


def cancel_reviews_for_deactivated_reviewer(
    db: Session,
    *,
    reviewer_id: uuid.UUID,
    actor_id: uuid.UUID,
    ip_address: str | None,
) -> list[ReviewAssignment]:
    reviews = list(
        db.scalars(
            select(ReviewAssignment)
            .where(
                ReviewAssignment.reviewer_id == reviewer_id,
                ReviewAssignment.status.in_(ACTIVE_REVIEW_STATUSES),
            )
            .order_by(ReviewAssignment.id)
            .with_for_update()
        )
    )
    for review in reviews:
        previous = review.status
        review.status = ReviewAssignmentStatus.CANCELLED.value
        review.lock_version += 1
        record_history(
            db,
            review,
            action="cancelled",
            previous_status=previous,
            new_status=ReviewAssignmentStatus.CANCELLED.value,
            comments_snapshot=comments_snapshot(db, review.id),
        )
        record_audit_event(
            db,
            "review_cancelled_account_deactivated",
            True,
            user_id=actor_id,
            ip_address=ip_address,
            details={"review_assignment_id": str(review.id), "reviewer_id": str(reviewer_id)},
        )
    return reviews


def cancel_reviews_for_disabled_project(
    db: Session,
    *,
    project_id: uuid.UUID,
    actor_id: uuid.UUID,
    ip_address: str | None,
) -> list[ReviewAssignment]:
    reviews = list(
        db.scalars(
            select(ReviewAssignment)
            .where(
                ReviewAssignment.project_id == project_id,
                ReviewAssignment.status.in_(ACTIVE_REVIEW_STATUSES),
            )
            .order_by(ReviewAssignment.id)
            .with_for_update()
        )
    )
    for review in reviews:
        previous = review.status
        review.status = ReviewAssignmentStatus.CANCELLED.value
        review.lock_version += 1
        record_history(
            db,
            review,
            action="cancelled",
            previous_status=previous,
            new_status=ReviewAssignmentStatus.CANCELLED.value,
            comments_snapshot=comments_snapshot(db, review.id),
        )
        record_audit_event(
            db,
            "review_cancelled_project_review_disabled",
            True,
            user_id=actor_id,
            ip_address=ip_address,
            details={
                "review_assignment_id": str(review.id),
                "project_id": str(project_id),
            },
        )
    return reviews
