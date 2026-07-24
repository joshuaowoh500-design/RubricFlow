from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError

from rubricflow_api.audit import record_audit_event
from rubricflow_api.dependencies import AdminUser, DbSession
from rubricflow_api.domain_models import MembershipRole, OrganizationMembership
from rubricflow_api.models import RefreshToken, User, UserRole
from rubricflow_api.review_service import cancel_reviews_for_deactivated_reviewer
from rubricflow_api.schemas import AnnotatorCreate, UserResponse, UserStatusUpdate
from rubricflow_api.security import hash_password

router = APIRouter(prefix="/admin", tags=["admin"])
manager_roles = (MembershipRole.OWNER, MembershipRole.ADMIN)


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


def managed_worker_for_status_change(
    db: DbSession, user_id: uuid.UUID, admin_id: uuid.UUID
) -> User:
    user = db.scalar(
        select(User)
        .where(
            User.id == user_id,
            User.role.in_((UserRole.ANNOTATOR, UserRole.REVIEWER)),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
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
    managed_organizations = set(
        db.scalars(
            select(OrganizationMembership.organization_id).where(
                OrganizationMembership.user_id == admin_id,
                OrganizationMembership.membership_role.in_(manager_roles),
                OrganizationMembership.is_active.is_(True),
            )
        )
    )
    if not target_organizations or not target_organizations.issubset(managed_organizations):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return user


@router.patch("/users/{user_id}/status", response_model=UserResponse)
def set_user_status(
    user_id: uuid.UUID,
    payload: UserStatusUpdate,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> User:
    user = managed_worker_for_status_change(db, user_id, admin.id)
    user.is_active = payload.is_active
    if not payload.is_active:
        if user.role is UserRole.REVIEWER:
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
