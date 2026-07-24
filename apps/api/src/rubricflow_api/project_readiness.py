from __future__ import annotations

from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from rubricflow_api.assignment_services import ACTIVE_ASSIGNMENT_STATUSES
from rubricflow_api.domain_models import (
    MembershipRole,
    OrganizationMembership,
    Project,
    ProjectMembership,
    ProjectMembershipRole,
    ProjectStatus,
    Rubric,
    RubricStatus,
    Task,
    TaskAssignment,
    TaskStatus,
)
from rubricflow_api.models import User, UserRole

WORK_CREATION_PROJECT_STATUSES = (ProjectStatus.DRAFT, ProjectStatus.ACTIVE)


def require_work_creation_status(project: Project) -> None:
    if project.status not in WORK_CREATION_PROJECT_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Work cannot be created while the project is {project.status.value}",
        )


def require_published_rubric(db: Session, project: Project) -> None:
    published_rubric = db.scalar(
        select(Rubric.id)
        .where(
            Rubric.project_id == project.id,
            Rubric.status == RubricStatus.PUBLISHED,
        )
        .limit(1)
    )
    if published_rubric is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Assignments require a published rubric",
        )


def _active_project_member_count(
    db: Session,
    project: Project,
    *,
    project_role: ProjectMembershipRole,
    organization_role: MembershipRole,
    user_role: UserRole,
) -> int:
    return (
        db.scalar(
            select(func.count(ProjectMembership.id))
            .join(User, User.id == ProjectMembership.user_id)
            .join(
                OrganizationMembership,
                and_(
                    OrganizationMembership.organization_id == ProjectMembership.organization_id,
                    OrganizationMembership.user_id == ProjectMembership.user_id,
                ),
            )
            .where(
                ProjectMembership.project_id == project.id,
                ProjectMembership.project_role == project_role,
                ProjectMembership.is_active.is_(True),
                OrganizationMembership.membership_role == organization_role,
                OrganizationMembership.is_active.is_(True),
                User.role == user_role,
                User.is_active.is_(True),
            )
        )
        or 0
    )


def _active_reviewer_count(db: Session, project: Project) -> int:
    return (
        db.scalar(
            select(func.count(OrganizationMembership.id))
            .join(User, User.id == OrganizationMembership.user_id)
            .where(
                OrganizationMembership.organization_id == project.organization_id,
                OrganizationMembership.membership_role == MembershipRole.REVIEWER,
                OrganizationMembership.is_active.is_(True),
                User.role == UserRole.REVIEWER,
                User.is_active.is_(True),
            )
        )
        or 0
    )


def project_readiness(db: Session, project: Project) -> dict[str, Any]:
    active_annotators = _active_project_member_count(
        db,
        project,
        project_role=ProjectMembershipRole.ANNOTATOR,
        organization_role=MembershipRole.ANNOTATOR,
        user_role=UserRole.ANNOTATOR,
    )
    active_reviewers = _active_reviewer_count(db, project)
    published_rubrics = (
        db.scalar(
            select(func.count(Rubric.id)).where(
                Rubric.project_id == project.id,
                Rubric.status == RubricStatus.PUBLISHED,
            )
        )
        or 0
    )
    task_rows = db.execute(
        select(Task.id, Task.status).where(
            Task.project_id == project.id,
            Task.status != TaskStatus.CANCELLED,
        )
    ).all()
    task_ids = [task_id for task_id, _ in task_rows]
    assignment_counts = dict(
        db.execute(
            select(TaskAssignment.task_id, func.count(TaskAssignment.id))
            .where(
                TaskAssignment.task_id.in_(task_ids),
                TaskAssignment.status.in_(ACTIVE_ASSIGNMENT_STATUSES),
            )
            .group_by(TaskAssignment.task_id)
        ).all()
    )
    already_progressed_statuses = (TaskStatus.AWAITING_REVIEW, TaskStatus.COMPLETED)
    covered_tasks = sum(
        task_status in already_progressed_statuses
        or assignment_counts.get(task_id, 0) >= project.required_annotations_per_task
        for task_id, task_status in task_rows
    )
    settings_valid = project.required_annotations_per_task >= 1
    reviewer_ready = not project.review_required or active_reviewers > 0
    task_inventory_ready = bool(task_ids)
    assignments_ready = task_inventory_ready and covered_tasks == len(task_ids)

    items = [
        {
            "key": "settings",
            "label": "Configure project settings",
            "complete": settings_valid,
            "required": True,
            "detail": (
                f"{project.required_annotations_per_task} annotation(s) required per task; "
                f"review {'enabled' if project.review_required else 'disabled'}."
            ),
            "action": "settings",
        },
        {
            "key": "workforce",
            "label": "Create project workforce",
            "complete": active_annotators > 0,
            "required": True,
            "detail": (
                f"{active_annotators} active project Annotator(s)."
                if active_annotators
                else "Add at least one active Annotator to the project."
            ),
            "action": "workforce",
        },
        {
            "key": "rubric",
            "label": "Publish a rubric",
            "complete": published_rubrics > 0,
            "required": True,
            "detail": (
                f"{published_rubrics} published rubric version(s)."
                if published_rubrics
                else "Create a rubric with criteria and publish it."
            ),
            "action": "rubrics",
        },
        {
            "key": "tasks",
            "label": "Create or import tasks",
            "complete": task_inventory_ready,
            "required": True,
            "detail": (
                f"{len(task_ids)} non-cancelled task(s)."
                if task_inventory_ready
                else "Create at least one task for the project."
            ),
            "action": "tasks",
        },
        {
            "key": "assignments",
            "label": "Assign every task",
            "complete": assignments_ready,
            "required": True,
            "detail": (
                f"{covered_tasks} of {len(task_ids)} task(s) have "
                f"{project.required_annotations_per_task} active assignment(s)."
            ),
            "action": "assignments",
        },
        {
            "key": "reviewers",
            "label": "Verify reviewer availability",
            "complete": reviewer_ready,
            "required": project.review_required,
            "detail": (
                f"{active_reviewers} eligible organization Reviewer(s)."
                if project.review_required
                else "Review is disabled for this project."
            ),
            "action": "workforce",
        },
    ]
    blocking_reasons = [
        item["detail"] for item in items if item["required"] and not item["complete"]
    ]
    activation_blocking_reasons = blocking_reasons
    if project.status is ProjectStatus.PAUSED:
        required_keys = {"rubric", "reviewers"}
        activation_blocking_reasons = [
            item["detail"]
            for item in items
            if item["key"] in required_keys and item["required"] and not item["complete"]
        ]
    elif project.status is ProjectStatus.ACTIVE:
        activation_blocking_reasons = []
    return {
        "project_id": project.id,
        "status": project.status,
        "ready_to_activate": not activation_blocking_reasons,
        "blocking_reasons": blocking_reasons,
        "activation_blocking_reasons": activation_blocking_reasons,
        "allowed_transitions": [],
        "active_annotators": active_annotators,
        "active_reviewers": active_reviewers,
        "published_rubrics": published_rubrics,
        "task_count": len(task_ids),
        "assignment_ready_task_count": covered_tasks,
        "items": items,
    }


def activation_blockers(db: Session, project: Project) -> list[str]:
    return project_readiness(db, project)["activation_blocking_reasons"]
