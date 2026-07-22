from __future__ import annotations

import math
import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request, status
from sqlalchemy import func, or_, select

from rubricflow_api.dependencies import AdminUser, DbSession, ReviewerUser
from rubricflow_api.domain_models import (
    MembershipRole,
    OrganizationMembership,
    Project,
    Rubric,
    Task,
)
from rubricflow_api.domain_schemas import Page
from rubricflow_api.evaluation_models import EvaluationSession
from rubricflow_api.evaluation_service import evaluation_read
from rubricflow_api.models import User
from rubricflow_api.review_models import (
    ReviewAssignment,
    ReviewAssignmentStatus,
    ReviewComment,
    ReviewDecision,
    ReviewHistory,
)
from rubricflow_api.review_schemas import (
    ManualReviewAssignment,
    ReviewAssignmentRead,
    ReviewCommentsWrite,
    ReviewDecisionWrite,
    ReviewDetail,
    ReviewQueueItem,
    ReviewReturnWrite,
    ReviewVersion,
)
from rubricflow_api.review_service import (
    ACTIVE_REVIEW_STATUSES,
    add_review_comments,
    create_review_assignment,
    decide_review,
    ensure_automatic_review_assignment,
    owned_review,
    start_review,
)
from rubricflow_api.workspaces import manager_membership

reviewer_router = APIRouter(prefix="/reviewer", tags=["reviewer workflow"])
admin_router = APIRouter(prefix="/admin", tags=["admin reviews"])


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def assignment_read(review: ReviewAssignment) -> ReviewAssignmentRead:
    return ReviewAssignmentRead.model_validate(review)


def review_detail(db: DbSession, review: ReviewAssignment) -> ReviewDetail:
    evaluation = db.get(EvaluationSession, review.evaluation_id)
    if evaluation is None:
        raise HTTPException(status_code=404, detail="Evaluation not found")
    comments = list(
        db.scalars(
            select(ReviewComment)
            .where(ReviewComment.review_assignment_id == review.id)
            .order_by(ReviewComment.created_at, ReviewComment.id)
        )
    )
    history = list(
        db.scalars(
            select(ReviewHistory)
            .where(ReviewHistory.review_assignment_id == review.id)
            .order_by(ReviewHistory.created_at, ReviewHistory.id)
        )
    )
    return ReviewDetail(
        **assignment_read(review).model_dump(),
        evaluation=evaluation_read(db, evaluation),
        comments=comments,
        history=history,
    )


