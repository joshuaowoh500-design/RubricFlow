from __future__ import annotations

import math
import uuid
from copy import deepcopy
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request, status
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError

from rubricflow_api.assignment_services import (
    ACTIVE_ASSIGNMENT_STATUSES,
    cancel_assignments_for_removed_member,
    recalculate_task_status,
)
from rubricflow_api.audit import record_audit_event
from rubricflow_api.dependencies import AdminUser, DbSession
from rubricflow_api.domain_models import (
    AssignmentStatus,
    MembershipRole,
    Organization,
    OrganizationMembership,
    Project,
    ProjectMembership,
    ProjectMembershipRole,
    ProjectStatus,
    ProjectType,
    Rubric,
    RubricCriterion,
    RubricStatus,
    Task,
    TaskAssignment,
    TaskBatch,
    TaskStatus,
    TaskType,
)
from rubricflow_api.domain_schemas import (
    AdminAssignmentDetail,
    AdminAssignmentResponse,
    AnnotatorWorkload,
    AssignmentCreate,
    AssignmentResponse,
    BatchCreate,
    BatchResponse,
    BatchWithTasksCreate,
    BatchWithTasksResponse,
    BulkAssignmentCreate,
    BulkTaskCreate,
    CriterionCreate,
    CriterionReorder,
    CriterionResponse,
    CriterionUpdate,
    MembershipCreate,
    MembershipResponse,
    MembershipRoleUpdate,
    OrganizationCreate,
    OrganizationResponse,
    Page,
    ProjectCreate,
    ProjectMembershipCreate,
    ProjectMembershipResponse,
    ProjectMembershipRoleUpdate,
    ProjectReadinessResponse,
    ProjectResponse,
    ProjectSettingsUpdate,
    ProjectStatusUpdate,
    RubricCreate,
    RubricResponse,
    RubricUpdate,
    TaskCreate,
    TaskResponse,
    TaskUpdate,
    ensure_criterion_configuration,
)
from rubricflow_api.evaluation_models import EvaluationSession
from rubricflow_api.models import AuditLog, User, UserRole
from rubricflow_api.project_readiness import (
    activation_blockers,
    project_readiness,
    require_published_rubric,
    require_work_creation_status,
)
from rubricflow_api.review_models import ReviewAssignment

router = APIRouter(prefix="/admin", tags=["admin workspaces"])
manager_roles = (MembershipRole.OWNER, MembershipRole.ADMIN)
allowed_project_transitions = {
    ProjectStatus.DRAFT: {ProjectStatus.ACTIVE, ProjectStatus.ARCHIVED},
    ProjectStatus.ACTIVE: {
        ProjectStatus.PAUSED,
        ProjectStatus.COMPLETED,
        ProjectStatus.ARCHIVED,
    },
    ProjectStatus.PAUSED: {
        ProjectStatus.ACTIVE,
        ProjectStatus.COMPLETED,
        ProjectStatus.ARCHIVED,
    },
    ProjectStatus.COMPLETED: {ProjectStatus.ARCHIVED},
    ProjectStatus.ARCHIVED: set(),
}


def page_result(items: list[Any], page: int, page_size: int, total: int) -> dict[str, Any]:
    return {
        "items": items,
        "page": page,
        "page_size": page_size,
        "total": total,
        "pages": math.ceil(total / page_size) if total else 0,
    }


def audit(
    db: DbSession,
    request: Request,
    user_id: uuid.UUID,
    event_type: str,
    details: dict[str, Any],
) -> None:
    record_audit_event(
        db,
        event_type,
        True,
        user_id=user_id,
        ip_address=request.client.host if request.client else None,
        details=details,
    )


def manager_membership(
    db: DbSession, organization_id: uuid.UUID, user_id: uuid.UUID
) -> OrganizationMembership:
    membership = db.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.is_active.is_(True),
            OrganizationMembership.membership_role.in_(manager_roles),
        )
    )
    if membership is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found")
    return membership


