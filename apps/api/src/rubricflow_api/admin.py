from __future__ import annotations

import math
import uuid
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request, status
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError

from rubricflow_api.assignment_services import (
    ACTIVE_ASSIGNMENT_STATUSES,
    cancel_assignments_for_removed_member,
)
from rubricflow_api.audit import record_audit_event
from rubricflow_api.dependencies import AdminUser, DbSession
from rubricflow_api.domain_models import (
    MembershipRole,
    Organization,
    OrganizationMembership,
    Project,
    ProjectMembership,
    ProjectMembershipRole,
    Task,
    TaskAssignment,
)
from rubricflow_api.domain_schemas import Page
from rubricflow_api.models import RefreshToken, User, UserRole
from rubricflow_api.review_models import ReviewAssignment
from rubricflow_api.review_service import (
    ACTIVE_REVIEW_STATUSES,
    cancel_reviews_for_deactivated_reviewer,
)
from rubricflow_api.schemas import (
    AnnotatorCreate,
    UserResponse,
    UserRoleUpdate,
    UserStatusUpdate,
    WorkforceUserCreate,
    WorkforceUserResponse,
    WorkforceUserUpdate,
)
from rubricflow_api.security import hash_password

router = APIRouter(prefix="/admin", tags=["admin"])
manager_roles = (MembershipRole.OWNER, MembershipRole.ADMIN)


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
    actor_id: uuid.UUID,
    event_type: str,
    details: dict[str, Any],
) -> None:
    record_audit_event(
        db,
        event_type,
        True,
        user_id=actor_id,
        ip_address=request.client.host if request.client else None,
        details=details,
    )


def managed_organization_ids(db: DbSession, admin_id: uuid.UUID) -> set[uuid.UUID]:
    return set(
        db.scalars(
            select(OrganizationMembership.organization_id).where(
                OrganizationMembership.user_id == admin_id,
                OrganizationMembership.membership_role.in_(manager_roles),
                OrganizationMembership.is_active.is_(True),
            )
        )
    )


def require_managed_organization(
    db: DbSession, organization_id: uuid.UUID, admin_id: uuid.UUID
) -> OrganizationMembership:
    membership = db.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == admin_id,
            OrganizationMembership.membership_role.in_(manager_roles),
            OrganizationMembership.is_active.is_(True),
        )
    )
    if membership is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found")
    return membership


def managed_user(
    db: DbSession,
    user_id: uuid.UUID,
    admin_id: uuid.UUID,
    *,
    for_update: bool = False,
) -> User:
    statement = select(User).where(User.id == user_id, User.deleted_at.is_(None))
    if for_update:
        statement = statement.with_for_update().execution_options(populate_existing=True)
    user = db.scalar(statement)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    target_organizations = set(
        db.scalars(
            select(OrganizationMembership.organization_id).where(
                OrganizationMembership.user_id == user.id,
                OrganizationMembership.is_active.is_(True),
            )
        )
    )
    if not target_organizations or not target_organizations.issubset(
        managed_organization_ids(db, admin_id)
    ):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return user


