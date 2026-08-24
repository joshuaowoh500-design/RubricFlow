from __future__ import annotations

import math
import uuid
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request, status
from sqlalchemy import func, select

from rubricflow_api.assignment_services import (
    expire_locked_assignment,
    expire_overdue_assignments,
    recalculate_task_status,
)
from rubricflow_api.audit import record_audit_event
from rubricflow_api.dependencies import AnnotatorUser, DbSession
from rubricflow_api.domain_models import (
    AssignmentStatus,
    MembershipRole,
    OrganizationMembership,
    Project,
    ProjectMembership,
    ProjectMembershipRole,
    Task,
    TaskAssignment,
)
from rubricflow_api.domain_schemas import (
    AssignedTaskDetail,
    AssignmentQueueItem,
    AssignmentResponse,
    Page,
    ProjectResponse,
    TaskResponse,
)
from rubricflow_api.schemas import UserResponse

router = APIRouter(prefix="/annotator", tags=["annotator"])


@router.get("/me", response_model=UserResponse)
def annotator_profile(user: AnnotatorUser):
    return user


def owned_assignment(
    db: DbSession,
    assignment_id: uuid.UUID,
    annotator_id: uuid.UUID,
    *,
    for_update: bool = False,
) -> tuple[TaskAssignment, Task, Project]:
    statement = (
        select(TaskAssignment, Task, Project)
        .join(Task, Task.id == TaskAssignment.task_id)
        .join(Project, Project.id == Task.project_id)
        .join(
            OrganizationMembership,
            (OrganizationMembership.organization_id == Task.organization_id)
            & (OrganizationMembership.user_id == annotator_id),
        )
        .where(
            TaskAssignment.id == assignment_id,
            TaskAssignment.annotator_id == annotator_id,
            OrganizationMembership.is_active.is_(True),
            OrganizationMembership.membership_role == MembershipRole.ANNOTATOR,
        )
    )
    if for_update:
        statement = statement.with_for_update(of=TaskAssignment).execution_options(
            populate_existing=True
        )
    row = db.execute(statement).one_or_none()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found")
    return row


@router.get("/assignments", response_model=Page[AssignmentQueueItem])
def assignment_queue(
    request: Request,
    db: DbSession,
    user: AnnotatorUser,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    assignment_status: Annotated[AssignmentStatus | None, Query(alias="status")] = None,
    project_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    expire_overdue_assignments(
        db,
        annotator_id=user.id,
        ip_address=request.client.host if request.client else None,
    )
    filters: list[Any] = [
        TaskAssignment.annotator_id == user.id,
        OrganizationMembership.user_id == user.id,
        OrganizationMembership.is_active.is_(True),
        OrganizationMembership.membership_role == MembershipRole.ANNOTATOR,
        ProjectMembership.user_id == user.id,
        ProjectMembership.project_role == ProjectMembershipRole.ANNOTATOR,
        ProjectMembership.is_active.is_(True),
    ]
    if assignment_status is not None:
        filters.append(TaskAssignment.status == assignment_status)
    if project_id is not None:
        filters.append(Task.project_id == project_id)
    base = (
        select(TaskAssignment, Task, Project)
        .join(Task, Task.id == TaskAssignment.task_id)
        .join(Project, Project.id == Task.project_id)
        .join(
            OrganizationMembership,
            (OrganizationMembership.organization_id == Task.organization_id)
            & (OrganizationMembership.user_id == user.id),
        )
        .join(
            ProjectMembership,
            (ProjectMembership.project_id == Task.project_id)
            & (ProjectMembership.user_id == user.id),
        )
        .where(*filters)
    )
    total = (
        db.scalar(
            select(func.count())
            .select_from(TaskAssignment)
            .join(Task, Task.id == TaskAssignment.task_id)
            .join(
                OrganizationMembership,
                (OrganizationMembership.organization_id == Task.organization_id)
                & (OrganizationMembership.user_id == user.id),
            )
            .join(
                ProjectMembership,
                (ProjectMembership.project_id == Task.project_id)
                & (ProjectMembership.user_id == user.id),
            )
            .where(*filters)
        )
        or 0
    )
    rows = db.execute(
        base.order_by(Task.priority.desc(), TaskAssignment.assigned_at, TaskAssignment.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    items = [
        AssignmentQueueItem(
            **AssignmentResponse.model_validate(assignment).model_dump(),
            project_id=project.id,
            project_name=project.name,
            external_id=task.external_id,
            priority=task.priority,
        )
        for assignment, task, project in rows
    ]
    return {
        "items": items,
        "page": page,
        "page_size": page_size,
        "total": total,
        "pages": math.ceil(total / page_size) if total else 0,
    }


@router.get("/assignments/{assignment_id}/task", response_model=AssignedTaskDetail)
def assigned_task(
    assignment_id: uuid.UUID, request: Request, db: DbSession, user: AnnotatorUser
) -> AssignedTaskDetail:
    expire_overdue_assignments(
        db,
        annotator_id=user.id,
        assignment_id=assignment_id,
        ip_address=request.client.host if request.client else None,
    )
    assignment, task, project = owned_assignment(db, assignment_id, user.id)
    return AssignedTaskDetail(
        assignment=AssignmentResponse.model_validate(assignment),
        task=TaskResponse.model_validate(task),
        project=ProjectResponse.model_validate(project),
    )


@router.post("/assignments/{assignment_id}/start", response_model=AssignmentResponse)
def start_assignment(
    assignment_id: uuid.UUID,
    request: Request,
    db: DbSession,
    user: AnnotatorUser,
) -> TaskAssignment:
    expire_overdue_assignments(
        db,
        annotator_id=user.id,
        assignment_id=assignment_id,
        ip_address=request.client.host if request.client else None,
    )
    assignment, task, _ = owned_assignment(db, assignment_id, user.id, for_update=True)
    if expire_locked_assignment(
        db,
        assignment=assignment,
        annotator_id=user.id,
        ip_address=request.client.host if request.client else None,
    ):
        raise HTTPException(status_code=409, detail="Assignment is expired")
    if assignment.status is AssignmentStatus.IN_PROGRESS:
        return assignment
    if assignment.status not in (AssignmentStatus.ASSIGNED, AssignmentStatus.RETURNED):
        raise HTTPException(status_code=409, detail="Assignment cannot be started")
    assignment.status = AssignmentStatus.IN_PROGRESS
    assignment.started_at = datetime.now(UTC)
    db.flush()
    recalculate_task_status(db, task.id)
    record_audit_event(
        db,
        "task_assignment_started",
        True,
        user_id=user.id,
        ip_address=request.client.host if request.client else None,
        details={"assignment_id": str(assignment.id)},
    )
    db.commit()
    db.refresh(assignment)
    return assignment
