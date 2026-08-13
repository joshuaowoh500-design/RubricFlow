from __future__ import annotations

import math
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request, status
from sqlalchemy import func, or_, select

from rubricflow_api.annotator import owned_assignment
from rubricflow_api.assignment_services import expire_overdue_assignments
from rubricflow_api.dependencies import AdminUser, AnnotatorUser, DbSession
from rubricflow_api.domain_models import (
    AssignmentStatus,
    MembershipRole,
    OrganizationMembership,
    Project,
    Task,
    TaskAssignment,
    TaskBatch,
)
from rubricflow_api.domain_schemas import Page
from rubricflow_api.evaluation_models import (
    EvaluationSession,
    EvaluationStatus,
)
from rubricflow_api.evaluation_schemas import (
    AdminEvaluationDetail,
    AdminEvaluationSummary,
    BulkResponseSave,
    CriterionResponseWrite,
    EvaluationRead,
    EvaluationReject,
    NavigationRead,
    SingleResponseSave,
    VersionedAction,
)
from rubricflow_api.evaluation_service import (
    create_or_resume_session,
    evaluation_read,
    reject_evaluation,
    reset_evaluation,
    save_responses,
    submit_evaluation,
)
from rubricflow_api.models import AuditLog, User
from rubricflow_api.review_models import ReviewAssignment
from rubricflow_api.workspaces import managed_project, manager_membership

annotator_router = APIRouter(prefix="/annotator", tags=["evaluations"])
admin_router = APIRouter(prefix="/admin", tags=["admin evaluations"])
DEFAULT_NAVIGABLE_ASSIGNMENT_STATUSES = (
    AssignmentStatus.ASSIGNED,
    AssignmentStatus.IN_PROGRESS,
    AssignmentStatus.RETURNED,
    AssignmentStatus.SUBMITTED,
    AssignmentStatus.APPROVED,
)


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def owned_evaluation(
    db: DbSession, evaluation_id: uuid.UUID, annotator_id: uuid.UUID
) -> tuple[EvaluationSession, TaskAssignment, Task]:
    row = db.execute(
        select(EvaluationSession, TaskAssignment, Task)
        .join(TaskAssignment, TaskAssignment.id == EvaluationSession.assignment_id)
        .join(Task, Task.id == EvaluationSession.task_id)
        .join(
            OrganizationMembership,
            (OrganizationMembership.organization_id == EvaluationSession.organization_id)
            & (OrganizationMembership.user_id == annotator_id),
        )
        .where(
            EvaluationSession.id == evaluation_id,
            EvaluationSession.annotator_id == annotator_id,
            OrganizationMembership.is_active.is_(True),
            OrganizationMembership.membership_role == MembershipRole.ANNOTATOR,
        )
    ).one_or_none()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evaluation not found")
    return row


@annotator_router.post("/assignments/{assignment_id}/evaluation", response_model=EvaluationRead)
def start_or_resume_evaluation(
    assignment_id: uuid.UUID,
    request: Request,
    db: DbSession,
    user: AnnotatorUser,
) -> EvaluationRead:
    expire_overdue_assignments(
        db,
        annotator_id=user.id,
        assignment_id=assignment_id,
        ip_address=client_ip(request),
    )
    assignment, task, _ = owned_assignment(db, assignment_id, user.id)
    evaluation = create_or_resume_session(
        db,
        assignment=assignment,
        task=task,
        annotator_id=user.id,
        ip_address=client_ip(request),
    )
    return evaluation_read(db, evaluation)


@annotator_router.get("/assignments/{assignment_id}/evaluation", response_model=EvaluationRead)
def get_assignment_evaluation(
    assignment_id: uuid.UUID,
    request: Request,
    db: DbSession,
    user: AnnotatorUser,
) -> EvaluationRead:
    expire_overdue_assignments(
        db,
        annotator_id=user.id,
        assignment_id=assignment_id,
        ip_address=client_ip(request),
    )
    owned_assignment(db, assignment_id, user.id)
    evaluation = db.scalar(
        select(EvaluationSession).where(
            EvaluationSession.assignment_id == assignment_id,
            EvaluationSession.annotator_id == user.id,
        )
    )
    if evaluation is None:
        raise HTTPException(status_code=404, detail="Evaluation not started")
    return evaluation_read(db, evaluation)