@reviewer_router.get("/reviews", response_model=Page[ReviewQueueItem])
def list_reviews(
    db: DbSession,
    reviewer: ReviewerUser,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    queue: Literal["pending", "returned", "completed", "all"] = "pending",
    review_status: Annotated[ReviewAssignmentStatus | None, Query(alias="status")] = None,
    decision: ReviewDecision | None = None,
    project_id: uuid.UUID | None = None,
    search: str | None = Query(default=None, max_length=160),
    sort: Literal["priority", "submitted_at"] = "priority",
    order: Literal["asc", "desc"] = "desc",
) -> dict[str, Any]:
    filters: list[Any] = [
        ReviewAssignment.reviewer_id == reviewer.id,
        OrganizationMembership.user_id == reviewer.id,
        OrganizationMembership.membership_role == MembershipRole.REVIEWER,
        OrganizationMembership.is_active.is_(True),
    ]
    if review_status is not None:
        filters.append(ReviewAssignment.status == review_status.value)
    elif queue == "pending":
        filters.append(ReviewAssignment.status.in_(ACTIVE_REVIEW_STATUSES))
    elif queue == "returned":
        filters.extend(
            [
                ReviewAssignment.status == ReviewAssignmentStatus.COMPLETED.value,
                ReviewAssignment.decision == ReviewDecision.RETURNED.value,
            ]
        )
    elif queue == "completed":
        filters.extend(
            [
                ReviewAssignment.status == ReviewAssignmentStatus.COMPLETED.value,
                ReviewAssignment.decision.in_(
                    (ReviewDecision.APPROVED.value, ReviewDecision.REJECTED.value)
                ),
            ]
        )
    if decision is not None:
        filters.append(ReviewAssignment.decision == decision.value)
    if project_id is not None:
        filters.append(ReviewAssignment.project_id == project_id)
    if search:
        pattern = f"%{search.strip()}%"
        filters.append(
            or_(
                Task.external_id.ilike(pattern),
                Project.name.ilike(pattern),
                Rubric.name.ilike(pattern),
                User.username.ilike(pattern),
            )
        )
    base = (
        select(ReviewAssignment, EvaluationSession, Task, Project, Rubric, User)
        .join(EvaluationSession, EvaluationSession.id == ReviewAssignment.evaluation_id)
        .join(Task, Task.id == ReviewAssignment.task_id)
        .join(Project, Project.id == ReviewAssignment.project_id)
        .join(Rubric, Rubric.id == EvaluationSession.rubric_id)
        .join(User, User.id == ReviewAssignment.annotator_id)
        .join(
            OrganizationMembership,
            (OrganizationMembership.organization_id == ReviewAssignment.organization_id)
            & (OrganizationMembership.user_id == reviewer.id),
        )
        .where(*filters)
    )
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    sort_column = Task.priority if sort == "priority" else ReviewAssignment.submission_time
    sort_expression = sort_column.asc() if order == "asc" else sort_column.desc()
    rows = db.execute(
        base.order_by(sort_expression, ReviewAssignment.assigned_at, ReviewAssignment.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": [
            ReviewQueueItem(
                **assignment_read(review).model_dump(),
                priority=task.priority,
                project_name=project.name,
                rubric_name=rubric.name,
                rubric_version=evaluation.rubric_version,
                task_external_id=task.external_id,
                annotator_username=annotator.username,
            )
            for review, evaluation, task, project, rubric, annotator in rows
        ],
        "page": page,
        "page_size": page_size,
        "total": total,
        "pages": math.ceil(total / page_size) if total else 0,
    }


@reviewer_router.get("/reviews/{review_id}", response_model=ReviewDetail)
def get_review(review_id: uuid.UUID, db: DbSession, reviewer: ReviewerUser) -> ReviewDetail:
    return review_detail(db, owned_review(db, review_id, reviewer.id))


@reviewer_router.post("/reviews/{review_id}/start", response_model=ReviewAssignmentRead)
def start(
    review_id: uuid.UUID,
    payload: ReviewVersion,
    request: Request,
    db: DbSession,
    reviewer: ReviewerUser,
) -> ReviewAssignmentRead:
    return assignment_read(
        start_review(
            db,
            review_id=review_id,
            reviewer_id=reviewer.id,
            expected_version=payload.version,
            ip_address=client_ip(request),
        )
    )


@reviewer_router.post("/reviews/{review_id}/comments", response_model=ReviewDetail)
def comment(
    review_id: uuid.UUID,
    payload: ReviewCommentsWrite,
    request: Request,
    db: DbSession,
    reviewer: ReviewerUser,
) -> ReviewDetail:
    review = add_review_comments(
        db,
        review_id=review_id,
        reviewer_id=reviewer.id,
        expected_version=payload.version,
        writes=payload.comments,
        ip_address=client_ip(request),
    )
    return review_detail(db, review)


def apply_decision(
    review_id: uuid.UUID,
    payload: ReviewDecisionWrite,
    request: Request,
    db: DbSession,
    reviewer: User,
    decision: ReviewDecision,
) -> ReviewDetail:
    review = decide_review(
        db,
        review_id=review_id,
        reviewer_id=reviewer.id,
        expected_version=payload.version,
        decision=decision,
        writes=payload.comments,
        ip_address=client_ip(request),
    )
    return review_detail(db, review)


