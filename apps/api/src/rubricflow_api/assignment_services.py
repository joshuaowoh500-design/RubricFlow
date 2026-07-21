from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from rubricflow_api.audit import record_audit_event
from rubricflow_api.domain_models import (
    AssignmentStatus,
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


def as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def recalculate_task_status(db: Session, task_id: uuid.UUID) -> None:
    task = db.get(Task, task_id)
    if task is None:
        return
    active_statuses = set(
        db.scalars(
            select(TaskAssignment.status).where(
                TaskAssignment.task_id == task_id,
                TaskAssignment.status.in_(ACTIVE_ASSIGNMENT_STATUSES),
            )
        )
    )
    if AssignmentStatus.IN_PROGRESS in active_statuses:
        task.status = TaskStatus.IN_PROGRESS
    elif active_statuses:
        task.status = TaskStatus.ASSIGNED
    elif task.status in (TaskStatus.ASSIGNED, TaskStatus.IN_PROGRESS):
        task.status = TaskStatus.PENDING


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
        TaskAssignment.expires_at.is_not(None),
    ]
    if assignment_id is not None:
        filters.append(TaskAssignment.id == assignment_id)
    now = utc_now()
    candidates = list(db.scalars(select(TaskAssignment).where(*filters)))
    expired = [
        assignment
        for assignment in candidates
        if assignment.expires_at is not None and as_utc(assignment.expires_at) <= now
    ]
    if not expired:
        return []
    for assignment in expired:
        assignment.status = AssignmentStatus.EXPIRED
    db.flush()
    for task_id in {assignment.task_id for assignment in expired}:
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
        )
    )
    if not assignments:
        return []
    for assignment in assignments:
        assignment.status = AssignmentStatus.CANCELLED
    db.flush()
    for task_id in {assignment.task_id for assignment in assignments}:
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