@annotator_router.put(
    "/evaluations/{evaluation_id}/responses/{criterion_id}",
    response_model=EvaluationRead,
)
def autosave_response(
    evaluation_id: uuid.UUID,
    criterion_id: uuid.UUID,
    payload: SingleResponseSave,
    request: Request,
    db: DbSession,
    user: AnnotatorUser,
) -> EvaluationRead:
    evaluation, assignment, _ = owned_evaluation(db, evaluation_id, user.id)
    expire_overdue_assignments(
        db,
        annotator_id=user.id,
        assignment_id=assignment.id,
        ip_address=client_ip(request),
    )
    evaluation, assignment, _ = owned_evaluation(db, evaluation_id, user.id)
    write = CriterionResponseWrite(
        criterion_id=criterion_id,
        **payload.response.model_dump(),
    )
    evaluation = save_responses(
        db,
        evaluation=evaluation,
        assignment=assignment,
        expected_version=payload.version,
        writes=[write],
        actor_id=user.id,
        ip_address=client_ip(request),
    )
    return evaluation_read(db, evaluation)


@annotator_router.put("/evaluations/{evaluation_id}/responses", response_model=EvaluationRead)
def autosave_responses(
    evaluation_id: uuid.UUID,
    payload: BulkResponseSave,
    request: Request,
    db: DbSession,
    user: AnnotatorUser,
) -> EvaluationRead:
    evaluation, assignment, _ = owned_evaluation(db, evaluation_id, user.id)
    expire_overdue_assignments(
        db,
        annotator_id=user.id,
        assignment_id=assignment.id,
        ip_address=client_ip(request),
    )
    evaluation, assignment, _ = owned_evaluation(db, evaluation_id, user.id)
    evaluation = save_responses(
        db,
        evaluation=evaluation,
        assignment=assignment,
        expected_version=payload.version,
        writes=payload.responses,
        actor_id=user.id,
        ip_address=client_ip(request),
    )
    return evaluation_read(db, evaluation)


@annotator_router.post("/evaluations/{evaluation_id}/submit", response_model=EvaluationRead)
def submit(
    evaluation_id: uuid.UUID,
    payload: VersionedAction,
    request: Request,
    db: DbSession,
    user: AnnotatorUser,
) -> EvaluationRead:
    _, assignment, _ = owned_evaluation(db, evaluation_id, user.id)
    expire_overdue_assignments(
        db,
        annotator_id=user.id,
        assignment_id=assignment.id,
        ip_address=client_ip(request),
    )
    evaluation, assignment, task = owned_evaluation(db, evaluation_id, user.id)
    evaluation = submit_evaluation(
        db,
        evaluation=evaluation,
        expected_version=payload.version,
        assignment=assignment,
        task=task,
        actor_id=user.id,
        ip_address=client_ip(request),
    )
    return evaluation_read(db, evaluation)


@annotator_router.post("/evaluations/{evaluation_id}/reject", response_model=EvaluationRead)
def reject(
    evaluation_id: uuid.UUID,
    payload: EvaluationReject,
    request: Request,
    db: DbSession,
    user: AnnotatorUser,
) -> EvaluationRead:
    _, assignment, _ = owned_evaluation(db, evaluation_id, user.id)
    expire_overdue_assignments(
        db,
        annotator_id=user.id,
        assignment_id=assignment.id,
        ip_address=client_ip(request),
    )
    evaluation, assignment, task = owned_evaluation(db, evaluation_id, user.id)
    evaluation = reject_evaluation(
        db,
        evaluation=evaluation,
        expected_version=payload.version,
        reason_value=payload.rejection_reason,
        additional_comment=payload.additional_comment,
        assignment=assignment,
        task=task,
        actor_id=user.id,
        ip_address=client_ip(request),
    )
    return evaluation_read(db, evaluation)


@annotator_router.post("/evaluations/{evaluation_id}/reset", response_model=EvaluationRead)
def reset(
    evaluation_id: uuid.UUID,
    payload: VersionedAction,
    request: Request,
    db: DbSession,
    user: AnnotatorUser,
) -> EvaluationRead:
    evaluation, assignment, _ = owned_evaluation(db, evaluation_id, user.id)
    expire_overdue_assignments(
        db,
        annotator_id=user.id,
        assignment_id=assignment.id,
        ip_address=client_ip(request),
    )
    evaluation, assignment, _ = owned_evaluation(db, evaluation_id, user.id)
    evaluation = reset_evaluation(
        db,
        evaluation=evaluation,
        assignment=assignment,
        expected_version=payload.version,
        actor_id=user.id,
        ip_address=client_ip(request),
    )
    return evaluation_read(db, evaluation)


