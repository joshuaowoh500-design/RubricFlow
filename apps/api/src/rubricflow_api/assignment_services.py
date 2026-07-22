from __future__ import annotations

import uuid
from datetime import UTC

from sqlalchemy import select
from sqlalchemy.orm import Session

from rubricflow_api.audit import record_audit_event
from rubricflow_api.domain_models import (
    AssignmentStatus,
    CompletionPolicy,
    Project,
    Task,
    TaskAssignment,
    TaskStatus,
)
from rubricflow_api.models import utc_now

ACTIVE_ASSIGNMENT_STATUSES = (
    AssignmentStatus.ASSIGNED,
    AssignmentStatus.IN_PROGRESS,
    AssignmentStatus.RETURNED,
)


def recalculate_task_status(db: Session, task_id: uuid.UUID) -> None:
    """Derive task state from its project policy, assignments, and evaluations.

    Explicit terminal task states always win. Once a completion policy is
    satisfied, the task advances to review (or completion); otherwise active
    assignment work determines whether it is assigned or in progress. A future
    reviewer return can move an evaluation/assignment back to an active state
    and this same calculation will reopen an awaiting-review task.
    """
    # Serialize every derived-state write for a task. Without this lock, two
    # annotators can submit different assignments concurrently, each observe
    # the other's assignment as active, and leave the task incorrectly active.
    task = db.scalar(
        select(Task)
        .where(Task.id == task_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if task is None or task.status in (TaskStatus.COMPLETED, TaskStatus.CANCELLED):
        return
    project = db.get(Project, task.project_id)
    if project is None:
        return
    assignment_statuses = list(
        db.scalars(select(TaskAssignment.status).where(TaskAssignment.task_id == task_id))
    )
    active_statuses = {
        status for status in assignment_statuses if status in ACTIVE_ASSIGNMENT_STATUSES
    }

    # Imported here to avoid a module cycle with the evaluation/review services.
    from rubricflow_api.evaluation_models import EvaluationSession, EvaluationStatus
    from rubricflow_api.review_models import (
        ReviewAssignment,
        ReviewAssignmentStatus,
        ReviewDecision,
    )

    evaluations = list(
        db.scalars(select(EvaluationSession).where(EvaluationSession.task_id == task_id))
    )
    review_rows = list(
        db.scalars(select(ReviewAssignment).where(ReviewAssignment.task_id == task_id))
    )
    reviews_by_evaluation: dict[uuid.UUID, list[ReviewAssignment]] = {}
    for review in review_rows:
        reviews_by_evaluation.setdefault(review.evaluation_id, []).append(review)

    valid_annotation_count = 0
    unresolved_review_count = 0
    assignments_by_id = {
        assignment.id: assignment
        for assignment in db.scalars(
            select(TaskAssignment).where(TaskAssignment.task_id == task_id)
        )
    }
    for evaluation in evaluations:
        assignment = assignments_by_id.get(evaluation.assignment_id)
        if assignment is None:
            continue
        if not project.review_required:
            if assignment.status in (AssignmentStatus.SUBMITTED, AssignmentStatus.APPROVED) and (
                evaluation.status is EvaluationStatus.SUBMITTED
                or (
                    project.rejected_evaluations_count_as_valid
                    and evaluation.status is EvaluationStatus.REJECTED
                )
            ):
                valid_annotation_count += 1
            continue
        evaluation_reviews = reviews_by_evaluation.get(evaluation.id, [])
        approved = assignment.status is AssignmentStatus.APPROVED and any(
            review.status == ReviewAssignmentStatus.COMPLETED.value
            and review.decision == ReviewDecision.APPROVED.value
            for review in evaluation_reviews
        )
        rejected_by_reviewer = any(
            review.status == ReviewAssignmentStatus.COMPLETED.value
            and review.decision == ReviewDecision.REJECTED.value
            for review in evaluation_reviews
        )
        if approved and (
            evaluation.status is EvaluationStatus.SUBMITTED
            or (
                evaluation.status is EvaluationStatus.REJECTED
                and project.rejected_evaluations_count_as_valid
            )
        ):
            valid_annotation_count += 1
        elif rejected_by_reviewer and project.rejected_evaluations_count_as_valid:
            valid_annotation_count += 1
        elif assignment.status is AssignmentStatus.SUBMITTED and (
            evaluation.status is EvaluationStatus.SUBMITTED
            or (
                evaluation.status is EvaluationStatus.REJECTED
                and project.rejected_evaluations_count_as_valid
            )
        ):
            unresolved_review_count += 1
    non_cancelled_statuses = [
        status for status in assignment_statuses if status is not AssignmentStatus.CANCELLED
    ]
    all_assignments_terminal = bool(non_cancelled_statuses) and not any(
        status in ACTIVE_ASSIGNMENT_STATUSES for status in non_cancelled_statuses
    )
    if project.completion_policy is CompletionPolicy.ALL_ASSIGNED:
        policy_satisfied = (
            all_assignments_terminal
            and valid_annotation_count >= 1
            and (not project.review_required or unresolved_review_count == 0)
        )
    elif project.completion_policy is CompletionPolicy.MINIMUM_REQUIRED:
        policy_satisfied = valid_annotation_count >= project.required_annotations_per_task
    else:
        policy_satisfied = valid_annotation_count >= 1

    if policy_satisfied:
        task.status = TaskStatus.COMPLETED
        return
    if AssignmentStatus.IN_PROGRESS in active_statuses:
        task.status = TaskStatus.IN_PROGRESS
    elif AssignmentStatus.RETURNED in active_statuses:
        task.status = TaskStatus.RETURNED
    elif active_statuses:
        task.status = TaskStatus.ASSIGNED
    elif project.review_required and unresolved_review_count:
        task.status = TaskStatus.AWAITING_REVIEW
    else:
        task.status = TaskStatus.PENDING


def expire_locked_assignment(
    db: Session,
    *,
    assignment: TaskAssignment,
    annotator_id: uuid.UUID,
    ip_address: str | None,
) -> bool:
    """Expire an active assignment after its row has been locked.

    Queue preflight expiration and a subsequent mutation use separate
    transactions. Rechecking the deadline while the mutation owns the row lock
    closes the boundary where an assignment could become overdue between those
    operations.
    """
    if assignment.status not in ACTIVE_ASSIGNMENT_STATUSES or assignment.expires_at is None:
        return False
    expires_at = assignment.expires_at
    if expires_at.tzinfo is None or expires_at.utcoffset() is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    else:
        expires_at = expires_at.astimezone(UTC)
    now = utc_now()
    if expires_at > now:
        return False
    assignment.status = AssignmentStatus.EXPIRED
    db.flush()
    recalculate_task_status(db, assignment.task_id)
    record_audit_event(
        db,
        "task_assignment_expired",
        True,
        user_id=annotator_id,
        ip_address=ip_address,
        details={
            "assignment_id": str(assignment.id),
            "task_id": str(assignment.task_id),
            "expired_at": now.isoformat(),
        },
    )
    db.commit()
    return True


def expire_overdue_assignments(
    db: Session,
    *,
    annotator_id: uuid.UUID,
    ip_address: str | None,
    assignment_id: uuid.UUID | None = None,
) -> list[TaskAssignment]:
    filters = [
        TaskAssignment.annotator_id == annotator_id,
        TaskAssignment.status.in_(ACTIVE_ASSIGNMENT_STATUSES),
    ]
    if assignment_id is not None:
        filters.append(TaskAssignment.id == assignment_id)
    now = utc_now()
    filters.append(TaskAssignment.expires_at <= now)
    candidates = list(
        db.scalars(
            select(TaskAssignment)
            .where(*filters)
            .order_by(TaskAssignment.id)
            .with_for_update(of=TaskAssignment)
            .execution_options(populate_existing=True)
        )
    )
    expired = candidates
    if not expired:
        return []
    for assignment in expired:
        assignment.status = AssignmentStatus.EXPIRED
    db.flush()
    for task_id in sorted({assignment.task_id for assignment in expired}):
        recalculate_task_status(db, task_id)
    for assignment in expired:
        record_audit_event(
            db,
            "task_assignment_expired",
            True,
            user_id=annotator_id,
            ip_address=ip_address,
            details={
                "assignment_id": str(assignment.id),
                "task_id": str(assignment.task_id),
                "expired_at": now.isoformat(),
            },
        )
    db.commit()
    return expired


def cancel_assignments_for_removed_member(
    db: Session,
    *,
    organization_id: uuid.UUID,
    annotator_id: uuid.UUID,
    actor_id: uuid.UUID,
    ip_address: str | None,
) -> list[TaskAssignment]:
    assignments = list(
        db.scalars(
            select(TaskAssignment)
            .join(Task, Task.id == TaskAssignment.task_id)
            .where(
                Task.organization_id == organization_id,
                TaskAssignment.annotator_id == annotator_id,
                TaskAssignment.status.in_(ACTIVE_ASSIGNMENT_STATUSES),
            )
            .order_by(TaskAssignment.id)
            .with_for_update(of=TaskAssignment)
            .execution_options(populate_existing=True)
        )
    )
    if not assignments:
        return []
    for assignment in assignments:
        assignment.status = AssignmentStatus.CANCELLED
    db.flush()
    for task_id in sorted({assignment.task_id for assignment in assignments}):
        recalculate_task_status(db, task_id)
    for assignment in assignments:
        record_audit_event(
            db,
            "task_assignment_cancelled_membership_removed",
            True,
            user_id=actor_id,
            ip_address=ip_address,
            details={
                "organization_id": str(organization_id),
                "annotator_id": str(annotator_id),
                "assignment_id": str(assignment.id),
                "task_id": str(assignment.task_id),
            },
        )
    return assignments
