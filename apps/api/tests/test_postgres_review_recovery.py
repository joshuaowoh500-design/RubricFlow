from __future__ import annotations

import os
import threading
import uuid
from collections.abc import Generator
from datetime import UTC, datetime

import pytest
from fastapi import HTTPException, Request
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from rubricflow_api.database import Base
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
    RubricStatus,
    Task,
    TaskAssignment,
    TaskStatus,
)
from rubricflow_api.evaluation_models import EvaluationSession, EvaluationStatus
from rubricflow_api.models import User, UserRole
from rubricflow_api.review_models import ReviewAssignment, ReviewDecision
from rubricflow_api.review_service import (
    ACTIVE_REVIEW_STATUSES,
    cancel_reviews_for_deactivated_reviewer,
    create_review_assignment,
    decide_review,
    ensure_automatic_review_assignment,
    reassign_review,
)
from rubricflow_api.workspaces import remove_project_member

postgres_url = os.getenv("RUBRICFLOW_TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not postgres_url, reason="requires live PostgreSQL")


@pytest.fixture
def recovery_sessions() -> Generator[sessionmaker[Session], None, None]:
    assert postgres_url is not None
    engine = create_engine(postgres_url, pool_size=8)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    yield factory
    Base.metadata.drop_all(engine)
    engine.dispose()


def request() -> Request:
    return Request({"type": "http", "method": "POST", "path": "/", "headers": []})


def seed_recovery(factory: sessionmaker[Session]) -> dict[str, uuid.UUID]:
    now = datetime.now(UTC)
    with factory() as db:
        admin = User(
            display_name="Recovery Admin",
            email="pg-recovery-admin@example.com",
            username="pg-recovery-admin",
            password_hash="test",
            role=UserRole.ADMIN,
            is_active=True,
            is_verified=True,
        )
        annotator = User(
            display_name="Recovery Annotator",
            email="pg-recovery-annotator@example.com",
            username="pg-recovery-annotator",
            password_hash="test",
            role=UserRole.ANNOTATOR,
            is_active=True,
            is_verified=True,
        )
        first = User(
            display_name="First Reviewer",
            email="pg-first-reviewer@example.com",
            username="pg-first-reviewer",
            password_hash="test",
            role=UserRole.REVIEWER,
            is_active=True,
            is_verified=True,
        )
        second = User(
            display_name="Second Reviewer",
            email="pg-second-reviewer@example.com",
            username="pg-second-reviewer",
            password_hash="test",
            role=UserRole.REVIEWER,
            is_active=True,
            is_verified=True,
        )
        db.add_all([admin, annotator, first, second])
        db.flush()
        organization = Organization(
            name="Recovery Org", slug="pg-recovery-org", created_by_id=admin.id
        )
        db.add(organization)
        db.flush()
        db.add_all(
            [
                OrganizationMembership(
                    organization_id=organization.id,
                    user_id=admin.id,
                    membership_role=MembershipRole.OWNER,
                ),
                OrganizationMembership(
                    organization_id=organization.id,
                    user_id=annotator.id,
                    membership_role=MembershipRole.ANNOTATOR,
                ),
                OrganizationMembership(
                    organization_id=organization.id,
                    user_id=first.id,
                    membership_role=MembershipRole.REVIEWER,
                ),
                OrganizationMembership(
                    organization_id=organization.id,
                    user_id=second.id,
                    membership_role=MembershipRole.REVIEWER,
                ),
            ]
        )
        project = Project(
            organization_id=organization.id,
            name="Recovery Project",
            slug="pg-recovery-project",
            project_type=ProjectType.TEXT_EVALUATION,
            status=ProjectStatus.ACTIVE,
            review_required=True,
            created_by_id=admin.id,
        )
        db.add(project)
        db.flush()
        db.add_all(
            [
                ProjectMembership(
                    organization_id=organization.id,
                    project_id=project.id,
                    user_id=annotator.id,
                    project_role=ProjectMembershipRole.ANNOTATOR,
                ),
                ProjectMembership(
                    organization_id=organization.id,
                    project_id=project.id,
                    user_id=first.id,
                    project_role=ProjectMembershipRole.REVIEWER,
                ),
                ProjectMembership(
                    organization_id=organization.id,
                    project_id=project.id,
                    user_id=second.id,
                    project_role=ProjectMembershipRole.REVIEWER,
                ),
            ]
        )
        rubric = Rubric(
            organization_id=organization.id,
            project_id=project.id,
            name="Recovery rubric",
            version=1,
            status=RubricStatus.PUBLISHED,
            created_by_id=admin.id,
        )
        db.add(rubric)
        db.flush()
        task = Task(
            organization_id=organization.id,
            project_id=project.id,
            external_id="pg-recovery-task",
            task_type="text",
            source_payload={"prompt": "Review"},
            task_metadata={},
            status=TaskStatus.AWAITING_REVIEW,
            created_by_id=admin.id,
        )
        db.add(task)
        db.flush()
        assignment = TaskAssignment(
            task_id=task.id,
            annotator_id=annotator.id,
            assigned_by_id=admin.id,
            status=AssignmentStatus.SUBMITTED,
            submitted_at=now,
        )
        db.add(assignment)
        db.flush()
        evaluation = EvaluationSession(
            organization_id=organization.id,
            project_id=project.id,
            task_id=task.id,
            assignment_id=assignment.id,
            annotator_id=annotator.id,
            rubric_id=rubric.id,
            rubric_version=1,
            task_snapshot={
                "id": str(task.id),
                "external_id": task.external_id,
                "task_type": "text",
                "batch_id": None,
                "source_payload": task.source_payload,
                "metadata": {},
            },
            media_snapshot={
                "layout": "single",
                "items": [
                    {
                        "id": "prompt",
                        "label": "Prompt",
                        "media_type": "text",
                        "text": "Review",
                        "url": None,
                        "language": None,
                        "role": None,
                        "alt_text": None,
                        "copy_allowed": False,
                    }
                ],
            },
            rubric_snapshot={
                "id": str(rubric.id),
                "name": rubric.name,
                "description": None,
                "version": 1,
                "instructions": {},
                "criteria": [],
            },
            status=EvaluationStatus.SUBMITTED,
            lock_version=1,
            started_at=now,
            submitted_at=now,
        )
        db.add(evaluation)
        db.commit()
        return {
            "admin": admin.id,
            "annotator": annotator.id,
            "first": first.id,
            "second": second.id,
            "organization": organization.id,
            "project": project.id,
            "task": task.id,
            "assignment": assignment.id,
            "evaluation": evaluation.id,
        }


def active_count(db: Session, evaluation_id: uuid.UUID) -> int:
    return (
        db.scalar(
            select(func.count(ReviewAssignment.id)).where(
                ReviewAssignment.evaluation_id == evaluation_id,
                ReviewAssignment.status.in_(ACTIVE_REVIEW_STATUSES),
            )
        )
        or 0
    )


def concurrent(factory: sessionmaker[Session], actions) -> list[int]:
    barrier = threading.Barrier(len(actions))
    statuses: list[int] = []
    errors: list[BaseException] = []

    def run(action):
        with factory() as db:
            barrier.wait(timeout=5)
            try:
                action(db)
                statuses.append(200)
            except HTTPException as exc:
                statuses.append(exc.status_code)
            except BaseException as exc:
                errors.append(exc)

    threads = [threading.Thread(target=run, args=(action,)) for action in actions]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert all(not thread.is_alive() for thread in threads)
    assert errors == []
    return statuses


def test_concurrent_manual_recovery_creates_one_active_review(recovery_sessions) -> None:
    ids = seed_recovery(recovery_sessions)

    def assign(reviewer_id):
        def action(db):
            evaluation = db.get(EvaluationSession, ids["evaluation"])
            create_review_assignment(
                db,
                evaluation=evaluation,
                reviewer_id=reviewer_id,
                assigned_by_id=ids["admin"],
                method="manual",
                ip_address=None,
            )
            db.commit()

        return action

    statuses = concurrent(recovery_sessions, [assign(ids["first"]), assign(ids["second"])])
    assert sorted(statuses) == [200, 409]
    with recovery_sessions() as db:
        assert active_count(db, ids["evaluation"]) == 1


def test_automatic_and_manual_recovery_race_keeps_one_active_review(recovery_sessions) -> None:
    ids = seed_recovery(recovery_sessions)

    def automatic(db):
        ensure_automatic_review_assignment(db, evaluation_id=ids["evaluation"], ip_address=None)
        db.commit()

    def manual(db):
        create_review_assignment(
            db,
            evaluation=db.get(EvaluationSession, ids["evaluation"]),
            reviewer_id=ids["second"],
            assigned_by_id=ids["admin"],
            method="manual",
            ip_address=None,
        )
        db.commit()

    concurrent(recovery_sessions, [automatic, manual])
    with recovery_sessions() as db:
        assert active_count(db, ids["evaluation"]) == 1


def test_reassignment_and_reviewer_decision_race_is_terminal_or_recovered(
    recovery_sessions,
) -> None:
    ids = seed_recovery(recovery_sessions)
    with recovery_sessions() as db:
        review = create_review_assignment(
            db,
            evaluation=db.get(EvaluationSession, ids["evaluation"]),
            reviewer_id=ids["first"],
            assigned_by_id=ids["admin"],
            method="manual",
            ip_address=None,
        )
        db.commit()
        review_id = review.id

    def reassign(db):
        reassign_review(
            db,
            review_id=review_id,
            reviewer_id=ids["second"],
            expected_version=0,
            assigned_by_id=ids["admin"],
            ip_address=None,
        )
        db.commit()

    def decide(db):
        decide_review(
            db,
            review_id=review_id,
            reviewer_id=ids["first"],
            expected_version=0,
            decision=ReviewDecision.APPROVED,
            writes=[],
            ip_address=None,
        )

    statuses = concurrent(recovery_sessions, [reassign, decide])
    assert sorted(statuses) == [200, 409]
    with recovery_sessions() as db:
        reviews = list(
            db.scalars(
                select(ReviewAssignment).where(ReviewAssignment.evaluation_id == ids["evaluation"])
            )
        )
        assert sum(review.status in ACTIVE_REVIEW_STATUSES for review in reviews) <= 1
        assert sum(review.decision == ReviewDecision.APPROVED.value for review in reviews) <= 1


def test_recovery_and_reviewer_deactivation_race_fails_safely(recovery_sessions) -> None:
    ids = seed_recovery(recovery_sessions)

    def recover(db):
        create_review_assignment(
            db,
            evaluation=db.get(EvaluationSession, ids["evaluation"]),
            reviewer_id=ids["first"],
            assigned_by_id=ids["admin"],
            method="manual",
            ip_address=None,
        )
        db.commit()

    def deactivate(db):
        user = db.scalar(select(User).where(User.id == ids["first"]).with_for_update())
        user.is_active = False
        cancel_reviews_for_deactivated_reviewer(
            db, reviewer_id=user.id, actor_id=ids["admin"], ip_address=None
        )
        db.commit()

    concurrent(recovery_sessions, [recover, deactivate])
    with recovery_sessions() as db:
        assert db.get(User, ids["first"]).is_active is False
        assert active_count(db, ids["evaluation"]) == 0


def test_recovery_and_project_membership_removal_race_fails_safely(recovery_sessions) -> None:
    ids = seed_recovery(recovery_sessions)

    def recover(db):
        create_review_assignment(
            db,
            evaluation=db.get(EvaluationSession, ids["evaluation"]),
            reviewer_id=ids["first"],
            assigned_by_id=ids["admin"],
            method="manual",
            ip_address=None,
        )
        db.commit()

    def remove(db):
        remove_project_member(
            ids["project"], ids["first"], request(), db, db.get(User, ids["admin"])
        )

    statuses = concurrent(recovery_sessions, [recover, remove])
    assert 200 in statuses
    with recovery_sessions() as db:
        membership = db.scalar(
            select(ProjectMembership).where(
                ProjectMembership.project_id == ids["project"],
                ProjectMembership.user_id == ids["first"],
            )
        )
        assert not (membership.is_active is False and active_count(db, ids["evaluation"]) > 0)


def test_evaluation_resubmission_and_recovery_do_not_duplicate_cycle(recovery_sessions) -> None:
    ids = seed_recovery(recovery_sessions)
    with recovery_sessions() as db:
        evaluation = db.get(EvaluationSession, ids["evaluation"])
        evaluation.status = EvaluationStatus.IN_PROGRESS
        evaluation.submitted_at = None
        db.commit()

    def resubmit(db):
        db.scalar(
            select(Organization).where(Organization.id == ids["organization"]).with_for_update()
        )
        db.scalar(select(Project).where(Project.id == ids["project"]).with_for_update())
        evaluation = db.scalar(
            select(EvaluationSession)
            .where(EvaluationSession.id == ids["evaluation"])
            .with_for_update()
        )
        evaluation.status = EvaluationStatus.SUBMITTED
        evaluation.submitted_at = datetime.now(UTC)
        db.flush()
        ensure_automatic_review_assignment(db, evaluation_id=evaluation.id, ip_address=None)
        db.commit()

    def recover(db):
        create_review_assignment(
            db,
            evaluation=db.get(EvaluationSession, ids["evaluation"]),
            reviewer_id=ids["second"],
            assigned_by_id=ids["admin"],
            method="manual",
            ip_address=None,
        )
        db.commit()

    concurrent(recovery_sessions, [resubmit, recover])
    with recovery_sessions() as db:
        assert active_count(db, ids["evaluation"]) == 1