@annotator_router.get("/assignments/{assignment_id}/navigation", response_model=NavigationRead)
def assignment_navigation(
    assignment_id: uuid.UUID,
    request: Request,
    db: DbSession,
    user: AnnotatorUser,
    project_id: uuid.UUID | None = None,
    assignment_status: Annotated[AssignmentStatus | None, Query(alias="status")] = None,
) -> NavigationRead:
    expire_overdue_assignments(
        db,
        annotator_id=user.id,
        ip_address=client_ip(request),
    )
    assignment, _, _ = owned_assignment(db, assignment_id, user.id)
    filters: list[Any] = [
        TaskAssignment.annotator_id == user.id,
        OrganizationMembership.user_id == user.id,
        OrganizationMembership.is_active.is_(True),
        OrganizationMembership.membership_role == MembershipRole.ANNOTATOR,
    ]
    if project_id is not None:
        filters.append(Task.project_id == project_id)
    if assignment_status is not None:
        filters.append(TaskAssignment.status == assignment_status)
    else:
        filters.append(TaskAssignment.status.in_(DEFAULT_NAVIGABLE_ASSIGNMENT_STATUSES))
    rows = (
        db.execute(
            select(TaskAssignment.id)
            .join(Task, Task.id == TaskAssignment.task_id)
            .join(
                OrganizationMembership,
                (OrganizationMembership.organization_id == Task.organization_id)
                & (OrganizationMembership.user_id == user.id),
            )
            .where(*filters)
            .order_by(Task.priority.desc(), TaskAssignment.assigned_at, TaskAssignment.id)
        )
        .scalars()
        .all()
    )
    if assignment.id not in rows:
        raise HTTPException(status_code=404, detail="Assignment is not in the filtered queue")
    index = rows.index(assignment.id)
    return NavigationRead(
        previous_assignment_id=rows[index - 1] if index > 0 else None,
        next_assignment_id=rows[index + 1] if index + 1 < len(rows) else None,
        current_position=index + 1,
        total_assignments=len(rows),
    )