def workforce_payloads(
    db: DbSession,
    users: list[User],
    organization_ids: set[uuid.UUID],
) -> list[dict[str, Any]]:
    if not users:
        return []
    user_ids = [user.id for user in users]
    organization_rows = db.execute(
        select(OrganizationMembership, Organization.name)
        .join(Organization, Organization.id == OrganizationMembership.organization_id)
        .where(
            OrganizationMembership.user_id.in_(user_ids),
            OrganizationMembership.organization_id.in_(organization_ids),
        )
        .order_by(Organization.name, OrganizationMembership.created_at)
    ).all()
    project_rows = db.execute(
        select(ProjectMembership, Project.name)
        .join(Project, Project.id == ProjectMembership.project_id)
        .where(
            ProjectMembership.user_id.in_(user_ids),
            ProjectMembership.organization_id.in_(organization_ids),
        )
        .order_by(Project.name, ProjectMembership.created_at)
    ).all()
    organizations_by_user: dict[uuid.UUID, list[dict[str, Any]]] = {
        user_id: [] for user_id in user_ids
    }
    projects_by_user: dict[uuid.UUID, list[dict[str, Any]]] = {user_id: [] for user_id in user_ids}
    for membership, organization_name in organization_rows:
        organizations_by_user[membership.user_id].append(
            {
                "id": membership.id,
                "organization_id": membership.organization_id,
                "organization_name": organization_name,
                "membership_role": membership.membership_role,
                "is_active": membership.is_active,
            }
        )
    for membership, project_name in project_rows:
        projects_by_user[membership.user_id].append(
            {
                "id": membership.id,
                "organization_id": membership.organization_id,
                "project_id": membership.project_id,
                "project_name": project_name,
                "project_role": membership.project_role,
                "is_active": membership.is_active,
            }
        )
    return [
        {
            "id": user.id,
            "display_name": user.display_name,
            "email": user.email,
            "username": user.username,
            "role": user.role,
            "account_status": (
                "removed"
                if user.deleted_at is not None
                else "active"
                if user.is_active
                else "inactive"
            ),
            "is_active": user.is_active,
            "is_verified": user.is_verified,
            "created_at": user.created_at,
            "updated_at": user.updated_at,
            "last_login_at": user.last_login_at,
            "organization_memberships": organizations_by_user[user.id],
            "project_memberships": projects_by_user[user.id],
        }
        for user in users
    ]


def active_owner_memberships(db: DbSession, user_id: uuid.UUID) -> list[OrganizationMembership]:
    return list(
        db.scalars(
            select(OrganizationMembership).where(
                OrganizationMembership.user_id == user_id,
                OrganizationMembership.membership_role == MembershipRole.OWNER,
                OrganizationMembership.is_active.is_(True),
            )
        )
    )


def require_owner_authority(
    db: DbSession, admin_id: uuid.UUID, owner_memberships: list[OrganizationMembership]
) -> None:
    for owner_membership in owner_memberships:
        actor = db.scalar(
            select(OrganizationMembership).where(
                OrganizationMembership.organization_id == owner_membership.organization_id,
                OrganizationMembership.user_id == admin_id,
                OrganizationMembership.membership_role == MembershipRole.OWNER,
                OrganizationMembership.is_active.is_(True),
            )
        )
        if actor is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only an organization owner may manage an owner account",
            )


def ensure_not_final_owner(db: DbSession, owner_memberships: list[OrganizationMembership]) -> None:
    organization_ids = sorted(
        (membership.organization_id for membership in owner_memberships), key=str
    )
    if organization_ids:
        list(
            db.scalars(
                select(Organization)
                .where(Organization.id.in_(organization_ids))
                .order_by(Organization.id)
                .with_for_update()
            )
        )
    for membership in owner_memberships:
        owner_count = (
            db.scalar(
                select(func.count())
                .select_from(OrganizationMembership)
                .join(User, User.id == OrganizationMembership.user_id)
                .where(
                    OrganizationMembership.organization_id == membership.organization_id,
                    OrganizationMembership.membership_role == MembershipRole.OWNER,
                    OrganizationMembership.is_active.is_(True),
                    User.id != membership.user_id,
                    User.is_active.is_(True),
                    User.deleted_at.is_(None),
                )
            )
            or 0
        )
        if owner_count == 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot remove or deactivate the final active organization owner",
            )


def has_active_work(db: DbSession, user: User, project_id: uuid.UUID | None = None) -> bool:
    assignment_filters: list[Any] = [
        TaskAssignment.annotator_id == user.id,
        TaskAssignment.status.in_(ACTIVE_ASSIGNMENT_STATUSES),
    ]
    review_filters: list[Any] = [
        ReviewAssignment.reviewer_id == user.id,
        ReviewAssignment.status.in_(ACTIVE_REVIEW_STATUSES),
    ]
    if project_id is not None:
        assignment_filters.append(Task.project_id == project_id)
        review_filters.append(ReviewAssignment.project_id == project_id)
    active_assignment = db.scalar(
        select(TaskAssignment.id)
        .join(Task, Task.id == TaskAssignment.task_id)
        .where(*assignment_filters)
        .limit(1)
    )
    active_review = db.scalar(select(ReviewAssignment.id).where(*review_filters).limit(1))
    return active_assignment is not None or active_review is not None


