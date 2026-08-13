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
    ProjectMembership,
    ProjectMembershipRole,
    Rubric,
    Task,
)
from rubricflow_api.domain_schemas import Page
from rubricflow_api.evaluation_models import EvaluationSession, EvaluationStatus
from rubricflow_api.models import User, UserRole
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
    ReviewCommentRead,
    ReviewCommentsWrite,
    ReviewDecisionWrite,
    ReviewDetail,
    ReviewHistoryRead,
    ReviewQueueItem,
    ReviewReassignment,
    ReviewRecoveryItem,
    ReviewRecoveryReviewer,
    ReviewRejectWrite,
    ReviewReturnWrite,
    ReviewVersion,
)
from rubricflow_api.review_service import (
    ACTIVE_REVIEW_STATUSES,
    add_review_comments,
    create_review_assignment,
    decide_review,
    ensure_automatic_review_assignment,
    least_loaded_reviewer,
    owned_review,
    reassign_review,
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
    identity_ids = {
        review.annotator_id,
        review.reviewer_id,
        *(comment.author_id for comment in comments),
        *(entry.reviewer_id for entry in history),
    }
    identities = {
        user.id: user for user in db.scalars(select(User).where(User.id.in_(identity_ids)))
    }
    annotator = identities.get(review.annotator_id)
    reviewer = identities.get(review.reviewer_id)
    project = db.get(Project, review.project_id)
    task = db.get(Task, review.task_id)
    return ReviewDetail(
        **assignment_read(review).model_dump(),
        project_name=project.name if project else "Unnamed project",
        task_external_id=task.external_id if task else "Task unavailable",
        annotator_display_name=annotator.display_name if annotator else "Former Annotator",
        annotator_username=annotator.username if annotator else "unavailable",
        reviewer_display_name=reviewer.display_name if reviewer else "Former Reviewer",
        reviewer_username=reviewer.username if reviewer else "unavailable",
        evaluation=review.evaluation_snapshot,
        comments=[
            ReviewCommentRead(
                id=comment.id,
                author_id=comment.author_id,
                author_display_name=(
                    identities[comment.author_id].display_name
                    if comment.author_id in identities
                    else "Former user"
                ),
                criterion_id=comment.criterion_id,
                comment=comment.comment,
                created_at=comment.created_at,
            )
            for comment in comments
        ],
        history=[
            ReviewHistoryRead(
                id=entry.id,
                reviewer_id=entry.reviewer_id,
                reviewer_display_name=(
                    identities[entry.reviewer_id].display_name
                    if entry.reviewer_id in identities
                    else "Former Reviewer"
                ),
                action=entry.action,
                previous_status=entry.previous_status,
                new_status=entry.new_status,
                comments_snapshot=entry.comments_snapshot,
                created_at=entry.created_at,
            )
            for entry in history
        ],
    )


def eligible_project_reviewers(db: DbSession, project: Project) -> list[User]:
    return list(
        db.scalars(
            select(User)
            .join(OrganizationMembership, OrganizationMembership.user_id == User.id)
            .join(ProjectMembership, ProjectMembership.user_id == User.id)
            .where(
                User.role == UserRole.REVIEWER,
                User.is_active.is_(True),
                OrganizationMembership.organization_id == project.organization_id,
                OrganizationMembership.membership_role == MembershipRole.REVIEWER,
                OrganizationMembership.is_active.is_(True),
                ProjectMembership.organization_id == project.organization_id,
                ProjectMembership.project_id == project.id,
                ProjectMembership.project_role == ProjectMembershipRole.REVIEWER,
                ProjectMembership.is_active.is_(True),
            )
            .order_by(User.display_name, User.id)
        )
    )


def recovery_reason(
    db: DbSession,
    *,
    evaluation: EvaluationSession,
    active_review: ReviewAssignment | None,
    latest_review: ReviewAssignment | None,
    eligible_ids: set[uuid.UUID],
) -> tuple[str, str]:
    if active_review is not None:
        reviewer = db.get(User, active_review.reviewer_id)
        if reviewer is None or not reviewer.is_active:
            return "reviewer_inactive", "The assigned Reviewer account is inactive."
        organization_member = db.scalar(
            select(OrganizationMembership.id).where(
                OrganizationMembership.organization_id == evaluation.organization_id,
                OrganizationMembership.user_id == reviewer.id,
                OrganizationMembership.membership_role == MembershipRole.REVIEWER,
                OrganizationMembership.is_active.is_(True),
            )
        )
        project_member = db.scalar(
            select(ProjectMembership.id).where(
                ProjectMembership.project_id == evaluation.project_id,
                ProjectMembership.user_id == reviewer.id,
                ProjectMembership.project_role == ProjectMembershipRole.REVIEWER,
                ProjectMembership.is_active.is_(True),
            )
        )
        if organization_member is None or project_member is None:
            return "reviewer_membership_removed", "The assigned Reviewer lost required membership."
        if reviewer.role != UserRole.REVIEWER or reviewer.id not in eligible_ids:
            return "reviewer_ineligible", "The assigned Reviewer is no longer eligible."
        return "stale_review_assignment", "The active review state is stale and requires refresh."
    if latest_review is not None and latest_review.status == ReviewAssignmentStatus.CANCELLED.value:
        return "review_assignment_cancelled", "The previous review assignment was cancelled."
    candidates = eligible_ids - {evaluation.annotator_id}
    if not candidates:
        return "no_eligible_reviewer", "No eligible Reviewer is currently available."
    if latest_review is None:
        return (
            "automatic_assignment_failed",
            "Automatic Reviewer assignment did not create a review.",
        )
    return (
        "awaiting_review_without_active_reviewer",
        "The evaluation is awaiting review without a usable active Reviewer.",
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
        ProjectMembership.user_id == reviewer.id,
        ProjectMembership.project_role == ProjectMembershipRole.REVIEWER,
        ProjectMembership.is_active.is_(True),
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
        .join(
            ProjectMembership,
            (ProjectMembership.project_id == ReviewAssignment.project_id)
            & (ProjectMembership.user_id == reviewer.id),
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
                annotator_display_name=annotator.display_name,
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
    payload: ReviewRejectWrite,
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
    evaluation = db.get(EvaluationSession, evaluation_id)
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
    "/projects/{project_id}/review-recovery",
    response_model=Page[ReviewRecoveryItem],
)
def list_review_recovery(
    project_id: uuid.UUID,
    db: DbSession,
    admin: AdminUser,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    reason: str | None = None,
    search: str | None = Query(default=None, max_length=160),
) -> dict[str, Any]:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    manager_membership(db, project.organization_id, admin.id)
    if not project.review_required:
        return {"items": [], "page": page, "page_size": page_size, "total": 0, "pages": 0}
    eligible = eligible_project_reviewers(db, project)
    eligible_ids = {reviewer.id for reviewer in eligible}
    evaluations = list(
        db.scalars(
            select(EvaluationSession)
            .where(
                EvaluationSession.project_id == project.id,
                EvaluationSession.status.in_(
                    (EvaluationStatus.SUBMITTED, EvaluationStatus.REJECTED)
                ),
            )
            .order_by(EvaluationSession.created_at.desc(), EvaluationSession.id)
        )
    )
    items: list[dict[str, Any]] = []
    for evaluation in evaluations:
        if (
            evaluation.status is EvaluationStatus.REJECTED
            and not project.rejected_evaluations_count_as_valid
        ):
            continue
        reviews = list(
            db.scalars(
                select(ReviewAssignment)
                .where(ReviewAssignment.evaluation_id == evaluation.id)
                .order_by(ReviewAssignment.assigned_at, ReviewAssignment.id)
            )
        )
        terminal = next(
            (
                review
                for review in reviews
                if review.status == ReviewAssignmentStatus.COMPLETED.value
                and review.decision
                in (ReviewDecision.APPROVED.value, ReviewDecision.REJECTED.value)
            ),
            None,
        )
        if terminal is not None:
            continue
        active = next(
            (review for review in reversed(reviews) if review.status in ACTIVE_REVIEW_STATUSES),
            None,
        )
        if active is not None and active.reviewer_id in eligible_ids:
            continue
        latest = reviews[-1] if reviews else None
        recovery_code, recovery_detail = recovery_reason(
            db,
            evaluation=evaluation,
            active_review=active,
            latest_review=latest,
            eligible_ids=eligible_ids,
        )
        if reason and recovery_code != reason:
            continue
        task = db.get(Task, evaluation.task_id)
        annotator = db.get(User, evaluation.annotator_id)
        reviewer = db.get(User, active.reviewer_id) if active else None
        previous_reviewer = db.get(User, latest.reviewer_id) if latest else None
        if task is None or annotator is None:
            continue
        haystack = " ".join(
            filter(
                None,
                [
                    project.name,
                    task.external_id,
                    annotator.display_name,
                    annotator.username,
                    reviewer.display_name if reviewer else None,
                    previous_reviewer.display_name if previous_reviewer else None,
                    recovery_detail,
                ],
            )
        ).lower()
        if search and search.strip().lower() not in haystack:
            continue
        items.append(
            {
                "evaluation_id": evaluation.id,
                "organization_id": evaluation.organization_id,
                "project_id": project.id,
                "project_name": project.name,
                "task_id": task.id,
                "task_external_id": task.external_id,
                "task_status": task.status.value,
                "evaluation_status": evaluation.status.value,
                "annotator_id": annotator.id,
                "annotator_display_name": annotator.display_name,
                "annotator_username": annotator.username,
                "active_review_id": active.id if active else None,
                "active_review_version": active.lock_version if active else None,
                "current_reviewer_id": active.reviewer_id if active else None,
                "current_reviewer_display_name": reviewer.display_name if reviewer else None,
                "previous_reviewer_display_name": (
                    previous_reviewer.display_name if previous_reviewer else None
                ),
                "review_status": (active.status if active else latest.status if latest else None),
                "recovery_reason": recovery_code,
                "recovery_detail": recovery_detail,
                "evaluation_created_at": evaluation.created_at,
                "last_assignment_attempt": latest.assigned_at if latest else None,
                "review_cycle": len(reviews) + (0 if active else 1),
                "can_retry_automatic": bool(eligible_ids - {evaluation.annotator_id}),
                "can_assign_manually": bool(eligible_ids - {evaluation.annotator_id}),
                "can_reassign": active is not None,
            }
        )
    total = len(items)
    start = (page - 1) * page_size
    return {
        "items": items[start : start + page_size],
        "page": page,
        "page_size": page_size,
        "total": total,
        "pages": math.ceil(total / page_size) if total else 0,
    }


@admin_router.get(
    "/projects/{project_id}/review-recovery/reviewers",
    response_model=list[ReviewRecoveryReviewer],
)
def list_recovery_reviewers(
    project_id: uuid.UUID, db: DbSession, admin: AdminUser
) -> list[dict[str, Any]]:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    manager_membership(db, project.organization_id, admin.id)
    reviewers = eligible_project_reviewers(db, project)
    workloads = dict(
        db.execute(
            select(ReviewAssignment.reviewer_id, func.count(ReviewAssignment.id))
            .where(
                ReviewAssignment.reviewer_id.in_([reviewer.id for reviewer in reviewers]),
                ReviewAssignment.status.in_(ACTIVE_REVIEW_STATUSES),
            )
            .group_by(ReviewAssignment.reviewer_id)
        ).all()
    )
    return [
        {
            "reviewer_id": reviewer.id,
            "display_name": reviewer.display_name,
            "username": reviewer.username,
            "email": reviewer.email,
            "active_review_count": workloads.get(reviewer.id, 0),
        }
        for reviewer in reviewers
    ]


@admin_router.post("/reviews/{review_id}/reassign", response_model=ReviewAssignmentRead)
def reassign_recovery_review(
    review_id: uuid.UUID,
    payload: ReviewReassignment,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> ReviewAssignmentRead:
    review = db.get(ReviewAssignment, review_id)
    if review is None:
        raise HTTPException(status_code=404, detail="Review not found")
    manager_membership(db, review.organization_id, admin.id)
    successor = reassign_review(
        db,
        review_id=review.id,
        reviewer_id=payload.reviewer_id,
        expected_version=payload.version,
        assigned_by_id=admin.id,
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(successor)
    return assignment_read(successor)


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
    project = db.get(Project, evaluation.project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Evaluation not found")
    active = db.scalar(
        select(ReviewAssignment).where(
            ReviewAssignment.evaluation_id == evaluation.id,
            ReviewAssignment.status.in_(ACTIVE_REVIEW_STATUSES),
        )
    )
    eligible_ids = {reviewer.id for reviewer in eligible_project_reviewers(db, project)}
    if active is not None and active.reviewer_id not in eligible_ids:
        reviewer = least_loaded_reviewer(
            db,
            organization_id=evaluation.organization_id,
            project_id=evaluation.project_id,
            annotator_id=evaluation.annotator_id,
        )
        if reviewer is None:
            raise HTTPException(status_code=409, detail="No eligible reviewer is available")
        review = reassign_review(
            db,
            review_id=active.id,
            reviewer_id=reviewer.id,
            expected_version=active.lock_version,
            assigned_by_id=admin.id,
            ip_address=client_ip(request),
            method="automatic",
        )
        db.commit()
        db.refresh(review)
        return assignment_read(review)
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
