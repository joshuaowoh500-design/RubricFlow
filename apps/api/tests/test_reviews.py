import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from rubricflow_api.domain_models import (
    AssignmentStatus,
    OrganizationMembership,
    ProjectMembership,
    Task,
    TaskAssignment,
    TaskStatus,
)
from rubricflow_api.evaluation_models import EvaluationSession, EvaluationStatus
from rubricflow_api.models import AuditLog, User, UserRole
from rubricflow_api.review_models import (
    ReviewAssignment,
    ReviewAssignmentStatus,
    ReviewComment,
    ReviewHistory,
)


def login(client: TestClient, email: str) -> None:
    response = client.post(
        "/auth/login", json={"email": email, "password": "CorrectHorseBattery1!"}
    )
    assert response.status_code == 200, response.text


def setup_review_workspace(client: TestClient, create_user, *, reviewer_count: int = 1) -> dict:
    admin = create_user(
        email="review-admin@example.com", username="review-admin", role=UserRole.ADMIN
    )
    annotator = create_user(email="review-annotator@example.com", username="review-annotator")
    reviewers = [
        create_user(
            email=f"reviewer-{index}@example.com",
            username=f"reviewer-{index}",
            role=UserRole.REVIEWER,
        )
        for index in range(reviewer_count)
    ]
    login(client, admin.email)
    organization = client.post(
        "/admin/organizations", json={"name": "Review Org", "slug": "review-org"}
    ).json()
    project = client.post(
        f"/admin/organizations/{organization['id']}/projects",
        json={
            "name": "Review Project",
            "slug": "review-project",
            "project_type": "text_evaluation",
        },
    ).json()
    for user, role in [
        (annotator, "annotator"),
        *[(reviewer, "reviewer") for reviewer in reviewers],
    ]:
        response = client.post(
            f"/admin/organizations/{organization['id']}/members",
            json={"user_id": str(user.id), "membership_role": role},
        )
        assert response.status_code == 201, response.text
        project_member = client.post(
            f"/admin/projects/{project['id']}/members",
            json={"user_id": str(user.id), "project_role": role},
        )
        assert project_member.status_code == 201, project_member.text
    rubric = client.post(
        f"/admin/projects/{project['id']}/rubrics",
        json={"name": "Review rubric", "version": 1},
    ).json()
    criterion = client.post(
        f"/admin/projects/{project['id']}/rubrics/{rubric['id']}/criteria",
        json={
            "name": "Rationale",
            "display_order": 0,
            "criterion_type": "text",
            "is_required": True,
            "configuration": {"is_final_rationale": True},
        },
    ).json()
    published = client.post(f"/admin/rubrics/{rubric['id']}/publish")
    assert published.status_code == 200, published.text
    return {
        "admin": admin,
        "annotator": annotator,
        "reviewers": reviewers,
        "organization": organization,
        "project": project,
        "rubric": rubric,
        "criterion": criterion,
    }


def submit_task(client: TestClient, workspace: dict, external_id: str = "review-task") -> dict:
    client.cookies.clear()
    login(client, workspace["admin"].email)
    task_response = client.post(
        f"/admin/projects/{workspace['project']['id']}/tasks",
        json={
            "external_id": external_id,
            "task_type": "text",
            "source_payload": {"prompt": "Review this answer"},
            "priority": 7,
        },
    )
    assert task_response.status_code == 201, task_response.text
    assignment_response = client.post(
        f"/admin/tasks/{task_response.json()['id']}/assignments",
        json={"annotator_id": str(workspace["annotator"].id)},
    )
    assert assignment_response.status_code == 201, assignment_response.text
    client.cookies.clear()
    login(client, workspace["annotator"].email)
    started = client.post(f"/annotator/assignments/{assignment_response.json()['id']}/evaluation")
    assert started.status_code == 200, started.text
    saved = client.put(
        f"/annotator/evaluations/{started.json()['id']}/responses",
        json={
            "version": started.json()["version"],
            "responses": [
                {
                    "criterion_id": workspace["criterion"]["id"],
                    "text_value": f"Complete rationale for {external_id}",
                }
            ],
        },
    )
    submitted = client.post(
        f"/annotator/evaluations/{started.json()['id']}/submit",
        json={"version": saved.json()["version"]},
    )
    assert submitted.status_code == 200, submitted.text
    return {
        "task": task_response.json(),
        "assignment": assignment_response.json(),
        "evaluation": submitted.json(),
    }