@reviewer_router.post("/reviews/{review_id}/approve", response_model=ReviewDetail)
def approve(
    review_id: uuid.UUID,
    payload: ReviewDecisionWrite,
    request: Request,
    db: DbSession,
    reviewer: ReviewerUser,
) -> ReviewDetail:
    return apply_decision(review_id, payload, request, db, reviewer, ReviewDecision.APPROVED)


@reviewer_router.post("/reviews/{review_id}/reject", response_model=ReviewDetail)
def reject(
    review_id: uuid.UUID,
    payload: ReviewDecisionWrite,
    request: Request,
    db: DbSession,
    reviewer: ReviewerUser,
) -> ReviewDetail:
    return apply_decision(review_id, payload, request, db, reviewer, ReviewDecision.REJECTED)


@reviewer_router.post("/reviews/{review_id}/return", response_model=ReviewDetail)
def return_for_correction(
    review_id: uuid.UUID,
    payload: ReviewReturnWrite,
    request: Request,
    db: DbSession,
    reviewer: ReviewerUser,
) -> ReviewDetail:
    return apply_decision(review_id, payload, request, db, reviewer, ReviewDecision.RETURNED)


@admin_router.post(
    "/evaluations/{evaluation_id}/review-assignment",
    response_model=ReviewAssignmentRead,
    status_code=status.HTTP_201_CREATED,
)
def manually_assign_review(
    evaluation_id: uuid.UUID,
    payload: ManualReviewAssignment,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> ReviewAssignmentRead:
    evaluation = db.scalar(
        select(EvaluationSession)
        .where(EvaluationSession.id == evaluation_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if evaluation is None:
        raise HTTPException(status_code=404, detail="Evaluation not found")
    manager_membership(db, evaluation.organization_id, admin.id)
    review = create_review_assignment(
        db,
        evaluation=evaluation,
        reviewer_id=payload.reviewer_id,
        assigned_by_id=admin.id,
        method="manual",
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(review)
    return assignment_read(review)


@admin_router.get(
    "/evaluations/{evaluation_id}/review-assignments",
    response_model=list[ReviewAssignmentRead],
)
def list_evaluation_review_assignments(
    evaluation_id: uuid.UUID,
    db: DbSession,
    admin: AdminUser,
) -> list[ReviewAssignmentRead]:
    evaluation = db.get(EvaluationSession, evaluation_id)
    if evaluation is None:
        raise HTTPException(status_code=404, detail="Evaluation not found")
    manager_membership(db, evaluation.organization_id, admin.id)
    reviews = list(
        db.scalars(
            select(ReviewAssignment)
            .where(ReviewAssignment.evaluation_id == evaluation_id)
            .order_by(ReviewAssignment.assigned_at, ReviewAssignment.id)
        )
    )
    return [assignment_read(review) for review in reviews]


@admin_router.get("/reviews/{review_id}", response_model=ReviewDetail)
def admin_review_detail(
    review_id: uuid.UUID,
    db: DbSession,
    admin: AdminUser,
) -> ReviewDetail:
    review = db.get(ReviewAssignment, review_id)
    if review is None:
        raise HTTPException(status_code=404, detail="Review not found")
    manager_membership(db, review.organization_id, admin.id)
    return review_detail(db, review)


@admin_router.post(
    "/evaluations/{evaluation_id}/review-assignment/auto",
    response_model=ReviewAssignmentRead,
    status_code=status.HTTP_201_CREATED,
)
def automatically_assign_review(
    evaluation_id: uuid.UUID,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> ReviewAssignmentRead:
    evaluation = db.get(EvaluationSession, evaluation_id)
    if evaluation is None:
        raise HTTPException(status_code=404, detail="Evaluation not found")
    manager_membership(db, evaluation.organization_id, admin.id)
    review = ensure_automatic_review_assignment(
        db,
        evaluation_id=evaluation_id,
        ip_address=client_ip(request),
    )
    if review is None:
        raise HTTPException(status_code=409, detail="No eligible reviewer is available")
    db.commit()
    db.refresh(review)
    return assignment_read(review)