def create_worker_account(
    payload: AnnotatorCreate,
    request: Request,
    db: DbSession,
    admin: User,
    role: UserRole,
) -> User:
    label = role.value
    duplicate = db.scalar(
        select(User).where(or_(User.email == str(payload.email), User.username == payload.username))
    )
    if duplicate is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Email or username already exists"
        )
    worker = User(
        display_name=payload.username,
        email=str(payload.email),
        username=payload.username,
        password_hash=hash_password(payload.password),
        role=role,
        is_active=True,
        is_verified=True,
    )
    db.add(worker)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Email or username already exists"
        ) from None
    record_audit_event(
        db,
        f"{label}_created",
        True,
        user_id=admin.id,
        ip_address=request.client.host if request.client else None,
        details={f"{label}_id": str(worker.id)},
    )
    db.commit()
    db.refresh(worker)
    return worker


@router.post("/annotators", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_annotator(
    payload: AnnotatorCreate, request: Request, db: DbSession, admin: AdminUser
) -> User:
    return create_worker_account(payload, request, db, admin, UserRole.ANNOTATOR)


@router.post("/reviewers", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_reviewer(
    payload: AnnotatorCreate, request: Request, db: DbSession, admin: AdminUser
) -> User:
    return create_worker_account(payload, request, db, admin, UserRole.REVIEWER)


@router.get("/users", response_model=Page[WorkforceUserResponse])
def list_users(
    db: DbSession,
    admin: AdminUser,
    organization_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    search: str | None = Query(default=None, max_length=160),
    role: UserRole | None = None,
    organization_role: MembershipRole | None = None,
    project_role: ProjectMembershipRole | None = None,
    account_status: Annotated[Literal["active", "inactive"] | None, Query(alias="status")] = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
) -> dict[str, Any]:
    managed_ids = managed_organization_ids(db, admin.id)
    if organization_id is not None:
        require_managed_organization(db, organization_id, admin.id)
        scope_ids = {organization_id}
    else:
        scope_ids = managed_ids
    if not scope_ids:
        return page_result([], page, page_size, 0)

    accessible_users = select(OrganizationMembership.user_id).where(
        OrganizationMembership.organization_id.in_(scope_ids)
    )
    if organization_id is not None:
        accessible_users = accessible_users.where(OrganizationMembership.is_active.is_(True))
    unmanaged_active_membership = (
        select(OrganizationMembership.id)
        .where(
            OrganizationMembership.user_id == User.id,
            OrganizationMembership.is_active.is_(True),
            OrganizationMembership.organization_id.not_in(managed_ids),
        )
        .exists()
    )
    filters: list[Any] = [
        User.id.in_(accessible_users),
        User.deleted_at.is_(None),
        ~unmanaged_active_membership,
    ]
    if search:
        pattern = f"%{search.strip().casefold()}%"
        filters.append(
            or_(
                func.lower(User.display_name).like(pattern),
                func.lower(User.username).like(pattern),
                func.lower(User.email).like(pattern),
            )
        )
    if role is not None:
        filters.append(User.role == role)
    if account_status == "active":
        filters.append(User.is_active.is_(True))
    elif account_status == "inactive":
        filters.append(User.is_active.is_(False))
    if organization_role is not None:
        role_users = select(OrganizationMembership.user_id).where(
            OrganizationMembership.organization_id.in_(scope_ids),
            OrganizationMembership.membership_role == organization_role,
            OrganizationMembership.is_active.is_(True),
        )
        filters.append(User.id.in_(role_users))
    if project_id is not None:
        project = db.get(Project, project_id)
        if (
            project is None
            or project.organization_id not in managed_ids
            or (organization_id is not None and project.organization_id != organization_id)
        ):
            raise HTTPException(status_code=404, detail="Project not found")
        project_users = select(ProjectMembership.user_id).where(
            ProjectMembership.project_id == project_id,
            ProjectMembership.is_active.is_(True),
        )
        if project_role is not None:
            project_users = project_users.where(ProjectMembership.project_role == project_role)
        filters.append(User.id.in_(project_users))
    elif project_role is not None:
        project_users = select(ProjectMembership.user_id).where(
            ProjectMembership.organization_id.in_(scope_ids),
            ProjectMembership.project_role == project_role,
            ProjectMembership.is_active.is_(True),
        )
        filters.append(User.id.in_(project_users))

    total = db.scalar(select(func.count()).select_from(User).where(*filters)) or 0
    users = list(
        db.scalars(
            select(User)
            .where(*filters)
            .order_by(User.display_name, User.username, User.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    return page_result(workforce_payloads(db, users, scope_ids), page, page_size, total)


@router.post(
    "/users",
    response_model=WorkforceUserResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_user(
    payload: WorkforceUserCreate,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> dict[str, Any]:
    require_managed_organization(db, payload.organization_id, admin.id)
    duplicate = db.scalar(
        select(User).where(or_(User.email == str(payload.email), User.username == payload.username))
    )
    if duplicate is not None:
        raise HTTPException(status_code=409, detail="Email or username already exists")
    membership_role = {
        UserRole.ADMIN: MembershipRole.ADMIN,
        UserRole.ANNOTATOR: MembershipRole.ANNOTATOR,
        UserRole.REVIEWER: MembershipRole.REVIEWER,
    }[payload.role]
    user = User(
        display_name=payload.display_name,
        email=str(payload.email),
        username=payload.username,
        password_hash=hash_password(payload.password),
        role=payload.role,
        is_active=True,
        is_verified=True,
    )
    db.add(user)
    try:
        db.flush()
        db.add(
            OrganizationMembership(
                organization_id=payload.organization_id,
                user_id=user.id,
                membership_role=membership_role,
            )
        )
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Email or username already exists") from None
    audit(
        db,
        request,
        admin.id,
        "workforce_user_created",
        {
            "target_user_id": str(user.id),
            "organization_id": str(payload.organization_id),
            "role": payload.role.value,
        },
    )
    db.commit()
    db.refresh(user)
    return workforce_payloads(db, [user], managed_organization_ids(db, admin.id))[0]


@router.patch("/users/{user_id}", response_model=WorkforceUserResponse)
def update_user(
    user_id: uuid.UUID,
    payload: WorkforceUserUpdate,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> dict[str, Any]:
    user = managed_user(db, user_id, admin.id, for_update=True)
    changes = payload.model_dump(exclude_none=True)
    for field, value in changes.items():
        setattr(user, field, str(value) if field == "email" else value)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Email or username already exists") from None
    audit(
        db,
        request,
        admin.id,
        "workforce_user_updated",
        {"target_user_id": str(user.id), "fields": sorted(changes)},
    )
    db.commit()
    db.refresh(user)
    return workforce_payloads(db, [user], managed_organization_ids(db, admin.id))[0]


@router.patch("/users/{user_id}/role", response_model=WorkforceUserResponse)
def update_user_role(
    user_id: uuid.UUID,
    payload: UserRoleUpdate,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> dict[str, Any]:
    if user_id == admin.id:
        raise HTTPException(status_code=400, detail="Cannot change your own account role")
    user = managed_user(db, user_id, admin.id, for_update=True)
    if user.role is payload.role:
        return workforce_payloads(db, [user], managed_organization_ids(db, admin.id))[0]
    owner_memberships = active_owner_memberships(db, user.id)
    if owner_memberships and payload.role is not UserRole.ADMIN:
        require_owner_authority(db, admin.id, owner_memberships)
        raise HTTPException(
            status_code=409,
            detail="Transfer or remove organization ownership before changing this account role",
        )
    if has_active_work(db, user):
        raise HTTPException(
            status_code=409,
            detail="User role cannot change while active assignments or reviews remain",
        )
    previous_role = user.role
    organization_role = {
        UserRole.ADMIN: MembershipRole.ADMIN,
        UserRole.ANNOTATOR: MembershipRole.ANNOTATOR,
        UserRole.REVIEWER: MembershipRole.REVIEWER,
    }[payload.role]
    project_role = {
        UserRole.ADMIN: ProjectMembershipRole.ADMIN,
        UserRole.ANNOTATOR: ProjectMembershipRole.ANNOTATOR,
        UserRole.REVIEWER: ProjectMembershipRole.REVIEWER,
    }[payload.role]
    user.role = payload.role
    db.execute(
        update(OrganizationMembership)
        .where(
            OrganizationMembership.user_id == user.id,
            OrganizationMembership.is_active.is_(True),
            OrganizationMembership.membership_role != MembershipRole.OWNER,
        )
        .values(membership_role=organization_role)
    )
    db.execute(
        update(ProjectMembership)
        .where(ProjectMembership.user_id == user.id, ProjectMembership.is_active.is_(True))
        .values(project_role=project_role, updated_at=datetime.now(UTC))
    )
    audit(
        db,
        request,
        admin.id,
        "workforce_user_role_changed",
        {
            "target_user_id": str(user.id),
            "previous_role": previous_role.value,
            "new_role": payload.role.value,
        },
    )
    db.commit()
    db.refresh(user)
    return workforce_payloads(db, [user], managed_organization_ids(db, admin.id))[0]


@router.patch("/users/{user_id}/status", response_model=UserResponse)
def set_user_status(
    user_id: uuid.UUID,
    payload: UserStatusUpdate,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> User:
    if user_id == admin.id:
        raise HTTPException(status_code=400, detail="Cannot change your own account status")
    user = managed_user(db, user_id, admin.id, for_update=True)
    if user.is_active is payload.is_active:
        return user
    owner_memberships = active_owner_memberships(db, user.id)
    if not payload.is_active and owner_memberships:
        require_owner_authority(db, admin.id, owner_memberships)
        ensure_not_final_owner(db, owner_memberships)
    user.is_active = payload.is_active
    if not payload.is_active:
        memberships = list(
            db.scalars(
                select(OrganizationMembership).where(
                    OrganizationMembership.user_id == user.id,
                    OrganizationMembership.is_active.is_(True),
                )
            )
        )
        if user.role is UserRole.ANNOTATOR:
            for membership in memberships:
                cancel_assignments_for_removed_member(
                    db,
                    organization_id=membership.organization_id,
                    annotator_id=user.id,
                    actor_id=admin.id,
                    ip_address=request.client.host if request.client else None,
                )
        elif user.role is UserRole.REVIEWER:
            cancel_reviews_for_deactivated_reviewer(
                db,
                reviewer_id=user.id,
                actor_id=admin.id,
                ip_address=request.client.host if request.client else None,
            )
        db.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=datetime.now(UTC))
        )
    record_audit_event(
        db,
        "account_activated" if payload.is_active else "account_deactivated",
        True,
        user_id=admin.id,
        ip_address=request.client.host if request.client else None,
        details={"target_user_id": str(user.id)},
    )
    db.commit()
    db.refresh(user)
    return user


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_user(
    user_id: uuid.UUID,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> None:
    if user_id == admin.id:
        raise HTTPException(status_code=400, detail="Cannot remove your own account")
    user = managed_user(db, user_id, admin.id, for_update=True)
    if user.is_active:
        raise HTTPException(status_code=409, detail="Deactivate the account before removing it")
    owner_memberships = active_owner_memberships(db, user.id)
    if owner_memberships:
        require_owner_authority(db, admin.id, owner_memberships)
        ensure_not_final_owner(db, owner_memberships)
    if has_active_work(db, user):
        raise HTTPException(
            status_code=409,
            detail="User cannot be removed while active assignments or reviews remain",
        )
    now = datetime.now(UTC)
    user.deleted_at = now
    db.execute(
        update(OrganizationMembership)
        .where(OrganizationMembership.user_id == user.id)
        .values(is_active=False)
    )
    db.execute(
        update(ProjectMembership)
        .where(ProjectMembership.user_id == user.id)
        .values(is_active=False, updated_at=now)
    )
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    audit(
        db,
        request,
        admin.id,
        "workforce_user_removed",
        {"target_user_id": str(user.id)},
    )
    db.commit()