def submit_existing_assignment(
    client: TestClient,
    workspace: dict,
    *,
    annotator,
    assignment_id: str,
    text: str,
) -> dict:
    client.cookies.clear()
    login(client, annotator.email)
    started = client.post(f"/annotator/assignments/{assignment_id}/evaluation")
    assert started.status_code == 200, started.text
    saved = client.put(
        f"/annotator/evaluations/{started.json()['id']}/responses",
        json={
            "version": started.json()["version"],
            "responses": [{"criterion_id": workspace["criterion"]["id"], "text_value": text}],
        },
    )
    assert saved.status_code == 200, saved.text
    submitted = client.post(
        f"/annotator/evaluations/{started.json()['id']}/submit",
        json={"version": saved.json()["version"]},
    )
    assert submitted.status_code == 200, submitted.text
    return submitted.json()


def reviewer_queue(client: TestClient, reviewer_email: str) -> dict:
    client.cookies.clear()
    login(client, reviewer_email)
    response = client.get("/reviewer/reviews")
    assert response.status_code == 200, response.text
    return response.json()


def start_review(client: TestClient, review: dict) -> dict:
    response = client.post(
        f"/reviewer/reviews/{review['id']}/start", json={"version": review["version"]}
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_automatic_assignment_queue_and_role_separation(client, db, create_user) -> None:
    workspace = setup_review_workspace(client, create_user)
    submitted = submit_task(client, workspace)
    queue = reviewer_queue(client, workspace["reviewers"][0].email)
    assert queue["total"] == 1
    item = queue["items"][0]
    assert item["evaluation_id"] == submitted["evaluation"]["id"]
    assert item["assignment_method"] == "automatic"
    assert item["annotator_id"] != item["reviewer_id"]
    assert item["priority"] == 7
    assert item["rubric_name"] == "Review rubric"
    assert item["annotator_display_name"] == workspace["annotator"].display_name
    assert item["annotator_username"] == workspace["annotator"].username

    client.cookies.clear()
    login(client, workspace["annotator"].email)
    assert client.get("/reviewer/reviews").status_code == 403
    client.cookies.clear()
    login(client, workspace["reviewers"][0].email)
    assert client.get(f"/admin/projects/{workspace['project']['id']}").status_code == 403

    stored = db.scalar(select(ReviewAssignment))
    invalid = ReviewAssignment(
        organization_id=stored.organization_id,
        project_id=stored.project_id,
        task_id=stored.task_id,
        evaluation_id=stored.evaluation_id,
        annotator_id=stored.annotator_id,
        reviewer_id=stored.annotator_id,
        assignment_method="manual",
        status=ReviewAssignmentStatus.CANCELLED.value,
        evaluation_snapshot=stored.evaluation_snapshot,
        submission_time=stored.submission_time,
    )
    db.add(invalid)
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
    stored = db.scalar(select(ReviewAssignment))
    stored.status = ReviewAssignmentStatus.COMPLETED.value
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
    stored = db.scalar(select(ReviewAssignment))
    db.add(
        ReviewComment(
            review_assignment_id=stored.id,
            author_id=stored.annotator_id,
            comment="Wrong actor",
        )
    )
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_admin_can_assign_a_review_manually(client, db, create_user) -> None:
    workspace = setup_review_workspace(client, create_user)
    submitted = submit_task(client, workspace)
    automatic = db.scalar(select(ReviewAssignment))
    automatic.status = ReviewAssignmentStatus.CANCELLED.value
    db.commit()
    client.cookies.clear()
    login(client, workspace["admin"].email)
    response = client.post(
        f"/admin/evaluations/{submitted['evaluation']['id']}/review-assignment",
        json={"reviewer_id": str(workspace["reviewers"][0].id)},
    )
    assert response.status_code == 201, response.text
    assert response.json()["assignment_method"] == "manual"
    assert response.json()["assigned_by_id"] == str(workspace["admin"].id)
    assert db.scalar(
        select(ReviewHistory).where(
            ReviewHistory.review_assignment_id == uuid.UUID(response.json()["id"]),
            ReviewHistory.action == "assigned",
        )
    )
    duplicate = client.post(
        f"/admin/evaluations/{submitted['evaluation']['id']}/review-assignment",
        json={"reviewer_id": str(workspace["reviewers"][0].id)},
    )
    assert duplicate.status_code == 409


def test_review_recovery_queue_manual_assignment_and_authorization(client, db, create_user) -> None:
    workspace = setup_review_workspace(client, create_user)
    submitted = submit_task(client, workspace, "recovery-cancelled")
    original = db.scalar(select(ReviewAssignment))
    original.status = ReviewAssignmentStatus.CANCELLED.value
    original.lock_version += 1
    db.commit()

    client.cookies.clear()
    login(client, workspace["admin"].email)
    queue = client.get(f"/admin/projects/{workspace['project']['id']}/review-recovery")
    assert queue.status_code == 200, queue.text
    item = queue.json()["items"][0]
    assert item["task_external_id"] == "recovery-cancelled"
    assert item["annotator_display_name"] == workspace["annotator"].display_name
    assert item["previous_reviewer_display_name"] == workspace["reviewers"][0].display_name
    assert item["recovery_reason"] == "review_assignment_cancelled"
    assert item["review_cycle"] == 2
    reviewers = client.get(
        f"/admin/projects/{workspace['project']['id']}/review-recovery/reviewers"
    )
    assert reviewers.status_code == 200
    assert reviewers.json()[0]["display_name"] == workspace["reviewers"][0].display_name
    assigned = client.post(
        f"/admin/evaluations/{submitted['evaluation']['id']}/review-assignment",
        json={"reviewer_id": str(workspace["reviewers"][0].id)},
    )
    assert assigned.status_code == 201, assigned.text
    assert (
        client.get(f"/admin/projects/{workspace['project']['id']}/review-recovery").json()["total"]
        == 0
    )

    client.cookies.clear()
    login(client, workspace["reviewers"][0].email)
    assert (
        client.get(f"/admin/projects/{workspace['project']['id']}/review-recovery").status_code
        == 403
    )
    client.cookies.clear()
    login(client, workspace["annotator"].email)
    assert (
        client.get(f"/admin/projects/{workspace['project']['id']}/review-recovery").status_code
        == 403
    )


def test_review_recovery_reports_no_reviewer_and_rejects_ineligible_manual_target(
    client, create_user
) -> None:
    workspace = setup_review_workspace(client, create_user, reviewer_count=0)
    submitted = submit_task(client, workspace, "recovery-unassigned")
    ineligible = create_user(
        email="ineligible-reviewer@example.com",
        username="ineligible-reviewer",
        role=UserRole.REVIEWER,
    )
    client.cookies.clear()
    login(client, workspace["admin"].email)
    queue = client.get(f"/admin/projects/{workspace['project']['id']}/review-recovery")
    assert queue.status_code == 200
    assert queue.json()["items"][0]["recovery_reason"] == "no_eligible_reviewer"
    retry = client.post(
        f"/admin/evaluations/{submitted['evaluation']['id']}/review-assignment/auto"
    )
    assert retry.status_code == 409
    assert retry.json()["detail"] == "No eligible reviewer is available"
    manual = client.post(
        f"/admin/evaluations/{submitted['evaluation']['id']}/review-assignment",
        json={"reviewer_id": str(ineligible.id)},
    )
    assert manual.status_code == 400
    assert "active organization and project member" in manual.json()["detail"]


def test_review_recovery_retries_automatic_assignment_for_inactive_reviewer(
    client, db, create_user
) -> None:
    workspace = setup_review_workspace(client, create_user, reviewer_count=2)
    submitted = submit_task(client, workspace, "recovery-inactive")
    original = db.scalar(select(ReviewAssignment))
    inactive = db.get(User, original.reviewer_id)
    inactive.is_active = False
    db.commit()

    client.cookies.clear()
    login(client, workspace["admin"].email)
    queue = client.get(f"/admin/projects/{workspace['project']['id']}/review-recovery")
    assert queue.status_code == 200
    assert queue.json()["items"][0]["recovery_reason"] == "reviewer_inactive"
    retry = client.post(
        f"/admin/evaluations/{submitted['evaluation']['id']}/review-assignment/auto"
    )
    assert retry.status_code == 201, retry.text
    assert retry.json()["id"] != str(original.id)
    assert retry.json()["assignment_method"] == "automatic"
    assert retry.json()["reviewer_id"] != str(inactive.id)
    db.refresh(original)
    assert original.status == ReviewAssignmentStatus.CANCELLED.value


def test_review_recovery_blocks_reviewer_after_project_membership_is_lost(
    client, db, create_user
) -> None:
    workspace = setup_review_workspace(client, create_user)
    submit_task(client, workspace, "recovery-membership")
    original = db.scalar(select(ReviewAssignment))
    membership = db.scalar(
        select(ProjectMembership).where(
            ProjectMembership.project_id == original.project_id,
            ProjectMembership.user_id == original.reviewer_id,
        )
    )
    membership.is_active = False
    db.commit()

    client.cookies.clear()
    login(client, workspace["reviewers"][0].email)
    assert client.get(f"/reviewer/reviews/{original.id}").status_code == 404
    client.cookies.clear()
    login(client, workspace["admin"].email)
    queue = client.get(f"/admin/projects/{workspace['project']['id']}/review-recovery")
    assert queue.status_code == 200
    assert queue.json()["items"][0]["recovery_reason"] == "reviewer_membership_removed"


def test_review_recovery_reassignment_preserves_history_and_stale_protection(
    client, db, create_user
) -> None:
    workspace = setup_review_workspace(client, create_user, reviewer_count=2)
    submitted = submit_task(client, workspace, "recovery-reassign")
    original = db.scalar(select(ReviewAssignment))
    successor_reviewer = next(
        reviewer for reviewer in workspace["reviewers"] if reviewer.id != original.reviewer_id
    )
    client.cookies.clear()
    login(client, workspace["admin"].email)
    unchanged = client.post(
        f"/admin/reviews/{original.id}/reassign",
        json={"reviewer_id": str(original.reviewer_id), "version": original.lock_version},
    )
    assert unchanged.status_code == 409
    assert unchanged.json()["detail"] == "Select a different Reviewer"
    response = client.post(
        f"/admin/reviews/{original.id}/reassign",
        json={"reviewer_id": str(successor_reviewer.id), "version": original.lock_version},
    )
    assert response.status_code == 200, response.text
    assert response.json()["id"] != str(original.id)
    assert response.json()["reviewer_id"] == str(successor_reviewer.id)
    db.refresh(original)
    assert original.status == ReviewAssignmentStatus.CANCELLED.value
    assert db.scalar(
        select(ReviewHistory).where(
            ReviewHistory.review_assignment_id == original.id,
            ReviewHistory.action == "cancelled",
        )
    )
    stale = client.post(
        f"/admin/reviews/{original.id}/reassign",
        json={"reviewer_id": str(successor_reviewer.id), "version": 0},
    )
    assert stale.status_code == 409
    assert (
        len(
            list(
                db.scalars(
                    select(ReviewAssignment).where(
                        ReviewAssignment.evaluation_id == uuid.UUID(submitted["evaluation"]["id"]),
                        ReviewAssignment.status.in_(("assigned", "in_progress")),
                    )
                )
            )
        )
        == 1
    )


def test_review_recovery_is_non_disclosing_across_organizations(client, create_user) -> None:
    workspace = setup_review_workspace(client, create_user, reviewer_count=0)
    submit_task(client, workspace, "recovery-private")
    outsider = create_user(
        email="recovery-outsider@example.com",
        username="recovery-outsider",
        role=UserRole.ADMIN,
    )
    client.cookies.clear()
    login(client, outsider.email)
    assert (
        client.post(
            "/admin/organizations", json={"name": "Recovery Outside", "slug": "recovery-outside"}
        ).status_code
        == 201
    )
    assert (
        client.get(f"/admin/projects/{workspace['project']['id']}/review-recovery").status_code
        == 404
    )


def test_admin_can_create_reviewer_account(client, create_user) -> None:
    admin = create_user(
        email="reviewer-creator@example.com",
        username="reviewer-creator",
        role=UserRole.ADMIN,
    )
    login(client, admin.email)
    response = client.post(
        "/admin/reviewers",
        json={
            "email": "new-reviewer@example.com",
            "username": "new-reviewer",
            "password": "ReviewerPassword1!",
        },
    )
    assert response.status_code == 201, response.text
    assert response.json()["role"] == "reviewer"


def test_approval_locks_comments_and_completes_task(client, db, create_user) -> None:
    workspace = setup_review_workspace(client, create_user)
    submitted = submit_task(client, workspace)
    review = reviewer_queue(client, workspace["reviewers"][0].email)["items"][0]
    started = start_review(client, review)
    invalid_comment = client.post(
        f"/reviewer/reviews/{review['id']}/comments",
        json={
            "version": started["version"],
            "comments": [
                {
                    "criterion_id": "10000000-0000-4000-8000-000000000099",
                    "comment": "Unknown criterion",
                }
            ],
        },
    )
    assert invalid_comment.status_code == 422
    approved = client.post(
        f"/reviewer/reviews/{review['id']}/approve",
        json={
            "version": started["version"],
            "comments": [
                {"comment": "Strong work."},
                {
                    "criterion_id": workspace["criterion"]["id"],
                    "comment": "The rationale is complete.",
                },
            ],
        },
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["decision"] == "approved"
    assert len(approved.json()["comments"]) == 2
    assert approved.json()["project_name"] == "Review Project"
    assert approved.json()["task_external_id"] == "review-task"
    assert approved.json()["annotator_display_name"] == workspace["annotator"].display_name
    assert approved.json()["reviewer_display_name"] == workspace["reviewers"][0].display_name
    assert all(comment["author_display_name"] for comment in approved.json()["comments"])
    assert all(entry["reviewer_display_name"] for entry in approved.json()["history"])
    assert db.get(Task, uuid.UUID(submitted["task"]["id"])).status is TaskStatus.COMPLETED
    assignment = db.get(TaskAssignment, uuid.UUID(submitted["assignment"]["id"]))
    assert assignment.status is AssignmentStatus.APPROVED
    assert db.scalar(select(ReviewHistory).where(ReviewHistory.action == "approved"))
    assert db.scalar(select(AuditLog).where(AuditLog.event_type == "review_approved"))

    stale = client.post(
        f"/reviewer/reviews/{review['id']}/approve",
        json={"version": started["version"]},
    )
    assert stale.status_code == 409
    immutable = client.post(
        f"/reviewer/reviews/{review['id']}/comments",
        json={"version": approved.json()["version"], "comments": [{"comment": "Changed"}]},
    )
    assert immutable.status_code == 409
    assert db.scalar(select(ReviewComment).where(ReviewComment.comment == "Changed")) is None

    client.cookies.clear()
    login(client, workspace["admin"].email)
    assert client.get(f"/admin/reviews/{review['id']}").status_code == 200
    review_cycles = client.get(
        f"/admin/evaluations/{submitted['evaluation']['id']}/review-assignments"
    )
    assert review_cycles.status_code == 200
    assert len(review_cycles.json()) == 1
    terminal_reassignment = client.post(
        f"/admin/evaluations/{submitted['evaluation']['id']}/review-assignment",
        json={"reviewer_id": str(workspace["reviewers"][0].id)},
    )
    assert terminal_reassignment.status_code == 409
    assert terminal_reassignment.json()["detail"] == "Evaluation review is already terminal"
    outside_admin = create_user(
        email="outside-review-admin@example.com",
        username="outside-review-admin",
        role=UserRole.ADMIN,
    )
    client.cookies.clear()
    login(client, outside_admin.email)
    own_org = client.post(
        "/admin/organizations", json={"name": "Outside Org", "slug": "outside-org"}
    )
    assert own_org.status_code == 201
    assert client.get(f"/admin/reviews/{review['id']}").status_code == 404


def test_return_preserves_answers_and_requires_resubmission(client, db, create_user) -> None:
    workspace = setup_review_workspace(client, create_user)
    submitted = submit_task(client, workspace)
    review = reviewer_queue(client, workspace["reviewers"][0].email)["items"][0]
    started = start_review(client, review)
    returned = client.post(
        f"/reviewer/reviews/{review['id']}/return",
        json={"version": started["version"], "reason": "Add supporting detail."},
    )
    assert returned.status_code == 200, returned.text
    assert returned.json()["decision"] == "returned"
    assert returned.json()["comments"][0]["comment"] == "Add supporting detail."
    returned_queue = client.get("/reviewer/reviews?queue=returned")
    assert returned_queue.status_code == 200
    assert returned_queue.json()["total"] == 1
    assert returned_queue.json()["items"][0]["submission_time"] is not None
    assert client.get("/reviewer/reviews?status=completed").json()["total"] == 1
    assert client.get("/reviewer/reviews").json()["total"] == 0
    task = db.get(Task, uuid.UUID(submitted["task"]["id"]))
    assignment = db.get(TaskAssignment, uuid.UUID(submitted["assignment"]["id"]))
    evaluation = db.get(EvaluationSession, uuid.UUID(submitted["evaluation"]["id"]))
    assert task.status is TaskStatus.RETURNED
    assert assignment.status is AssignmentStatus.RETURNED
    assert evaluation.status is EvaluationStatus.IN_PROGRESS
    assert returned.json()["evaluation"]["responses"][0]["text_value"].startswith(
        "Complete rationale"
    )

    client.cookies.clear()
    login(client, workspace["annotator"].email)
    detail = client.get(f"/annotator/assignments/{assignment.id}/evaluation")
    assert detail.status_code == 200
    assert detail.json()["review_feedback"][0]["comment"] == "Add supporting detail."
    corrected = client.put(
        f"/annotator/evaluations/{evaluation.id}/responses",
        json={
            "version": detail.json()["version"],
            "responses": [
                {
                    "criterion_id": workspace["criterion"]["id"],
                    "text_value": "Corrected rationale with supporting detail",
                }
            ],
        },
    )
    assert corrected.status_code == 200, corrected.text
    resubmitted = client.post(
        f"/annotator/evaluations/{evaluation.id}/submit",
        json={"version": corrected.json()["version"]},
    )
    assert resubmitted.status_code == 200, resubmitted.text
    active_reviews = list(
        db.scalars(
            select(ReviewAssignment).where(
                ReviewAssignment.evaluation_id == evaluation.id,
                ReviewAssignment.status.in_(("assigned", "in_progress")),
            )
        )
    )
    assert len(active_reviews) == 1
    client.cookies.clear()
    login(client, workspace["reviewers"][0].email)
    historical = client.get(f"/reviewer/reviews/{review['id']}")
    assert historical.status_code == 200, historical.text
    assert historical.json()["evaluation"]["responses"][0]["text_value"].startswith(
        "Complete rationale"
    )
    current = client.get(f"/reviewer/reviews/{active_reviews[0].id}")
    assert current.status_code == 200, current.text
    assert current.json()["evaluation"]["responses"][0]["text_value"] == (
        "Corrected rationale with supporting detail"
    )
    assert db.scalar(
        select(ReviewHistory).where(
            ReviewHistory.review_assignment_id == uuid.UUID(review["id"]),
            ReviewHistory.action == "returned",
        )
    )


@pytest.mark.parametrize(
    ("rejected_counts", "expected_task_status"),
    [(True, TaskStatus.COMPLETED), (False, TaskStatus.PENDING)],
)
def test_rejection_obeys_completion_policy(
    client, db, create_user, rejected_counts, expected_task_status
) -> None:
    workspace = setup_review_workspace(client, create_user)
    client.patch(
        f"/admin/projects/{workspace['project']['id']}/settings",
        json={
            "required_annotations_per_task": 1,
            "review_required": True,
            "completion_policy": "first_valid_submission",
            "rejected_evaluations_count_as_valid": rejected_counts,
        },
    )
    submitted = submit_task(client, workspace)
    review = reviewer_queue(client, workspace["reviewers"][0].email)["items"][0]
    started = start_review(client, review)
    missing_reason = client.post(
        f"/reviewer/reviews/{review['id']}/reject",
        json={"version": started["version"]},
    )
    assert missing_reason.status_code == 422
    rejected = client.post(
        f"/reviewer/reviews/{review['id']}/reject",
        json={"version": started["version"], "reason": "Invalid outcome."},
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["decision"] == "rejected"
    assert (
        db.get(EvaluationSession, uuid.UUID(submitted["evaluation"]["id"])).status
        is EvaluationStatus.REJECTED
    )
    assert rejected.json()["comments"][0]["comment"] == "Invalid outcome."
    history = db.scalar(select(ReviewHistory).where(ReviewHistory.action == "rejected"))
    assert history is not None
    assert history.previous_status == "in_progress"
    assert history.new_status == "completed"
    assert db.get(Task, uuid.UUID(submitted["task"]["id"])).status is expected_task_status


def test_workload_balancing_and_cross_reviewer_404(client, db, create_user) -> None:
    workspace = setup_review_workspace(client, create_user, reviewer_count=2)
    submit_task(client, workspace, "balance-1")
    submit_task(client, workspace, "balance-2")
    reviews = list(db.scalars(select(ReviewAssignment).order_by(ReviewAssignment.assigned_at)))
    assert len(reviews) == 2
    assert {review.reviewer_id for review in reviews} == {
        reviewer.id for reviewer in workspace["reviewers"]
    }
    first = reviews[0]
    other = next(
        reviewer for reviewer in workspace["reviewers"] if reviewer.id != first.reviewer_id
    )
    client.cookies.clear()
    login(client, other.email)
    assert client.get(f"/reviewer/reviews/{first.id}").status_code == 404


def test_multiple_annotations_complete_only_after_required_reviews(client, db, create_user) -> None:
    workspace = setup_review_workspace(client, create_user, reviewer_count=2)
    second_annotator = create_user(
        email="second-annotator@example.com", username="second-annotator"
    )
    client.cookies.clear()
    login(client, workspace["admin"].email)
    client.post(
        f"/admin/organizations/{workspace['organization']['id']}/members",
        json={"user_id": str(second_annotator.id), "membership_role": "annotator"},
    )
    client.post(
        f"/admin/projects/{workspace['project']['id']}/members",
        json={"user_id": str(second_annotator.id), "project_role": "annotator"},
    )
    first = submit_task(client, workspace, "multi-review")
    client.cookies.clear()
    login(client, workspace["admin"].email)
    second_assignment = client.post(
        f"/admin/tasks/{first['task']['id']}/assignments",
        json={"annotator_id": str(second_annotator.id)},
    ).json()
    submit_existing_assignment(
        client,
        workspace,
        annotator=second_annotator,
        assignment_id=second_assignment["id"],
        text="Second rationale",
    )
    reviews = list(db.scalars(select(ReviewAssignment).order_by(ReviewAssignment.id)))
    assert len(reviews) == 2
    for index, review in enumerate(reviews):
        reviewer = next(item for item in workspace["reviewers"] if item.id == review.reviewer_id)
        client.cookies.clear()
        login(client, reviewer.email)
        started_review = client.post(
            f"/reviewer/reviews/{review.id}/start", json={"version": review.lock_version}
        ).json()
        response = client.post(
            f"/reviewer/reviews/{review.id}/approve",
            json={"version": started_review["version"]},
        )
        assert response.status_code == 200, response.text
        expected = TaskStatus.AWAITING_REVIEW if index == 0 else TaskStatus.COMPLETED
        assert db.get(Task, uuid.UUID(first["task"]["id"])).status is expected


def test_minimum_required_completes_after_review_threshold_with_surplus_work(
    client, db, create_user
) -> None:
    workspace = setup_review_workspace(client, create_user, reviewer_count=2)
    client.patch(
        f"/admin/projects/{workspace['project']['id']}/settings",
        json={
            "required_annotations_per_task": 2,
            "review_required": True,
            "completion_policy": "minimum_required",
            "rejected_evaluations_count_as_valid": False,
        },
    )
    second = create_user(email="minimum-second@example.com", username="minimum-second")
    surplus = create_user(email="minimum-surplus@example.com", username="minimum-surplus")
    for annotator in (second, surplus):
        response = client.post(
            f"/admin/organizations/{workspace['organization']['id']}/members",
            json={"user_id": str(annotator.id), "membership_role": "annotator"},
        )
        assert response.status_code == 201, response.text
        project_member = client.post(
            f"/admin/projects/{workspace['project']['id']}/members",
            json={"user_id": str(annotator.id), "project_role": "annotator"},
        )
        assert project_member.status_code == 201, project_member.text
    first = submit_task(client, workspace, "minimum-review-task")
    client.cookies.clear()
    login(client, workspace["admin"].email)
    second_assignment = client.post(
        f"/admin/tasks/{first['task']['id']}/assignments",
        json={"annotator_id": str(second.id)},
    )
    surplus_assignment = client.post(
        f"/admin/tasks/{first['task']['id']}/assignments",
        json={"annotator_id": str(surplus.id)},
    )
    assert second_assignment.status_code == 201, second_assignment.text
    assert surplus_assignment.status_code == 201, surplus_assignment.text
    submit_existing_assignment(
        client,
        workspace,
        annotator=second,
        assignment_id=second_assignment.json()["id"],
        text="Second minimum rationale",
    )
    reviews = list(db.scalars(select(ReviewAssignment).order_by(ReviewAssignment.id)))
    assert len(reviews) == 2
    for index, review in enumerate(reviews):
        reviewer = next(item for item in workspace["reviewers"] if item.id == review.reviewer_id)
        client.cookies.clear()
        login(client, reviewer.email)
        started = client.post(
            f"/reviewer/reviews/{review.id}/start",
            json={"version": review.lock_version},
        )
        approved = client.post(
            f"/reviewer/reviews/{review.id}/approve",
            json={"version": started.json()["version"]},
        )
        assert approved.status_code == 200, approved.text
        expected = TaskStatus.COMPLETED if index == 1 else TaskStatus.ASSIGNED
        assert db.get(Task, uuid.UUID(first["task"]["id"])).status is expected
    assert (
        db.get(TaskAssignment, uuid.UUID(surplus_assignment.json()["id"])).status
        is AssignmentStatus.ASSIGNED
    )


def test_return_cannot_reopen_task_completed_by_another_review(client, db, create_user) -> None:
    workspace = setup_review_workspace(client, create_user, reviewer_count=2)
    client.patch(
        f"/admin/projects/{workspace['project']['id']}/settings",
        json={
            "required_annotations_per_task": 1,
            "review_required": True,
            "completion_policy": "first_valid_submission",
            "rejected_evaluations_count_as_valid": False,
        },
    )
    second_annotator = create_user(email="terminal-second@example.com", username="terminal-second")
    client.post(
        f"/admin/organizations/{workspace['organization']['id']}/members",
        json={"user_id": str(second_annotator.id), "membership_role": "annotator"},
    )
    client.post(
        f"/admin/projects/{workspace['project']['id']}/members",
        json={"user_id": str(second_annotator.id), "project_role": "annotator"},
    )
    first = submit_task(client, workspace, "terminal-review-task")
    client.cookies.clear()
    login(client, workspace["admin"].email)
    second_assignment = client.post(
        f"/admin/tasks/{first['task']['id']}/assignments",
        json={"annotator_id": str(second_annotator.id)},
    )
    assert second_assignment.status_code == 201, second_assignment.text
    second_evaluation = submit_existing_assignment(
        client,
        workspace,
        annotator=second_annotator,
        assignment_id=second_assignment.json()["id"],
        text="Second submitted rationale",
    )
    reviews = {
        str(review.evaluation_id): review for review in db.scalars(select(ReviewAssignment)).all()
    }
    first_review = reviews[first["evaluation"]["id"]]
    first_reviewer = next(
        reviewer for reviewer in workspace["reviewers"] if reviewer.id == first_review.reviewer_id
    )
    client.cookies.clear()
    login(client, first_reviewer.email)
    first_started = start_review(
        client, {"id": str(first_review.id), "version": first_review.lock_version}
    )
    approved = client.post(
        f"/reviewer/reviews/{first_review.id}/approve",
        json={"version": first_started["version"]},
    )
    assert approved.status_code == 200, approved.text
    assert db.get(Task, uuid.UUID(first["task"]["id"])).status is TaskStatus.COMPLETED

    second_review = reviews[second_evaluation["id"]]
    second_reviewer = next(
        reviewer for reviewer in workspace["reviewers"] if reviewer.id == second_review.reviewer_id
    )
    client.cookies.clear()
    login(client, second_reviewer.email)
    second_started = client.post(
        f"/reviewer/reviews/{second_review.id}/start",
        json={"version": second_review.lock_version},
    )
    assert second_started.status_code == 200, second_started.text
    returned = client.post(
        f"/reviewer/reviews/{second_review.id}/return",
        json={"version": second_started.json()["version"], "reason": "Needs correction"},
    )
    assert returned.status_code == 409
    assert returned.json()["detail"] == "Terminal task cannot be returned"
    db.refresh(second_review)
    assert second_review.status == ReviewAssignmentStatus.IN_PROGRESS.value
    assert db.get(Task, uuid.UUID(first["task"]["id"])).status is TaskStatus.COMPLETED


def test_removing_reviewer_cancels_active_work_and_audits(client, db, create_user) -> None:
    workspace = setup_review_workspace(client, create_user)
    submit_task(client, workspace)
    review = db.scalar(select(ReviewAssignment))
    client.cookies.clear()
    login(client, workspace["admin"].email)
    response = client.delete(
        f"/admin/organizations/{workspace['organization']['id']}/members/{workspace['reviewers'][0].id}"
    )
    assert response.status_code == 204, response.text
    db.refresh(review)
    assert review.status == ReviewAssignmentStatus.CANCELLED.value
    membership = db.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.user_id == workspace["reviewers"][0].id
        )
    )
    assert not membership.is_active
    assert db.scalar(
        select(AuditLog).where(AuditLog.event_type == "review_cancelled_membership_removed")
    )
    client.cookies.clear()
    login(client, workspace["reviewers"][0].email)
    assert client.get(f"/reviewer/reviews/{review.id}").status_code == 404


def test_deactivating_reviewer_cancels_active_work_before_reactivation(
    client, db, create_user
) -> None:
    workspace = setup_review_workspace(client, create_user)
    submitted = submit_task(client, workspace)
    review = db.scalar(select(ReviewAssignment))
    client.cookies.clear()
    login(client, workspace["admin"].email)
    response = client.patch(
        f"/admin/users/{workspace['reviewers'][0].id}/status",
        json={"is_active": False},
    )
    assert response.status_code == 200, response.text
    db.refresh(review)
    assert review.status == ReviewAssignmentStatus.CANCELLED.value
    assert db.scalar(
        select(AuditLog).where(AuditLog.event_type == "review_cancelled_account_deactivated")
    )
    inactive_login = client.post(
        "/auth/login",
        json={
            "email": workspace["reviewers"][0].email,
            "password": "CorrectHorseBattery1!",
        },
    )
    assert inactive_login.status_code == 401

    client.cookies.clear()
    login(client, workspace["admin"].email)
    reactivated = client.patch(
        f"/admin/users/{workspace['reviewers'][0].id}/status",
        json={"is_active": True},
    )
    assert reactivated.status_code == 200
    reassigned = client.post(
        f"/admin/evaluations/{submitted['evaluation']['id']}/review-assignment",
        json={"reviewer_id": str(workspace["reviewers"][0].id)},
    )
    assert reassigned.status_code == 201, reassigned.text
    assert reassigned.json()["id"] != str(review.id)


def test_admin_cannot_deactivate_reviewer_from_another_organization(
    client, db, create_user
) -> None:
    workspace = setup_review_workspace(client, create_user)
    submit_task(client, workspace)
    review = db.scalar(select(ReviewAssignment))
    outsider = create_user(
        email="outside-admin@example.com",
        username="outside-admin",
        role=UserRole.ADMIN,
    )
    client.cookies.clear()
    login(client, outsider.email)
    outside_organization = client.post(
        "/admin/organizations",
        json={"name": "Outside organization", "slug": "outside-organization"},
    )
    assert outside_organization.status_code == 201

    response = client.patch(
        f"/admin/users/{workspace['reviewers'][0].id}/status",
        json={"is_active": False},
    )

    assert response.status_code == 404
    db.refresh(workspace["reviewers"][0])
    db.refresh(review)
    assert workspace["reviewers"][0].is_active
    assert review.status in (
        ReviewAssignmentStatus.ASSIGNED.value,
        ReviewAssignmentStatus.IN_PROGRESS.value,
    )


def test_disabling_project_review_cancels_stale_review_work(client, db, create_user) -> None:
    workspace = setup_review_workspace(client, create_user)
    submitted = submit_task(client, workspace)
    review = db.scalar(select(ReviewAssignment))
    client.cookies.clear()
    login(client, workspace["admin"].email)
    response = client.patch(
        f"/admin/projects/{workspace['project']['id']}/settings",
        json={
            "required_annotations_per_task": 1,
            "review_required": False,
            "completion_policy": "all_assigned",
            "rejected_evaluations_count_as_valid": False,
        },
    )
    assert response.status_code == 200, response.text
    db.refresh(review)
    assert review.status == ReviewAssignmentStatus.CANCELLED.value
    assert db.get(Task, uuid.UUID(submitted["task"]["id"])).status is TaskStatus.COMPLETED
    assert db.scalar(
        select(AuditLog).where(AuditLog.event_type == "review_cancelled_project_review_disabled")
    )