def managed_organization(
    db: DbSession,
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    for_update: bool = False,
) -> Organization:
    manager_membership(db, organization_id, user_id)
    if for_update:
        organization = db.scalar(
            select(Organization)
            .where(Organization.id == organization_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    else:
        organization = db.get(Organization, organization_id)
    if organization is None or not organization.is_active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found")
    return organization


def managed_project(
    db: DbSession,
    project_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    for_update: bool = False,
) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    manager_membership(db, project.organization_id, user_id)
    if for_update:
        project = db.scalar(
            select(Project)
            .where(Project.id == project_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if project is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    return project


def project_rubric(
    db: DbSession,
    project_id: uuid.UUID,
    rubric_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    for_update: bool = False,
) -> tuple[Project, Rubric]:
    project = managed_project(db, project_id, user_id)
    statement = select(Rubric).where(Rubric.id == rubric_id, Rubric.project_id == project.id)
    if for_update:
        statement = statement.with_for_update().execution_options(populate_existing=True)
    rubric = db.scalar(statement)
    if rubric is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Rubric not found")
    return project, rubric


def managed_rubric(
    db: DbSession,
    rubric_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    for_update: bool = False,
) -> tuple[Project, Rubric]:
    rubric = db.get(Rubric, rubric_id)
    if rubric is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Rubric not found")
    project = managed_project(db, rubric.project_id, user_id)
    if for_update:
        rubric = db.scalar(
            select(Rubric)
            .where(Rubric.id == rubric_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if rubric is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Rubric not found")
    return project, rubric


def require_draft_rubric(rubric: Rubric) -> None:
    if rubric.status is not RubricStatus.DRAFT:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only draft rubrics may be edited",
        )


def rubric_publish_errors(db: DbSession, rubric: Rubric) -> list[str]:
    from rubricflow_api.evaluation_schemas import CriterionConfiguration, InstructionSnapshot

    errors: list[str] = []
    if rubric.version < 1:
        errors.append("Rubric version must be at least 1")
    try:
        InstructionSnapshot.model_validate(rubric.instructions or {})
    except ValueError:
        errors.append("Rubric instructions are invalid")
    criteria = list(
        db.scalars(
            select(RubricCriterion)
            .where(RubricCriterion.rubric_id == rubric.id)
            .order_by(RubricCriterion.display_order)
        )
    )
    if not criteria:
        errors.append("Rubric must contain at least one criterion")
        return errors
    orders = [criterion.display_order for criterion in criteria]
    if len(orders) != len(set(orders)):
        errors.append("Criterion display order must be unique")
    final_rationale_count = 0
    for criterion in criteria:
        try:
            ensure_criterion_configuration(
                criterion.criterion_type,
                criterion.minimum_score,
                criterion.maximum_score,
                criterion.allowed_options,
                criterion.configuration or {},
            )
            configured = CriterionConfiguration.model_validate(criterion.configuration or {})
            final_rationale_count += int(configured.is_final_rationale)
        except ValueError:
            errors.append(f"Criterion '{criterion.name}' has invalid configuration")
    if final_rationale_count > 1:
        errors.append("Rubric may contain at most one final rationale criterion")
    return errors


def require_unique_final_rationale(
    db: DbSession,
    rubric_id: uuid.UUID,
    configuration: dict,
    *,
    criterion_id: uuid.UUID | None = None,
) -> None:
    from rubricflow_api.evaluation_schemas import CriterionConfiguration

    configured = CriterionConfiguration.model_validate(configuration)
    if not configured.is_final_rationale:
        return
    query = select(RubricCriterion).where(RubricCriterion.rubric_id == rubric_id)
    if criterion_id is not None:
        query = query.where(RubricCriterion.id != criterion_id)
    if any(
        CriterionConfiguration.model_validate(item.configuration or {}).is_final_rationale
        for item in db.scalars(query)
    ):
        raise HTTPException(
            status_code=422,
            detail="Rubric may contain at most one final rationale criterion",
        )


def checked_batch(db: DbSession, project_id: uuid.UUID, batch_id: uuid.UUID | None) -> None:
    if batch_id is None:
        return
    exists = db.scalar(
        select(TaskBatch.id).where(TaskBatch.id == batch_id, TaskBatch.project_id == project_id)
    )
    if exists is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid task batch")


def eligible_annotator(
    db: DbSession,
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    project_id: uuid.UUID | None = None,
    for_update: bool = False,
) -> User:
    user_statement = select(User).where(User.id == user_id)
    membership_statement = select(OrganizationMembership).where(
        OrganizationMembership.organization_id == organization_id,
        OrganizationMembership.user_id == user_id,
        OrganizationMembership.membership_role == MembershipRole.ANNOTATOR,
        OrganizationMembership.is_active.is_(True),
    )
    if for_update:
        user_statement = user_statement.with_for_update().execution_options(populate_existing=True)
        membership_statement = membership_statement.with_for_update().execution_options(
            populate_existing=True
        )
    user = db.scalar(user_statement)
    membership = db.scalar(membership_statement)
    project_membership = None
    if project_id is not None:
        project_statement = select(ProjectMembership).where(
            ProjectMembership.project_id == project_id,
            ProjectMembership.user_id == user_id,
            ProjectMembership.project_role == ProjectMembershipRole.ANNOTATOR,
            ProjectMembership.is_active.is_(True),
        )
        if for_update:
            project_statement = project_statement.with_for_update().execution_options(
                populate_existing=True
            )
        project_membership = db.scalar(project_statement)
    if (
        user is None
        or user.role is not UserRole.ANNOTATOR
        or not user.is_active
        or membership is None
        or (project_id is not None and project_membership is None)
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Annotator must be an active organization and project member",
        )
    return user


def user_role_for_membership(role: MembershipRole) -> UserRole:
    return {
        MembershipRole.ANNOTATOR: UserRole.ANNOTATOR,
        MembershipRole.REVIEWER: UserRole.REVIEWER,
        MembershipRole.ADMIN: UserRole.ADMIN,
        MembershipRole.OWNER: UserRole.ADMIN,
    }[role]


def user_role_for_project_membership(role: ProjectMembershipRole) -> UserRole:
    return {
        ProjectMembershipRole.ANNOTATOR: UserRole.ANNOTATOR,
        ProjectMembershipRole.REVIEWER: UserRole.REVIEWER,
        ProjectMembershipRole.ADMIN: UserRole.ADMIN,
    }[role]


def project_role_for_organization_membership(
    role: MembershipRole,
) -> ProjectMembershipRole:
    return {
        MembershipRole.ANNOTATOR: ProjectMembershipRole.ANNOTATOR,
        MembershipRole.REVIEWER: ProjectMembershipRole.REVIEWER,
        MembershipRole.ADMIN: ProjectMembershipRole.ADMIN,
        MembershipRole.OWNER: ProjectMembershipRole.ADMIN,
    }[role]


def project_membership_response(db: DbSession, membership: ProjectMembership) -> dict[str, Any]:
    user = db.get(User, membership.user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="Project member not found")
    return {
        "id": membership.id,
        "organization_id": membership.organization_id,
        "project_id": membership.project_id,
        "user_id": membership.user_id,
        "display_name": user.display_name,
        "username": user.username,
        "email": user.email,
        "account_role": user.role.value,
        "project_role": membership.project_role,
        "account_status": "active" if user.is_active else "inactive",
        "is_active": membership.is_active,
        "created_at": membership.created_at,
        "updated_at": membership.updated_at,
    }


def project_member_has_active_work(db: DbSession, membership: ProjectMembership) -> bool:
    if membership.project_role is ProjectMembershipRole.ANNOTATOR:
        active_assignment = db.scalar(
            select(TaskAssignment.id)
            .join(Task, Task.id == TaskAssignment.task_id)
            .where(
                Task.project_id == membership.project_id,
                TaskAssignment.annotator_id == membership.user_id,
                TaskAssignment.status.in_(ACTIVE_ASSIGNMENT_STATUSES),
            )
            .limit(1)
        )
        return active_assignment is not None
    if membership.project_role is ProjectMembershipRole.REVIEWER:
        from rubricflow_api.review_models import ReviewAssignment
        from rubricflow_api.review_service import ACTIVE_REVIEW_STATUSES

        active_review = db.scalar(
            select(ReviewAssignment.id)
            .where(
                ReviewAssignment.project_id == membership.project_id,
                ReviewAssignment.reviewer_id == membership.user_id,
                ReviewAssignment.status.in_(ACTIVE_REVIEW_STATUSES),
            )
            .limit(1)
        )
        return active_review is not None
    return False


def make_task(project: Project, payload: TaskCreate, creator_id: uuid.UUID) -> Task:
    return Task(
        organization_id=project.organization_id,
        project_id=project.id,
        batch_id=payload.batch_id,
        external_id=payload.external_id,
        task_type=payload.task_type,
        source_payload=payload.source_payload,
        task_metadata=payload.metadata,
        priority=payload.priority,
        created_by_id=creator_id,
    )


project_task_types = {
    ProjectType.TEXT_EVALUATION: {TaskType.TEXT},
    ProjectType.IMAGE_EVALUATION: {TaskType.IMAGE},
    ProjectType.AUDIO_EVALUATION: {TaskType.AUDIO},
    ProjectType.VIDEO_EVALUATION: {TaskType.VIDEO},
    ProjectType.MULTIMODAL_EVALUATION: {
        TaskType.TEXT,
        TaskType.IMAGE,
        TaskType.AUDIO,
        TaskType.VIDEO,
        TaskType.MULTIMODAL,
        TaskType.TRANSLATION,
        TaskType.PREFERENCE_COMPARISON,
    },
    ProjectType.TRANSLATION_EVALUATION: {TaskType.TRANSLATION},
    ProjectType.PREFERENCE_EVALUATION: {TaskType.PREFERENCE_COMPARISON},
    ProjectType.SEARCH_QUALITY: {TaskType.TEXT},
    ProjectType.SAFETY_EVALUATION: {TaskType.TEXT},
}


def require_compatible_task_type(project: Project, task_type: TaskType) -> None:
    if task_type not in project_task_types[project.project_type]:
        raise HTTPException(
            status_code=422,
            detail=(
                f"{task_type.value} tasks are not supported by "
                f"{project.project_type.value} projects"
            ),
        )


def editable_task(db: DbSession, project: Project, task_id: uuid.UUID) -> Task:
    task = db.scalar(
        select(Task)
        .where(Task.id == task_id, Task.project_id == project.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.status is not TaskStatus.PENDING:
        raise HTTPException(status_code=409, detail="Only pending tasks can be edited or removed")
    assignment_exists = db.scalar(
        select(TaskAssignment.id).where(TaskAssignment.task_id == task.id).limit(1)
    )
    if assignment_exists is not None:
        raise HTTPException(
            status_code=409,
            detail="Tasks with assignments cannot be edited or removed",
        )
    return task


def make_assignment(
    db: DbSession,
    task: Task,
    payload: AssignmentCreate,
    assigned_by_id: uuid.UUID,
    *,
    eligibility_locked: bool = False,
) -> TaskAssignment:
    if task.status in (TaskStatus.COMPLETED, TaskStatus.CANCELLED):
        raise HTTPException(status_code=409, detail="Task cannot receive assignments")
    if not eligibility_locked:
        eligible_annotator(
            db,
            task.organization_id,
            payload.annotator_id,
            project_id=task.project_id,
            for_update=True,
        )
    duplicate = db.scalar(
        select(TaskAssignment.id).where(
            TaskAssignment.task_id == task.id,
            TaskAssignment.annotator_id == payload.annotator_id,
            TaskAssignment.status.in_(ACTIVE_ASSIGNMENT_STATUSES),
        )
    )
    if duplicate is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Active assignment already exists"
        )
    return TaskAssignment(
        task_id=task.id,
        annotator_id=payload.annotator_id,
        assigned_by_id=assigned_by_id,
        expires_at=payload.expires_at,
    )


def admin_assignment_payload(db: DbSession, assignment: TaskAssignment) -> dict[str, Any]:
    row = db.execute(
        select(Task, Project, TaskBatch, User)
        .join(Project, Project.id == Task.project_id)
        .outerjoin(TaskBatch, TaskBatch.id == Task.batch_id)
        .join(User, User.id == assignment.annotator_id)
        .where(Task.id == assignment.task_id)
    ).one()
    task, project, batch, annotator = row
    evaluation = db.scalar(
        select(EvaluationSession).where(EvaluationSession.assignment_id == assignment.id)
    )
    review = None
    if evaluation is not None:
        review = db.scalar(
            select(ReviewAssignment)
            .where(ReviewAssignment.evaluation_id == evaluation.id)
            .order_by(ReviewAssignment.created_at.desc())
        )
    return {
        **AssignmentResponse.model_validate(assignment).model_dump(),
        "project_id": project.id,
        "project_name": project.name,
        "task_external_id": task.external_id,
        "task_status": task.status,
        "batch_id": task.batch_id,
        "batch_name": batch.name if batch else None,
        "annotator_display_name": annotator.display_name,
        "annotator_username": annotator.username,
        "annotator_email": annotator.email,
        "evaluation_status": evaluation.status.value if evaluation else None,
        "review_status": review.status if review else None,
    }


def assignment_history(db: DbSession, assignment_id: uuid.UUID) -> list[dict[str, Any]]:
    event_types = (
        "task_assigned",
        "tasks_bulk_assigned",
        "task_assignment_started",
        "task_assignment_expired",
        "task_assignment_cancelled",
        "task_assignment_cancelled_membership_removed",
        "task_reassigned",
        "evaluation_submitted",
        "review_approved",
        "review_rejected",
        "review_returned",
    )
    events = db.scalars(
        select(AuditLog).where(AuditLog.event_type.in_(event_types)).order_by(AuditLog.created_at)
    )
    identifier = str(assignment_id)

    def contains_identifier(value: Any) -> bool:
        if isinstance(value, dict):
            return any(contains_identifier(item) for item in value.values())
        if isinstance(value, list):
            return any(contains_identifier(item) for item in value)
        return str(value) == identifier

    return [
        {
            "event_type": event.event_type,
            "created_at": event.created_at,
            "actor_id": event.user_id,
            "details": event.details,
        }
        for event in events
        if contains_identifier(event.details or {})
    ]


@router.post(
    "/organizations", response_model=OrganizationResponse, status_code=status.HTTP_201_CREATED
)
def create_organization(
    payload: OrganizationCreate, request: Request, db: DbSession, admin: AdminUser
) -> Organization:
    organization = Organization(name=payload.name, slug=payload.slug, created_by_id=admin.id)
    db.add(organization)
    try:
        db.flush()
        db.add(
            OrganizationMembership(
                organization_id=organization.id,
                user_id=admin.id,
                membership_role=MembershipRole.OWNER,
            )
        )
        audit(
            db, request, admin.id, "organization_created", {"organization_id": str(organization.id)}
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Slug already exists"
        ) from None
    db.refresh(organization)
    return organization


@router.get("/organizations", response_model=Page[OrganizationResponse])
def list_organizations(
    db: DbSession,
    admin: AdminUser,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    search: str | None = Query(default=None, max_length=160),
) -> dict[str, Any]:
    membership_filter = (
        OrganizationMembership.user_id == admin.id,
        OrganizationMembership.is_active.is_(True),
        OrganizationMembership.membership_role.in_(manager_roles),
    )
    filters: list[Any] = [*membership_filter, Organization.is_active.is_(True)]
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        filters.append(or_(Organization.name.ilike(pattern), Organization.slug.ilike(pattern)))
    total = (
        db.scalar(select(func.count(Organization.id)).join(OrganizationMembership).where(*filters))
        or 0
    )
    items = list(
        db.scalars(
            select(Organization)
            .join(OrganizationMembership)
            .where(*filters)
            .order_by(Organization.name, Organization.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    return page_result(items, page, page_size, total)


@router.post(
    "/organizations/{organization_id}/members",
    response_model=MembershipResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_member(
    organization_id: uuid.UUID,
    payload: MembershipCreate,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> OrganizationMembership:
    managed_organization(db, organization_id, admin.id, for_update=True)
    actor_membership = manager_membership(db, organization_id, admin.id)
    if (
        payload.membership_role is MembershipRole.OWNER
        and actor_membership.membership_role is not MembershipRole.OWNER
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only an organization owner may grant ownership",
        )
    user = db.get(User, payload.user_id)
    expected_role = user_role_for_membership(payload.membership_role)
    if user is None or not user.is_active or user.role is not expected_role:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="User role is incompatible"
        )
    existing = db.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == payload.user_id,
        )
    )
    if existing is not None:
        if existing.is_active:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="Member already exists"
            )
        existing.is_active = True
        existing.membership_role = payload.membership_role
        membership = existing
    else:
        membership = OrganizationMembership(
            organization_id=organization_id,
            user_id=payload.user_id,
            membership_role=payload.membership_role,
        )
        db.add(membership)
    try:
        db.flush()
        audit(
            db,
            request,
            admin.id,
            "organization_member_added",
            {"organization_id": str(organization_id), "user_id": str(payload.user_id)},
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Member already exists"
        ) from None
    db.refresh(membership)
    return membership


@router.patch(
    "/organizations/{organization_id}/members/{user_id}",
    response_model=MembershipResponse,
)
def update_member_role(
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: MembershipRoleUpdate,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> OrganizationMembership:
    actor_membership = manager_membership(db, organization_id, admin.id)
    target = db.scalar(
        select(OrganizationMembership)
        .where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.is_active.is_(True),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if target is None:
        raise HTTPException(status_code=404, detail="Member not found")
    if target.membership_role is payload.membership_role:
        return target
    ownership_change = (
        target.membership_role is MembershipRole.OWNER
        or payload.membership_role is MembershipRole.OWNER
    )
    if ownership_change and actor_membership.membership_role is not MembershipRole.OWNER:
        raise HTTPException(
            status_code=403,
            detail="Only an organization owner may grant or remove ownership",
        )
    if target.membership_role is MembershipRole.OWNER:
        db.scalar(select(Organization).where(Organization.id == organization_id).with_for_update())
        active_owner_count = (
            db.scalar(
                select(func.count())
                .select_from(OrganizationMembership)
                .join(User, User.id == OrganizationMembership.user_id)
                .where(
                    OrganizationMembership.organization_id == organization_id,
                    OrganizationMembership.membership_role == MembershipRole.OWNER,
                    OrganizationMembership.is_active.is_(True),
                    User.id != target.user_id,
                    User.is_active.is_(True),
                    User.deleted_at.is_(None),
                )
            )
            or 0
        )
        if active_owner_count == 0:
            raise HTTPException(
                status_code=409,
                detail="Cannot change the final active organization owner",
            )
    user = db.get(User, user_id)
    if (
        user is None
        or not user.is_active
        or user.role is not user_role_for_membership(payload.membership_role)
    ):
        raise HTTPException(status_code=400, detail="User role is incompatible")
    previous_role = target.membership_role
    target.membership_role = payload.membership_role
    db.execute(
        update(ProjectMembership)
        .where(
            ProjectMembership.organization_id == organization_id,
            ProjectMembership.user_id == user_id,
            ProjectMembership.is_active.is_(True),
        )
        .values(
            project_role=project_role_for_organization_membership(payload.membership_role),
            updated_at=datetime.now(UTC),
        )
    )
    audit(
        db,
        request,
        admin.id,
        "organization_member_role_changed",
        {
            "organization_id": str(organization_id),
            "user_id": str(user_id),
            "previous_role": previous_role.value,
            "new_role": payload.membership_role.value,
        },
    )
    db.commit()
    db.refresh(target)
    return target


@router.get("/organizations/{organization_id}/members", response_model=Page[MembershipResponse])
def list_members(
    organization_id: uuid.UUID,
    db: DbSession,
    admin: AdminUser,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    search: str | None = Query(default=None, max_length=160),
    role: MembershipRole | None = None,
    membership_status: Annotated[str, Query(pattern="^(active|inactive|all)$")] = "active",
    account_status: Annotated[str, Query(pattern="^(active|inactive|all)$")] = "all",
) -> dict[str, Any]:
    managed_organization(db, organization_id, admin.id)
    filters: list[Any] = [OrganizationMembership.organization_id == organization_id]
    if membership_status != "all":
        filters.append(OrganizationMembership.is_active.is_(membership_status == "active"))
    if role is not None:
        filters.append(OrganizationMembership.membership_role == role)
    if account_status != "all":
        filters.append(User.is_active.is_(account_status == "active"))
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        filters.append(
            or_(
                User.display_name.ilike(pattern),
                User.username.ilike(pattern),
                User.email.ilike(pattern),
            )
        )
    total = (
        db.scalar(
            select(func.count()).select_from(OrganizationMembership).join(User).where(*filters)
        )
        or 0
    )
    items = list(
        db.scalars(
            select(OrganizationMembership)
            .join(User)
            .where(*filters)
            .order_by(
                User.display_name, OrganizationMembership.created_at, OrganizationMembership.id
            )
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    return page_result(items, page, page_size, total)


@router.delete("/organizations/{organization_id}/members/{user_id}", status_code=204)
def remove_member(
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> None:
    membership = manager_membership(db, organization_id, admin.id)
    target = db.scalar(
        select(OrganizationMembership)
        .where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.is_active.is_(True),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found")
    if target.membership_role is MembershipRole.OWNER:
        if membership.membership_role is not MembershipRole.OWNER:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only an organization owner may remove an owner",
            )
        db.scalar(select(Organization).where(Organization.id == organization_id).with_for_update())
        active_owner_count = (
            db.scalar(
                select(func.count())
                .select_from(OrganizationMembership)
                .join(User, User.id == OrganizationMembership.user_id)
                .where(
                    OrganizationMembership.organization_id == organization_id,
                    OrganizationMembership.membership_role == MembershipRole.OWNER,
                    OrganizationMembership.is_active.is_(True),
                    User.id != target.user_id,
                    User.is_active.is_(True),
                    User.deleted_at.is_(None),
                )
            )
            or 0
        )
        if active_owner_count == 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot remove the final active organization owner",
            )
    if target.id == membership.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot remove yourself"
        )
    if target.membership_role is MembershipRole.ANNOTATOR:
        cancel_assignments_for_removed_member(
            db,
            organization_id=organization_id,
            annotator_id=target.user_id,
            actor_id=admin.id,
            ip_address=request.client.host if request.client else None,
        )
    elif target.membership_role is MembershipRole.REVIEWER:
        from rubricflow_api.review_service import cancel_reviews_for_removed_member

        cancel_reviews_for_removed_member(
            db,
            organization_id=organization_id,
            reviewer_id=target.user_id,
            actor_id=admin.id,
            ip_address=request.client.host if request.client else None,
        )
    db.execute(
        update(ProjectMembership)
        .where(
            ProjectMembership.organization_id == organization_id,
            ProjectMembership.user_id == user_id,
            ProjectMembership.is_active.is_(True),
        )
        .values(is_active=False, updated_at=datetime.now(UTC))
    )
    target.is_active = False
    audit(
        db,
        request,
        admin.id,
        "organization_member_removed",
        {"organization_id": str(organization_id), "user_id": str(user_id)},
    )
    db.commit()


@router.post(
    "/organizations/{organization_id}/projects",
    response_model=ProjectResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_project(
    organization_id: uuid.UUID,
    payload: ProjectCreate,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> Project:
    managed_organization(db, organization_id, admin.id)
    project = Project(
        organization_id=organization_id,
        created_by_id=admin.id,
        **payload.model_dump(),
    )
    db.add(project)
    try:
        db.flush()
        audit(db, request, admin.id, "project_created", {"project_id": str(project.id)})
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Project slug already exists"
        ) from None
    db.refresh(project)
    return project


@router.get("/organizations/{organization_id}/projects", response_model=Page[ProjectResponse])
def list_projects(
    organization_id: uuid.UUID,
    db: DbSession,
    admin: AdminUser,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    project_status: Annotated[ProjectStatus | None, Query(alias="status")] = None,
    search: str | None = Query(default=None, max_length=160),
) -> dict[str, Any]:
    managed_organization(db, organization_id, admin.id)
    filters: list[Any] = [Project.organization_id == organization_id]
    if project_status is not None:
        filters.append(Project.status == project_status)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        filters.append(or_(Project.name.ilike(pattern), Project.slug.ilike(pattern)))
    total = db.scalar(select(func.count()).select_from(Project).where(*filters)) or 0
    items = list(
        db.scalars(
            select(Project)
            .where(*filters)
            .order_by(Project.created_at.desc(), Project.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    return page_result(items, page, page_size, total)


@router.get("/projects/{project_id}", response_model=ProjectResponse)
def get_project(project_id: uuid.UUID, db: DbSession, admin: AdminUser) -> Project:
    return managed_project(db, project_id, admin.id)


@router.get("/projects/{project_id}/readiness", response_model=ProjectReadinessResponse)
def get_project_readiness(project_id: uuid.UUID, db: DbSession, admin: AdminUser) -> dict[str, Any]:
    project = managed_project(db, project_id, admin.id)
    result = project_readiness(db, project)
    result["allowed_transitions"] = sorted(
        allowed_project_transitions[project.status], key=lambda item: item.value
    )
    return result


@router.post(
    "/projects/{project_id}/members",
    response_model=ProjectMembershipResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_project_member(
    project_id: uuid.UUID,
    payload: ProjectMembershipCreate,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> dict[str, Any]:
    project = managed_project(db, project_id, admin.id)
    user = db.get(User, payload.user_id)
    organization_membership = db.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == project.organization_id,
            OrganizationMembership.user_id == payload.user_id,
            OrganizationMembership.is_active.is_(True),
        )
    )
    if (
        user is None
        or not user.is_active
        or organization_membership is None
        or user.role is not user_role_for_project_membership(payload.project_role)
        or project_role_for_organization_membership(organization_membership.membership_role)
        is not payload.project_role
    ):
        raise HTTPException(
            status_code=400,
            detail="Project member must have a compatible active organization membership",
        )
    existing = db.scalar(
        select(ProjectMembership).where(
            ProjectMembership.project_id == project_id,
            ProjectMembership.user_id == payload.user_id,
        )
    )
    if existing is not None:
        if existing.is_active:
            raise HTTPException(status_code=409, detail="Project member already exists")
        existing.is_active = True
        existing.project_role = payload.project_role
        existing.updated_at = datetime.now(UTC)
        membership = existing
    else:
        membership = ProjectMembership(
            organization_id=project.organization_id,
            project_id=project.id,
            user_id=payload.user_id,
            project_role=payload.project_role,
        )
        db.add(membership)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Project member already exists") from None
    audit(
        db,
        request,
        admin.id,
        "project_member_added",
        {
            "project_id": str(project_id),
            "user_id": str(payload.user_id),
            "project_role": payload.project_role.value,
        },
    )
    db.commit()
    db.refresh(membership)
    return project_membership_response(db, membership)


@router.get("/projects/{project_id}/members", response_model=Page[ProjectMembershipResponse])
def list_project_members(
    project_id: uuid.UUID,
    db: DbSession,
    admin: AdminUser,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    search: str | None = Query(default=None, max_length=160),
    role: ProjectMembershipRole | None = None,
    membership_status: Annotated[str, Query(pattern="^(active|inactive|all)$")] = "active",
    account_status: Annotated[str, Query(pattern="^(active|inactive|all)$")] = "all",
) -> dict[str, Any]:
    managed_project(db, project_id, admin.id)
    filters: list[Any] = [ProjectMembership.project_id == project_id]
    if membership_status != "all":
        filters.append(ProjectMembership.is_active.is_(membership_status == "active"))
    if role is not None:
        filters.append(ProjectMembership.project_role == role)
    if account_status != "all":
        filters.append(User.is_active.is_(account_status == "active"))
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        filters.append(
            or_(
                User.display_name.ilike(pattern),
                User.username.ilike(pattern),
                User.email.ilike(pattern),
            )
        )
    total = (
        db.scalar(
            select(func.count())
            .select_from(ProjectMembership)
            .join(User, User.id == ProjectMembership.user_id)
            .where(*filters)
        )
        or 0
    )
    memberships = list(
        db.scalars(
            select(ProjectMembership)
            .join(User, User.id == ProjectMembership.user_id)
            .where(*filters)
            .order_by(User.display_name, ProjectMembership.created_at, ProjectMembership.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    return page_result(
        [project_membership_response(db, membership) for membership in memberships],
        page,
        page_size,
        total,
    )


@router.patch(
    "/projects/{project_id}/members/{user_id}",
    response_model=ProjectMembershipResponse,
)
def update_project_member_role(
    project_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: ProjectMembershipRoleUpdate,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> dict[str, Any]:
    project = managed_project(db, project_id, admin.id)
    membership = db.scalar(
        select(ProjectMembership)
        .where(
            ProjectMembership.project_id == project_id,
            ProjectMembership.user_id == user_id,
            ProjectMembership.is_active.is_(True),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if membership is None:
        raise HTTPException(status_code=404, detail="Project member not found")
    user = db.get(User, user_id)
    organization_membership = db.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == project.organization_id,
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.is_active.is_(True),
        )
    )
    if (
        user is None
        or not user.is_active
        or organization_membership is None
        or user.role is not user_role_for_project_membership(payload.project_role)
        or project_role_for_organization_membership(organization_membership.membership_role)
        is not payload.project_role
    ):
        raise HTTPException(status_code=400, detail="User role is incompatible")
    previous_role = membership.project_role
    membership.project_role = payload.project_role
    membership.updated_at = datetime.now(UTC)
    audit(
        db,
        request,
        admin.id,
        "project_member_role_changed",
        {
            "project_id": str(project_id),
            "user_id": str(user_id),
            "previous_role": previous_role.value,
            "new_role": payload.project_role.value,
        },
    )
    db.commit()
    db.refresh(membership)
    return project_membership_response(db, membership)


@router.delete("/projects/{project_id}/members/{user_id}", status_code=204)
def remove_project_member(
    project_id: uuid.UUID,
    user_id: uuid.UUID,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> None:
    managed_project(db, project_id, admin.id)
    membership = db.scalar(
        select(ProjectMembership)
        .where(
            ProjectMembership.project_id == project_id,
            ProjectMembership.user_id == user_id,
            ProjectMembership.is_active.is_(True),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if membership is None:
        raise HTTPException(status_code=404, detail="Project member not found")
    if project_member_has_active_work(db, membership):
        raise HTTPException(
            status_code=409,
            detail="Project membership cannot be removed while active work remains",
        )
    membership.is_active = False
    membership.updated_at = datetime.now(UTC)
    audit(
        db,
        request,
        admin.id,
        "project_member_removed",
        {"project_id": str(project_id), "user_id": str(user_id)},
    )
    db.commit()


@router.patch("/projects/{project_id}/status", response_model=ProjectResponse)
def update_project_status(
    project_id: uuid.UUID,
    payload: ProjectStatusUpdate,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> Project:
    project = managed_project(db, project_id, admin.id, for_update=True)
    if payload.status == project.status:
        return project
    if payload.status not in allowed_project_transitions[project.status]:
        raise HTTPException(status_code=409, detail="Invalid project status transition")
    if payload.status is ProjectStatus.ACTIVE:
        blockers = activation_blockers(db, project)
        if blockers:
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "Project is not ready to activate",
                    "errors": blockers,
                },
            )
    previous = project.status
    project.status = payload.status
    audit(
        db,
        request,
        admin.id,
        "project_status_changed",
        {"project_id": str(project.id), "from": previous.value, "to": project.status.value},
    )
    db.commit()
    db.refresh(project)
    return project


@router.patch("/projects/{project_id}/settings", response_model=ProjectResponse)
def update_project_settings(
    project_id: uuid.UUID,
    payload: ProjectSettingsUpdate,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> Project:
    project = managed_project(db, project_id, admin.id, for_update=True)
    if project.status in (ProjectStatus.COMPLETED, ProjectStatus.ARCHIVED):
        raise HTTPException(
            status_code=409,
            detail=(
                f"Project settings cannot be changed while the project is {project.status.value}"
            ),
        )
    previous = {
        "required_annotations_per_task": project.required_annotations_per_task,
        "review_required": project.review_required,
        "completion_policy": project.completion_policy.value,
        "rejected_evaluations_count_as_valid": project.rejected_evaluations_count_as_valid,
    }
    for key, value in payload.model_dump().items():
        setattr(project, key, value)
    db.flush()
    if previous["review_required"] and not project.review_required:
        from rubricflow_api.review_service import cancel_reviews_for_disabled_project

        cancel_reviews_for_disabled_project(
            db,
            project_id=project.id,
            actor_id=admin.id,
            ip_address=request.client.host if request.client else None,
        )
    for task_id in db.scalars(
        select(Task.id).where(Task.project_id == project.id).order_by(Task.id)
    ):
        recalculate_task_status(db, task_id)
    audit(
        db,
        request,
        admin.id,
        "project_completion_settings_changed",
        {
            "project_id": str(project.id),
            "previous": previous,
            "current": payload.model_dump(mode="json"),
        },
    )
    db.commit()
    db.refresh(project)
    return project


@router.post(
    "/projects/{project_id}/rubrics",
    response_model=RubricResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_rubric(
    project_id: uuid.UUID,
    payload: RubricCreate,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> Rubric:
    project = managed_project(db, project_id, admin.id, for_update=True)
    rubric = Rubric(
        organization_id=project.organization_id,
        project_id=project.id,
        created_by_id=admin.id,
        **payload.model_dump(),
    )
    db.add(rubric)
    try:
        db.flush()
        audit(db, request, admin.id, "rubric_created", {"rubric_id": str(rubric.id)})
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Rubric version already exists") from None
    db.refresh(rubric)
    return rubric


@router.get("/projects/{project_id}/rubrics", response_model=list[RubricResponse])
def list_rubrics(project_id: uuid.UUID, db: DbSession, admin: AdminUser) -> list[Rubric]:
    managed_project(db, project_id, admin.id)
    return list(
        db.scalars(
            select(Rubric).where(Rubric.project_id == project_id).order_by(Rubric.version.desc())
        )
    )


@router.patch(
    "/projects/{project_id}/rubrics/{rubric_id}",
    response_model=RubricResponse,
)
def update_rubric(
    project_id: uuid.UUID,
    rubric_id: uuid.UUID,
    payload: RubricUpdate,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> Rubric:
    _, rubric = project_rubric(db, project_id, rubric_id, admin.id, for_update=True)
    require_draft_rubric(rubric)
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(rubric, key, value)
    audit(db, request, admin.id, "rubric_updated", {"rubric_id": str(rubric.id)})
    db.commit()
    db.refresh(rubric)
    return rubric


@router.post("/rubrics/{rubric_id}/publish", response_model=RubricResponse)
def publish_rubric(
    rubric_id: uuid.UUID,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> Rubric:
    _, rubric = managed_rubric(db, rubric_id, admin.id, for_update=True)
    require_draft_rubric(rubric)
    errors = rubric_publish_errors(db, rubric)
    if errors:
        record_audit_event(
            db,
            "rubric_publish_failed",
            False,
            user_id=admin.id,
            ip_address=request.client.host if request.client else None,
            details={"rubric_id": str(rubric.id), "errors": errors},
        )
        db.commit()
        raise HTTPException(
            status_code=422, detail={"message": "Rubric cannot be published", "errors": errors}
        )
    rubric.status = RubricStatus.PUBLISHED
    audit(db, request, admin.id, "rubric_published", {"rubric_id": str(rubric.id)})
    db.commit()
    db.refresh(rubric)
    return rubric


@router.post("/rubrics/{rubric_id}/archive", response_model=RubricResponse)
def archive_rubric(
    rubric_id: uuid.UUID,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> Rubric:
    project, _ = managed_rubric(db, rubric_id, admin.id)
    project = managed_project(db, project.id, admin.id, for_update=True)
    _, rubric = managed_rubric(db, rubric_id, admin.id, for_update=True)
    if rubric.status is not RubricStatus.PUBLISHED:
        raise HTTPException(status_code=409, detail="Only published rubrics may be archived")
    another_published = db.scalar(
        select(Rubric.id).where(
            Rubric.project_id == project.id,
            Rubric.id != rubric.id,
            Rubric.status == RubricStatus.PUBLISHED,
        )
    )
    has_active_assignments = db.scalar(
        select(TaskAssignment.id)
        .join(Task, Task.id == TaskAssignment.task_id)
        .where(
            Task.project_id == project.id,
            TaskAssignment.status.in_(ACTIVE_ASSIGNMENT_STATUSES),
        )
        .limit(1)
    )
    if another_published is None and has_active_assignments is not None:
        raise HTTPException(
            status_code=409,
            detail="Cannot archive the only published rubric while active assignments remain",
        )
    rubric.status = RubricStatus.ARCHIVED
    audit(db, request, admin.id, "rubric_archived", {"rubric_id": str(rubric.id)})
    db.commit()
    db.refresh(rubric)
    return rubric


@router.post(
    "/rubrics/{rubric_id}/versions",
    response_model=RubricResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_rubric_version(
    rubric_id: uuid.UUID,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> Rubric:
    project, source = managed_rubric(db, rubric_id, admin.id)
    project = managed_project(db, project.id, admin.id, for_update=True)
    _, source = managed_rubric(db, rubric_id, admin.id, for_update=True)
    latest_version = (
        db.scalar(select(func.max(Rubric.version)).where(Rubric.project_id == project.id)) or 0
    )
    clone = Rubric(
        organization_id=source.organization_id,
        project_id=source.project_id,
        name=source.name,
        description=source.description,
        instructions=deepcopy(source.instructions),
        version=latest_version + 1,
        status=RubricStatus.DRAFT,
        created_by_id=admin.id,
    )
    db.add(clone)
    try:
        db.flush()
        criteria = list(
            db.scalars(
                select(RubricCriterion)
                .where(RubricCriterion.rubric_id == source.id)
                .order_by(RubricCriterion.display_order)
            )
        )
        for criterion in criteria:
            db.add(
                RubricCriterion(
                    rubric_id=clone.id,
                    name=criterion.name,
                    description=criterion.description,
                    display_order=criterion.display_order,
                    criterion_type=criterion.criterion_type,
                    is_required=criterion.is_required,
                    minimum_score=criterion.minimum_score,
                    maximum_score=criterion.maximum_score,
                    allowed_options=deepcopy(criterion.allowed_options),
                    configuration=deepcopy(criterion.configuration),
                )
            )
        audit(
            db,
            request,
            admin.id,
            "rubric_version_created",
            {
                "rubric_id": str(clone.id),
                "source_rubric_id": str(source.id),
                "version": clone.version,
            },
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Rubric version already exists") from None
    db.refresh(clone)
    return clone


@router.post(
    "/projects/{project_id}/rubrics/{rubric_id}/criteria",
    response_model=CriterionResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_criterion(
    project_id: uuid.UUID,
    rubric_id: uuid.UUID,
    payload: CriterionCreate,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> RubricCriterion:
    _, rubric = project_rubric(db, project_id, rubric_id, admin.id, for_update=True)
    require_draft_rubric(rubric)
    require_unique_final_rationale(db, rubric.id, payload.configuration)
    criterion = RubricCriterion(rubric_id=rubric.id, **payload.model_dump())
    db.add(criterion)
    try:
        db.flush()
        audit(
            db, request, admin.id, "rubric_criterion_created", {"criterion_id": str(criterion.id)}
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Criterion order already exists") from None
    db.refresh(criterion)
    return criterion


@router.get(
    "/projects/{project_id}/rubrics/{rubric_id}/criteria",
    response_model=list[CriterionResponse],
)
def list_criteria(
    project_id: uuid.UUID, rubric_id: uuid.UUID, db: DbSession, admin: AdminUser
) -> list[RubricCriterion]:
    project_rubric(db, project_id, rubric_id, admin.id)
    return list(
        db.scalars(
            select(RubricCriterion)
            .where(RubricCriterion.rubric_id == rubric_id)
            .order_by(RubricCriterion.display_order)
        )
    )


@router.patch(
    "/projects/{project_id}/rubrics/{rubric_id}/criteria/{criterion_id}",
    response_model=CriterionResponse,
)
def update_criterion(
    project_id: uuid.UUID,
    rubric_id: uuid.UUID,
    criterion_id: uuid.UUID,
    payload: CriterionUpdate,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> RubricCriterion:
    _, rubric = project_rubric(db, project_id, rubric_id, admin.id, for_update=True)
    require_draft_rubric(rubric)
    criterion = db.scalar(
        select(RubricCriterion).where(
            RubricCriterion.id == criterion_id, RubricCriterion.rubric_id == rubric_id
        )
    )
    if criterion is None:
        raise HTTPException(status_code=404, detail="Criterion not found")
    values = payload.model_dump(exclude_unset=True)
    minimum = values.get("minimum_score", criterion.minimum_score)
    maximum = values.get("maximum_score", criterion.maximum_score)
    if minimum is not None and maximum is not None and minimum > maximum:
        raise HTTPException(status_code=422, detail="minimum_score cannot exceed maximum_score")
    try:
        ensure_criterion_configuration(
            values.get("criterion_type", criterion.criterion_type),
            minimum,
            maximum,
            values.get("allowed_options", criterion.allowed_options),
            values.get("configuration", criterion.configuration),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    require_unique_final_rationale(
        db,
        rubric.id,
        values.get("configuration", criterion.configuration),
        criterion_id=criterion.id,
    )
    for key, value in values.items():
        setattr(criterion, key, value)
    audit(db, request, admin.id, "rubric_criterion_updated", {"criterion_id": str(criterion.id)})
    db.commit()
    db.refresh(criterion)
    return criterion


@router.delete(
    "/projects/{project_id}/rubrics/{rubric_id}/criteria/{criterion_id}", status_code=204
)
def delete_criterion(
    project_id: uuid.UUID,
    rubric_id: uuid.UUID,
    criterion_id: uuid.UUID,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> None:
    _, rubric = project_rubric(db, project_id, rubric_id, admin.id, for_update=True)
    require_draft_rubric(rubric)
    criterion = db.scalar(
        select(RubricCriterion).where(
            RubricCriterion.id == criterion_id, RubricCriterion.rubric_id == rubric_id
        )
    )
    if criterion is None:
        raise HTTPException(status_code=404, detail="Criterion not found")
    remaining = list(
        db.scalars(
            select(RubricCriterion)
            .where(
                RubricCriterion.rubric_id == rubric_id,
                RubricCriterion.id != criterion_id,
            )
            .order_by(RubricCriterion.display_order)
        )
    )
    db.delete(criterion)
    db.flush()
    temporary_base = max(
        (item.display_order for item in remaining),
        default=0,
    ) + len(remaining)
    for index, item in enumerate(remaining, start=1):
        item.display_order = temporary_base + index
    db.flush()
    for index, item in enumerate(remaining):
        item.display_order = index
    audit(db, request, admin.id, "rubric_criterion_deleted", {"criterion_id": str(criterion_id)})
    db.commit()


@router.post(
    "/projects/{project_id}/rubrics/{rubric_id}/criteria/reorder",
    response_model=list[CriterionResponse],
)
def reorder_criteria(
    project_id: uuid.UUID,
    rubric_id: uuid.UUID,
    payload: CriterionReorder,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> list[RubricCriterion]:
    _, rubric = project_rubric(db, project_id, rubric_id, admin.id, for_update=True)
    require_draft_rubric(rubric)
    criteria = list(
        db.scalars(select(RubricCriterion).where(RubricCriterion.rubric_id == rubric_id))
    )
    by_id = {criterion.id: criterion for criterion in criteria}
    if len(payload.criterion_ids) != len(set(payload.criterion_ids)) or set(
        payload.criterion_ids
    ) != set(by_id):
        raise HTTPException(
            status_code=422, detail="Reorder must include each criterion exactly once"
        )
    temporary_base = max((criterion.display_order for criterion in criteria), default=0) + len(
        criteria
    )
    for index, criterion in enumerate(criteria, start=1):
        criterion.display_order = temporary_base + index
    db.flush()
    for index, criterion_id in enumerate(payload.criterion_ids):
        by_id[criterion_id].display_order = index
    audit(db, request, admin.id, "rubric_criteria_reordered", {"rubric_id": str(rubric_id)})
    db.commit()
    return [by_id[criterion_id] for criterion_id in payload.criterion_ids]


@router.post(
    "/projects/{project_id}/batches",
    response_model=BatchResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_batch(
    project_id: uuid.UUID,
    payload: BatchCreate,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> TaskBatch:
    project = managed_project(db, project_id, admin.id)
    require_work_creation_status(project)
    batch = TaskBatch(project_id=project.id, created_by_id=admin.id, **payload.model_dump())
    db.add(batch)
    db.flush()
    audit(db, request, admin.id, "task_batch_created", {"batch_id": str(batch.id)})
    db.commit()
    db.refresh(batch)
    return batch


@router.get("/projects/{project_id}/batches", response_model=Page[BatchResponse])
def list_batches(
    project_id: uuid.UUID,
    db: DbSession,
    admin: AdminUser,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    search: str | None = Query(default=None, max_length=160),
) -> dict[str, Any]:
    managed_project(db, project_id, admin.id)
    filters: list[Any] = [TaskBatch.project_id == project_id]
    if search and search.strip():
        filters.append(TaskBatch.name.ilike(f"%{search.strip()}%"))
    total = db.scalar(select(func.count()).select_from(TaskBatch).where(*filters)) or 0
    rows = db.execute(
        select(TaskBatch, func.count(Task.id).label("task_count"))
        .outerjoin(Task, Task.batch_id == TaskBatch.id)
        .where(*filters)
        .group_by(TaskBatch.id)
        .order_by(TaskBatch.created_at.desc(), TaskBatch.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    items = [
        BatchResponse.model_validate(batch).model_copy(update={"task_count": task_count})
        for batch, task_count in rows
    ]
    return page_result(items, page, page_size, total)


@router.post(
    "/projects/{project_id}/tasks",
    response_model=TaskResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_task(
    project_id: uuid.UUID,
    payload: TaskCreate,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> Task:
    project = managed_project(db, project_id, admin.id, for_update=True)
    require_work_creation_status(project)
    require_compatible_task_type(project, payload.task_type)
    checked_batch(db, project.id, payload.batch_id)
    task = make_task(project, payload, admin.id)
    db.add(task)
    try:
        db.flush()
        audit(db, request, admin.id, "task_created", {"task_id": str(task.id)})
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Task external_id already exists") from None
    db.refresh(task)
    return task


@router.post(
    "/projects/{project_id}/tasks/bulk",
    response_model=list[TaskResponse],
    status_code=status.HTTP_201_CREATED,
)
def bulk_create_tasks(
    project_id: uuid.UUID,
    payload: BulkTaskCreate,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> list[Task]:
    project = managed_project(db, project_id, admin.id, for_update=True)
    require_work_creation_status(project)
    if len({item.external_id for item in payload.tasks}) != len(payload.tasks):
        raise HTTPException(status_code=422, detail="external_id values must be unique")
    tasks: list[Task] = []
    for item in payload.tasks:
        require_compatible_task_type(project, item.task_type)
        checked_batch(db, project.id, item.batch_id)
        task = make_task(project, item, admin.id)
        db.add(task)
        tasks.append(task)
    try:
        db.flush()
        audit(
            db,
            request,
            admin.id,
            "tasks_bulk_created",
            {"project_id": str(project.id), "count": len(tasks)},
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409, detail="One or more external_id values already exist"
        ) from None
    return tasks


@router.post(
    "/projects/{project_id}/batches/with-tasks",
    response_model=BatchWithTasksResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_batch_with_tasks(
    project_id: uuid.UUID,
    payload: BatchWithTasksCreate,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> dict[str, Any]:
    project = managed_project(db, project_id, admin.id, for_update=True)
    require_work_creation_status(project)
    external_ids = [item.external_id for item in payload.tasks]
    if len(external_ids) != len(set(external_ids)):
        raise HTTPException(status_code=422, detail="external_id values must be unique")
    for item in payload.tasks:
        require_compatible_task_type(project, item.task_type)
        if item.batch_id is not None:
            raise HTTPException(
                status_code=422,
                detail="Batch task entries must not provide batch_id",
            )
    batch = TaskBatch(
        project_id=project.id,
        name=payload.name.strip(),
        description=payload.description,
        created_by_id=admin.id,
    )
    db.add(batch)
    try:
        db.flush()
        tasks = [
            make_task(
                project,
                item.model_copy(update={"batch_id": batch.id}),
                admin.id,
            )
            for item in payload.tasks
        ]
        db.add_all(tasks)
        db.flush()
        audit(
            db,
            request,
            admin.id,
            "task_batch_with_tasks_created",
            {"batch_id": str(batch.id), "count": len(tasks)},
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="One or more external_id values already exist",
        ) from None
    db.refresh(batch)
    return {"batch": batch, "tasks": tasks}


@router.put("/projects/{project_id}/tasks/{task_id}", response_model=TaskResponse)
def update_task(
    project_id: uuid.UUID,
    task_id: uuid.UUID,
    payload: TaskUpdate,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> Task:
    project = managed_project(db, project_id, admin.id)
    require_work_creation_status(project)
    require_compatible_task_type(project, payload.task_type)
    checked_batch(db, project.id, payload.batch_id)
    task = editable_task(db, project, task_id)
    task.external_id = payload.external_id
    task.task_type = payload.task_type.value
    task.source_payload = payload.source_payload
    task.task_metadata = payload.metadata
    task.priority = payload.priority
    task.batch_id = payload.batch_id
    try:
        db.flush()
        audit(db, request, admin.id, "task_updated", {"task_id": str(task.id)})
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Task external_id already exists") from None
    db.refresh(task)
    return task


@router.post("/projects/{project_id}/tasks/{task_id}/cancel", response_model=TaskResponse)
def cancel_task(
    project_id: uuid.UUID,
    task_id: uuid.UUID,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> Task:
    project = managed_project(db, project_id, admin.id)
    task = db.scalar(
        select(Task)
        .where(Task.id == task_id, Task.project_id == project.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.status in {TaskStatus.COMPLETED, TaskStatus.CANCELLED}:
        raise HTTPException(status_code=409, detail="Task cannot be cancelled")
    assignments = list(
        db.scalars(
            select(TaskAssignment)
            .where(
                TaskAssignment.task_id == task.id,
                TaskAssignment.status.in_(ACTIVE_ASSIGNMENT_STATUSES),
            )
            .with_for_update()
        )
    )
    for assignment in assignments:
        assignment.status = AssignmentStatus.CANCELLED
    task.status = TaskStatus.CANCELLED
    audit(
        db,
        request,
        admin.id,
        "task_cancelled",
        {"task_id": str(task.id), "assignments_cancelled": len(assignments)},
    )
    db.commit()
    db.refresh(task)
    return task


@router.delete(
    "/projects/{project_id}/tasks/{task_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_task(
    project_id: uuid.UUID,
    task_id: uuid.UUID,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> None:
    project = managed_project(db, project_id, admin.id)
    require_work_creation_status(project)
    task = editable_task(db, project, task_id)
    task_identifier = str(task.id)
    db.delete(task)
    audit(db, request, admin.id, "task_deleted", {"task_id": task_identifier})
    db.commit()


@router.get("/projects/{project_id}/tasks", response_model=Page[TaskResponse])
def list_tasks(
    project_id: uuid.UUID,
    db: DbSession,
    admin: AdminUser,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    task_status: Annotated[TaskStatus | None, Query(alias="status")] = None,
    batch_id: uuid.UUID | None = None,
    annotator_id: uuid.UUID | None = None,
    priority: int | None = Query(default=None, ge=0),
    external_id: str | None = None,
    task_type: TaskType | None = None,
) -> dict[str, Any]:
    managed_project(db, project_id, admin.id)
    filters: list[Any] = [Task.project_id == project_id]
    if task_status is not None:
        filters.append(Task.status == task_status)
    if batch_id is not None:
        filters.append(Task.batch_id == batch_id)
    if priority is not None:
        filters.append(Task.priority == priority)
    if external_id is not None:
        filters.append(Task.external_id.ilike(f"%{external_id}%"))
    if task_type is not None:
        filters.append(Task.task_type == task_type)
    statement = select(Task)
    count_statement = select(func.count(func.distinct(Task.id))).select_from(Task)
    if annotator_id is not None:
        statement = statement.join(TaskAssignment)
        count_statement = count_statement.join(TaskAssignment)
        filters.extend(
            [
                TaskAssignment.annotator_id == annotator_id,
                TaskAssignment.status.in_(ACTIVE_ASSIGNMENT_STATUSES),
            ]
        )
    total = db.scalar(count_statement.where(*filters)) or 0
    items = list(
        db.scalars(
            statement.where(*filters)
            .order_by(Task.priority.desc(), Task.created_at, Task.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).unique()
    )
    return page_result(items, page, page_size, total)


@router.post(
    "/tasks/{task_id}/assignments",
    response_model=AssignmentResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_assignment(
    task_id: uuid.UUID,
    payload: AssignmentCreate,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> TaskAssignment:
    task = db.get(Task, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    manager_membership(db, task.organization_id, admin.id)
    # Account and membership mutations lock the user/member rows before touching
    # assignments. Follow the same order so deactivation/removal races serialize.
    eligible_annotator(
        db,
        task.organization_id,
        payload.annotator_id,
        project_id=task.project_id,
        for_update=True,
    )
    project = managed_project(db, task.project_id, admin.id, for_update=True)
    require_work_creation_status(project)
    require_published_rubric(db, project)
    task = db.scalar(
        select(Task)
        .where(Task.id == task_id, Task.project_id == project.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    assignment = make_assignment(db, task, payload, admin.id, eligibility_locked=True)
    db.add(assignment)
    try:
        db.flush()
        recalculate_task_status(db, task.id)
        audit(db, request, admin.id, "task_assigned", {"assignment_id": str(assignment.id)})
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Active assignment already exists") from None
    db.refresh(assignment)
    return assignment


@router.post(
    "/projects/{project_id}/assignments/bulk",
    response_model=list[AssignmentResponse],
    status_code=status.HTTP_201_CREATED,
)
def bulk_create_assignments(
    project_id: uuid.UUID,
    payload: BulkAssignmentCreate,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> list[TaskAssignment]:
    project = managed_project(db, project_id, admin.id)
    for annotator_id in sorted({item.annotator_id for item in payload.assignments}, key=str):
        eligible_annotator(
            db,
            project.organization_id,
            annotator_id,
            project_id=project.id,
            for_update=True,
        )
    project = managed_project(db, project_id, admin.id, for_update=True)
    require_work_creation_status(project)
    require_published_rubric(db, project)
    assignments: list[TaskAssignment] = []
    seen: set[tuple[uuid.UUID, uuid.UUID]] = set()
    task_ids = sorted({item.task_id for item in payload.assignments}, key=str)
    locked_tasks = {
        task.id: task
        for task in db.scalars(
            select(Task)
            .where(Task.id.in_(task_ids), Task.project_id == project.id)
            .order_by(Task.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    }
    if len(locked_tasks) != len(task_ids):
        raise HTTPException(status_code=400, detail="Task does not belong to project")
    for item in payload.assignments:
        key = (item.task_id, item.annotator_id)
        if key in seen:
            raise HTTPException(status_code=422, detail="Duplicate assignment in request")
        seen.add(key)
        task = locked_tasks[item.task_id]
        assignment = make_assignment(
            db,
            task,
            AssignmentCreate(annotator_id=item.annotator_id, expires_at=item.expires_at),
            admin.id,
            eligibility_locked=True,
        )
        db.add(assignment)
        assignments.append(assignment)
    try:
        db.flush()
        for task_id in sorted({assignment.task_id for assignment in assignments}):
            recalculate_task_status(db, task_id)
        audit(
            db,
            request,
            admin.id,
            "tasks_bulk_assigned",
            {
                "project_id": str(project.id),
                "count": len(assignments),
                "assignment_ids": [str(assignment.id) for assignment in assignments],
            },
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409, detail="One or more active assignments exist"
        ) from None
    return assignments


@router.get("/projects/{project_id}/assignments", response_model=Page[AdminAssignmentResponse])
def list_assignments(
    project_id: uuid.UUID,
    db: DbSession,
    admin: AdminUser,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    assignment_status: Annotated[AssignmentStatus | None, Query(alias="status")] = None,
    annotator_id: uuid.UUID | None = None,
    task_id: uuid.UUID | None = None,
    batch_id: uuid.UUID | None = None,
    search: str | None = None,
    expiration: Annotated[str | None, Query(pattern="^(active|expired|none)$")] = None,
) -> dict[str, Any]:
    managed_project(db, project_id, admin.id)
    filters: list[Any] = [Task.project_id == project_id]
    if assignment_status is not None:
        filters.append(TaskAssignment.status == assignment_status)
    if annotator_id is not None:
        filters.append(TaskAssignment.annotator_id == annotator_id)
    if task_id is not None:
        filters.append(TaskAssignment.task_id == task_id)
    if batch_id is not None:
        filters.append(Task.batch_id == batch_id)
    if expiration == "active":
        filters.append(TaskAssignment.expires_at > datetime.now(UTC))
    elif expiration == "expired":
        filters.append(TaskAssignment.expires_at <= datetime.now(UTC))
    elif expiration == "none":
        filters.append(TaskAssignment.expires_at.is_(None))
    if search:
        filters.append(
            or_(
                Task.external_id.ilike(f"%{search}%"),
                User.display_name.ilike(f"%{search}%"),
                User.username.ilike(f"%{search}%"),
                User.email.ilike(f"%{search}%"),
            )
        )
    total = (
        db.scalar(
            select(func.count())
            .select_from(TaskAssignment)
            .join(Task)
            .join(User, User.id == TaskAssignment.annotator_id)
            .where(*filters)
        )
        or 0
    )
    assignments = list(
        db.scalars(
            select(TaskAssignment)
            .join(Task)
            .join(User, User.id == TaskAssignment.annotator_id)
            .where(*filters)
            .order_by(TaskAssignment.assigned_at.desc(), TaskAssignment.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    return page_result(
        [admin_assignment_payload(db, item) for item in assignments], page, page_size, total
    )


@router.get("/assignments/{assignment_id}", response_model=AdminAssignmentDetail)
def get_assignment_detail(
    assignment_id: uuid.UUID, db: DbSession, admin: AdminUser
) -> dict[str, Any]:
    assignment = db.get(TaskAssignment, assignment_id)
    task = db.get(Task, assignment.task_id) if assignment else None
    if assignment is None or task is None:
        raise HTTPException(status_code=404, detail="Assignment not found")
    managed_project(db, task.project_id, admin.id)
    return {
        **admin_assignment_payload(db, assignment),
        "history": assignment_history(db, assignment.id),
    }


@router.get("/projects/{project_id}/assignment-workloads", response_model=list[AnnotatorWorkload])
def assignment_workloads(
    project_id: uuid.UUID, db: DbSession, admin: AdminUser
) -> list[dict[str, Any]]:
    project = managed_project(db, project_id, admin.id)
    members = db.execute(
        select(ProjectMembership, User)
        .join(User, User.id == ProjectMembership.user_id)
        .join(
            OrganizationMembership,
            (OrganizationMembership.organization_id == project.organization_id)
            & (OrganizationMembership.user_id == ProjectMembership.user_id),
        )
        .where(
            ProjectMembership.project_id == project.id,
            ProjectMembership.project_role == ProjectMembershipRole.ANNOTATOR,
            ProjectMembership.is_active.is_(True),
            OrganizationMembership.is_active.is_(True),
            User.is_active.is_(True),
            User.role == UserRole.ANNOTATOR,
        )
        .order_by(User.display_name)
    )
    result = []
    for _membership, user in members:
        statuses = list(
            db.scalars(
                select(TaskAssignment.status)
                .join(Task)
                .where(Task.project_id == project.id, TaskAssignment.annotator_id == user.id)
            )
        )
        result.append(
            {
                "annotator_id": user.id,
                "display_name": user.display_name,
                "username": user.username,
                "email": user.email,
                "active_count": sum(item in ACTIVE_ASSIGNMENT_STATUSES for item in statuses),
                "pending_count": statuses.count(AssignmentStatus.ASSIGNED),
                "in_progress_count": statuses.count(AssignmentStatus.IN_PROGRESS),
                "completed_count": sum(
                    item in (AssignmentStatus.SUBMITTED, AssignmentStatus.APPROVED)
                    for item in statuses
                ),
            }
        )
    return result


@router.post("/assignments/{assignment_id}/cancel", response_model=AssignmentResponse)
def cancel_assignment(
    assignment_id: uuid.UUID,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> TaskAssignment:
    assignment = db.get(TaskAssignment, assignment_id)
    task = db.get(Task, assignment.task_id) if assignment else None
    if assignment is None or task is None:
        raise HTTPException(status_code=404, detail="Assignment not found")
    eligible_annotator(
        db,
        task.organization_id,
        assignment.annotator_id,
        project_id=task.project_id,
        for_update=True,
    )
    managed_project(db, task.project_id, admin.id, for_update=True)
    task = db.scalar(
        select(Task)
        .where(Task.id == task.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    assignment = db.scalar(
        select(TaskAssignment)
        .where(TaskAssignment.id == assignment_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if assignment is None:
        raise HTTPException(status_code=404, detail="Assignment not found")
    if assignment.status not in ACTIVE_ASSIGNMENT_STATUSES:
        raise HTTPException(status_code=409, detail="Assignment is not active")
    assignment.status = AssignmentStatus.CANCELLED
    db.flush()
    recalculate_task_status(db, task.id)
    audit(db, request, admin.id, "task_assignment_cancelled", {"assignment_id": str(assignment.id)})
    db.commit()
    db.refresh(assignment)
    return assignment


@router.post("/assignments/{assignment_id}/reassign", response_model=AssignmentResponse)
def reassign_task(
    assignment_id: uuid.UUID,
    payload: AssignmentCreate,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> TaskAssignment:
    previous = db.get(TaskAssignment, assignment_id)
    task = db.get(Task, previous.task_id) if previous else None
    if previous is None or task is None:
        raise HTTPException(status_code=404, detail="Assignment not found")
    managed_project(db, task.project_id, admin.id)
    for annotator_id in sorted({previous.annotator_id, payload.annotator_id}, key=str):
        eligible_annotator(
            db,
            task.organization_id,
            annotator_id,
            project_id=task.project_id,
            for_update=True,
        )
    project = managed_project(db, task.project_id, admin.id, for_update=True)
    require_work_creation_status(project)
    require_published_rubric(db, project)
    task = db.scalar(
        select(Task)
        .where(Task.id == task.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    previous = db.scalar(
        select(TaskAssignment)
        .where(TaskAssignment.id == assignment_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if previous is None:
        raise HTTPException(status_code=404, detail="Assignment not found")
    if previous.status not in ACTIVE_ASSIGNMENT_STATUSES:
        raise HTTPException(status_code=409, detail="Assignment is not active")
    previous.status = AssignmentStatus.CANCELLED
    assignment = make_assignment(db, task, payload, admin.id, eligibility_locked=True)
    db.add(assignment)
    try:
        db.flush()
        recalculate_task_status(db, task.id)
        audit(
            db,
            request,
            admin.id,
            "task_reassigned",
            {"previous_assignment_id": str(previous.id), "assignment_id": str(assignment.id)},
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Active assignment already exists") from None
    db.refresh(assignment)
    return assignment