@admin_router.get("/projects/{project_id}/evaluations", response_model=Page[AdminEvaluationSummary])
def list_project_evaluations(
    project_id: uuid.UUID,
    db: DbSession,
    admin: AdminUser,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    evaluation_status: Annotated[EvaluationStatus | None, Query(alias="status")] = None,
    annotator_id: uuid.UUID | None = None,
    task_id: uuid.UUID | None = None,
    batch_id: uuid.UUID | None = None,
    submitted_from: datetime | None = None,
    submitted_to: datetime | None = None,
    outcome: Literal["submitted", "rejected"] | None = None,
    search: str | None = Query(default=None, max_length=160),
    review_status: str | None = Query(
        default=None, pattern="^(assigned|in_progress|completed|cancelled|none)$"
    ),
) -> dict[str, Any]:
    managed_project(db, project_id, admin.id)
    filters: list[Any] = [EvaluationSession.project_id == project_id]
    if evaluation_status is not None:
        filters.append(EvaluationSession.status == evaluation_status)
    if annotator_id is not None:
        filters.append(EvaluationSession.annotator_id == annotator_id)
    if task_id is not None:
        filters.append(EvaluationSession.task_id == task_id)
    if batch_id is not None:
        filters.append(Task.batch_id == batch_id)
    if submitted_from is not None:
        filters.append(
            func.coalesce(EvaluationSession.submitted_at, EvaluationSession.rejected_at)
            >= submitted_from
        )
    if submitted_to is not None:
        filters.append(
            func.coalesce(EvaluationSession.submitted_at, EvaluationSession.rejected_at)
            <= submitted_to
        )
    if outcome is not None:
        filters.append(EvaluationSession.status == EvaluationStatus(outcome))
    elif evaluation_status is None:
        filters.append(
            EvaluationSession.status.in_((EvaluationStatus.SUBMITTED, EvaluationStatus.REJECTED))
        )
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        filters.append(
            or_(
                Task.external_id.ilike(pattern),
                User.display_name.ilike(pattern),
                User.username.ilike(pattern),
            )
        )
    latest_review_status = (
        select(ReviewAssignment.status)
        .where(ReviewAssignment.evaluation_id == EvaluationSession.id)
        .order_by(ReviewAssignment.assigned_at.desc(), ReviewAssignment.id.desc())
        .limit(1)
        .scalar_subquery()
    )
    if review_status == "none":
        filters.append(latest_review_status.is_(None))
    elif review_status:
        filters.append(latest_review_status == review_status)
    total = (
        db.scalar(
            select(func.count())
            .select_from(EvaluationSession)
            .join(Task, Task.id == EvaluationSession.task_id)
            .join(User, User.id == EvaluationSession.annotator_id)
            .where(*filters)
        )
        or 0
    )
    rows = db.execute(
        select(
            EvaluationSession,
            Task,
            User,
            TaskBatch.name.label("batch_name"),
            latest_review_status.label("review_status"),
        )
        .join(Task, Task.id == EvaluationSession.task_id)
        .join(User, User.id == EvaluationSession.annotator_id)
        .outerjoin(TaskBatch, TaskBatch.id == Task.batch_id)
        .where(*filters)
        .order_by(
            func.coalesce(
                EvaluationSession.submitted_at,
                EvaluationSession.rejected_at,
                EvaluationSession.updated_at,
            ).desc(),
            EvaluationSession.id,
        )
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": [
            AdminEvaluationSummary(
                id=evaluation.id,
                task_external_id=task.external_id,
                task_id=task.id,
                annotator_id=evaluation.annotator_id,
                annotator_display_name=annotator.display_name,
                annotator_username=annotator.username,
                status=evaluation.status,
                completed_at=evaluation.submitted_at or evaluation.rejected_at,
                batch_id=task.batch_id,
                batch_name=batch_name,
                task_type=task.task_type,
                rubric_version=evaluation.rubric_version,
                review_status=review_status,
            )
            for evaluation, task, annotator, batch_name, review_status in rows
        ],
        "page": page,
        "page_size": page_size,
        "total": total,
        "pages": math.ceil(total / page_size) if total else 0,
    }


@admin_router.get("/evaluations/{evaluation_id}", response_model=AdminEvaluationDetail)
def admin_evaluation_detail(
    evaluation_id: uuid.UUID, db: DbSession, admin: AdminUser
) -> AdminEvaluationDetail:
    evaluation = db.get(EvaluationSession, evaluation_id)
    if evaluation is None:
        raise HTTPException(status_code=404, detail="Evaluation not found")
    manager_membership(db, evaluation.organization_id, admin.id)
    audit_rows = list(
        db.scalars(
            select(AuditLog)
            .where(
                (
                    AuditLog.event_type.like("evaluation_%")
                    | (AuditLog.event_type == "response_changed")
                ),
                AuditLog.details["evaluation_id"].as_string() == str(evaluation.id),
            )
            .order_by(AuditLog.created_at)
        )
    )
    actor_ids = {row.user_id for row in audit_rows if row.user_id is not None}
    actor_names = (
        {
            user.id: user.display_name
            for user in db.scalars(select(User).where(User.id.in_(actor_ids)))
        }
        if actor_ids
        else {}
    )
    audit_events = [
        {
            "event_type": row.event_type,
            "created_at": row.created_at,
            "user_id": row.user_id,
            "actor_display_name": actor_names.get(row.user_id, "System"),
        }
        for row in audit_rows
    ]
    detail = evaluation_read(db, evaluation)
    project = db.get(Project, evaluation.project_id)
    task = db.get(Task, evaluation.task_id)
    batch = db.get(TaskBatch, task.batch_id) if task and task.batch_id else None
    annotator = db.get(User, evaluation.annotator_id)
    return AdminEvaluationDetail(
        **detail.model_dump(),
        project_name=project.name if project else "Unnamed project",
        batch_name=batch.name if batch else None,
        annotator_display_name=annotator.display_name if annotator else "Former Annotator",
        annotator_username=annotator.username if annotator else "unavailable",
        audit_events=audit_events,
    )
