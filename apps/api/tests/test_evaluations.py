import uuid
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from rubricflow_api.assignment_services import recalculate_task_status
from rubricflow_api.domain_models import (
    AssignmentStatus,
    Rubric,
    RubricCriterion,
    Task,
    TaskAssignment,
    TaskStatus,
)
from rubricflow_api.evaluation_models import (
    EvaluationRejection,
    EvaluationResponse,
    EvaluationSession,
    EvaluationStatus,
)
from rubricflow_api.models import AuditLog, UserRole


def login(client: TestClient, email: str) -> None:
    response = client.post(
        "/auth/login",
        json={"email": email, "password": "CorrectHorseBattery1!"},
    )
    assert response.status_code == 200


def setup_evaluation_workspace(client: TestClient, create_user) -> dict:
    admin = create_user(
        email="evaluation-admin@example.com",
        username="evaluation-admin",
        role=UserRole.ADMIN,
    )
    annotator = create_user(
        email="evaluation-worker@example.com",
        username="evaluation-worker",
    )
    other = create_user(
        email="other-worker@example.com",
        username="other-worker",
    )
    login(client, admin.email)
    organization_response = client.post(
        "/admin/organizations",
        json={"name": "Evaluation Organization", "slug": "evaluation-organization"},
    )
    assert organization_response.status_code == 201, organization_response.text
    organization = organization_response.json()
    project_response = client.post(
        f"/admin/organizations/{organization['id']}/projects",
        json={
            "name": "Universal Evaluation",
            "slug": "universal-evaluation",
            "description": "Evaluation engine test project",
            "project_type": "multimodal_evaluation",
        },
    )
    assert project_response.status_code == 201, project_response.text
    project = project_response.json()
    for user in (annotator, other):
        response = client.post(
            f"/admin/organizations/{organization['id']}/members",
            json={"user_id": str(user.id), "membership_role": "annotator"},
        )
        assert response.status_code == 201, response.text
        project_member = client.post(
            f"/admin/projects/{project['id']}/members",
            json={"user_id": str(user.id), "project_role": "annotator"},
        )
        assert project_member.status_code == 201, project_member.text

    rubric_response = client.post(
        f"/admin/projects/{project['id']}/rubrics",
        json={
            "name": "Universal Quality Rubric",
            "description": "Snapshot this rubric at evaluation start.",
            "version": 3,
            "instructions": {
                "title": "Evaluation instructions",
                "formatted_text": "Compare the source and candidate carefully.",
                "rejection_guidance": "Reject only when the task cannot be evaluated.",
                "playback_notes": "Use normal playback speed first.",
                "rejection_reasons": [
                    {
                        "value": "missing_media",
                        "label": "Required media is missing",
                        "comment_required": True,
                    },
                    {
                        "value": "wrong_language",
                        "label": "Wrong language",
                        "comment_required": False,
                    },
                ],
            },
        },
    )
    assert rubric_response.status_code == 201, rubric_response.text
    rubric = rubric_response.json()

    criterion_payloads = [
        {
            "name": "Accuracy",
            "description": "Rate factual and semantic accuracy.",
            "display_order": 0,
            "criterion_type": "numeric_score",
            "is_required": True,
            "minimum_score": 1,
            "maximum_score": 5,
            "configuration": {"helper_text": "1 is poor and 5 is excellent."},
        },
        {
            "name": "Visual issues",
            "display_order": 1,
            "criterion_type": "multi_select",
            "is_required": True,
            "allowed_options": ["Other issue", "Blurriness", "No issue found"],
            "configuration": {
                "comment_required_options": ["Other issue"],
                "exclusive_options": ["No issue found"],
                "max_selected": 2,
            },
        },
        {
            "name": "Comfort sharing",
            "display_order": 2,
            "criterion_type": "single_select",
            "is_required": True,
            "allowed_options": ["Comfortable", "Unsure", "Not comfortable"],
            "configuration": {},
        },
        {
            "name": "Final rationale",
            "display_order": 3,
            "criterion_type": "text",
            "is_required": True,
            "configuration": {"is_final_rationale": True, "max_length": 2000},
        },
        {
            "name": "Candidate acceptable",
            "display_order": 4,
            "criterion_type": "boolean",
            "is_required": False,
            "configuration": {},
        },
    ]
    criteria = []
    for payload in criterion_payloads:
        response = client.post(
            f"/admin/projects/{project['id']}/rubrics/{rubric['id']}/criteria",
            json=payload,
        )
        assert response.status_code == 201, response.text
        criteria.append(response.json())

    published = client.post(f"/admin/rubrics/{rubric['id']}/publish")
    assert published.status_code == 200, published.text
    rubric = published.json()
    settings = client.patch(
        f"/admin/projects/{project['id']}/settings",
        json={
            "required_annotations_per_task": 1,
            "review_required": False,
            "completion_policy": "all_assigned",
            "rejected_evaluations_count_as_valid": True,
        },
    )
    assert settings.status_code == 200, settings.text
    project = settings.json()

    task_response = client.post(
        f"/admin/projects/{project['id']}/tasks",
        json={
            "external_id": "evaluation-001",
            "task_type": "multimodal",
            "source_payload": {
                "media": {
                    "layout": "side_by_side",
                    "items": [
                        {
                            "id": "source",
                            "label": "Source text",
                            "media_type": "text",
                            "text": "Original content",
                            "language": "ja",
                            "role": "source",
                            "copy_allowed": True,
                        },
                        {
                            "id": "candidate",
                            "label": "Candidate image",
                            "media_type": "image",
                            "url": "https://media.example.test/candidate.png",
                            "alt_text": "Candidate frame",
                            "role": "candidate",
                        },
                    ],
                }
            },
            "metadata": {"locale": "ja-JP"},
            "priority": 5,
        },
    )
    assert task_response.status_code == 201, task_response.text
    task = task_response.json()
    assignment_response = client.post(
        f"/admin/tasks/{task['id']}/assignments",
        json={"annotator_id": str(annotator.id)},
    )
    assert assignment_response.status_code == 201, assignment_response.text
    return {
        "admin": admin,
        "annotator": annotator,
        "other": other,
        "organization": organization,
        "project": project,
        "rubric": rubric,
        "criteria": criteria,
        "task": task,
        "assignment": assignment_response.json(),
    }


def start_evaluation(client: TestClient, workspace: dict) -> dict:
    client.cookies.clear()
    login(client, workspace["annotator"].email)
    response = client.post(f"/annotator/assignments/{workspace['assignment']['id']}/evaluation")
    assert response.status_code == 200, response.text
    return response.json()


def complete_response_payload(workspace: dict, version: int) -> dict:
    accuracy, issues, comfort, rationale, acceptable = workspace["criteria"]
    return {
        "version": version,
        "responses": [
            {"criterion_id": accuracy["id"], "numeric_value": 4},
            {"criterion_id": issues["id"], "selected_options": ["No issue found"]},
            {"criterion_id": comfort["id"], "selected_options": ["Comfortable"]},
            {
                "criterion_id": rationale["id"],
                "text_value": "The candidate is accurate, clear, and comfortable to share.",
            },
            {"criterion_id": acceptable["id"], "boolean_value": True},
        ],
    }


def create_assignment_for_task(
    client: TestClient,
    workspace: dict,
    annotator_id: uuid.UUID,
    *,
    expires_at: datetime | None = None,
) -> dict:
    payload = {"annotator_id": str(annotator_id)}
    if expires_at is not None:
        payload["expires_at"] = expires_at.isoformat()
    response = client.post(
        f"/admin/tasks/{workspace['task']['id']}/assignments",
        json=payload,
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_task_assignment(
    client: TestClient,
    workspace: dict,
    *,
    external_id: str,
    priority: int,
    annotator_id: uuid.UUID,
    expires_at: datetime | None = None,
) -> tuple[dict, dict]:
    task_response = client.post(
        f"/admin/projects/{workspace['project']['id']}/tasks",
        json={
            "external_id": external_id,
            "task_type": "text",
            "source_payload": {"text": external_id},
            "priority": priority,
        },
    )
    assert task_response.status_code == 201, task_response.text
    task = task_response.json()
    payload = {"annotator_id": str(annotator_id)}
    if expires_at is not None:
        payload["expires_at"] = expires_at.isoformat()
    assignment_response = client.post(
        f"/admin/tasks/{task['id']}/assignments",
        json=payload,
    )
    assert assignment_response.status_code == 201, assignment_response.text
    return task, assignment_response.json()


def save_and_submit(client: TestClient, workspace: dict, evaluation: dict) -> dict:
    saved = client.put(
        f"/annotator/evaluations/{evaluation['id']}/responses",
        json=complete_response_payload(workspace, evaluation["version"]),
    )
    assert saved.status_code == 200, saved.text
    submitted = client.post(
        f"/annotator/evaluations/{evaluation['id']}/submit",
        json={"version": saved.json()["version"]},
    )
    assert submitted.status_code == 200, submitted.text
    return submitted.json()


def test_session_creation_resume_and_snapshot_preservation(
    client: TestClient, db: Session, create_user
) -> None:
    workspace = setup_evaluation_workspace(client, create_user)
    evaluation = start_evaluation(client, workspace)

    assert evaluation["status"] == "in_progress"
    assert evaluation["version"] == 0
    assert evaluation["snapshot_schema_version"] == 1
    assert evaluation["rubric_version"] == 3
    assert evaluation["task"]["metadata"] == {"locale": "ja-JP"}
    assert evaluation["media"]["layout"] == "side_by_side"
    assert evaluation["rubric"]["instructions"]["title"] == "Evaluation instructions"
    assert [item["name"] for item in evaluation["rubric"]["criteria"]] == [
        "Accuracy",
        "Visual issues",
        "Comfort sharing",
        "Final rationale",
        "Candidate acceptable",
    ]

    rubric = db.get(Rubric, uuid.UUID(workspace["rubric"]["id"]))
    criterion = db.get(RubricCriterion, uuid.UUID(workspace["criteria"][0]["id"]))
    task = db.get(Task, uuid.UUID(workspace["task"]["id"]))
    assert rubric and criterion and task
    rubric.instructions = {"title": "Changed live instructions"}
    criterion.name = "Changed live criterion"
    task.task_metadata = {"locale": "changed"}
    db.commit()

    resumed = client.post(f"/annotator/assignments/{workspace['assignment']['id']}/evaluation")
    assert resumed.status_code == 200
    assert resumed.json()["id"] == evaluation["id"]
    assert resumed.json()["rubric"]["criteria"][0]["name"] == "Accuracy"
    assert resumed.json()["rubric"]["instructions"]["title"] == "Evaluation instructions"
    assert resumed.json()["task"]["metadata"] == {"locale": "ja-JP"}
    assert db.scalar(select(func.count()).select_from(EvaluationSession)) == 1
    assert db.scalar(select(AuditLog).where(AuditLog.event_type == "evaluation_started"))


def test_single_bulk_autosave_conflict_and_reset(
    client: TestClient, db: Session, create_user
) -> None:
    workspace = setup_evaluation_workspace(client, create_user)
    evaluation = start_evaluation(client, workspace)
    accuracy, issues, _, rationale, _ = workspace["criteria"]

    saved_one = client.put(
        f"/annotator/evaluations/{evaluation['id']}/responses/{accuracy['id']}",
        json={"version": 0, "response": {"numeric_value": 5}},
    )
    assert saved_one.status_code == 200, saved_one.text
    assert saved_one.json()["version"] == 1
    assert saved_one.json()["responses"][0]["numeric_value"] == 5

    saved_bulk = client.put(
        f"/annotator/evaluations/{evaluation['id']}/responses",
        json={
            "version": 1,
            "responses": [
                {
                    "criterion_id": issues["id"],
                    "selected_options": ["Other issue"],
                    "text_value": "The lower face flickers briefly.",
                },
                {
                    "criterion_id": rationale["id"],
                    "text_value": "Strong overall with a minor visual issue.",
                },
            ],
        },
    )
    assert saved_bulk.status_code == 200, saved_bulk.text
    assert saved_bulk.json()["version"] == 2
    assert len(saved_bulk.json()["responses"]) == 3

    stale = client.put(
        f"/annotator/evaluations/{evaluation['id']}/responses/{accuracy['id']}",
        json={"version": 1, "response": {"numeric_value": 1}},
    )
    assert stale.status_code == 409
    assert stale.json()["detail"] == "Evaluation version conflict"

    reset = client.post(
        f"/annotator/evaluations/{evaluation['id']}/reset",
        json={"version": 2},
    )
    assert reset.status_code == 200, reset.text
    assert reset.json()["status"] == "draft"
    assert reset.json()["version"] == 3
    assert reset.json()["responses"] == []
    assert db.scalar(select(func.count()).select_from(EvaluationResponse)) == 0
    assert db.get(Task, uuid.UUID(workspace["task"]["id"])).status is TaskStatus.IN_PROGRESS


def test_response_validation_uses_snapshot_configuration(client: TestClient, create_user) -> None:
    workspace = setup_evaluation_workspace(client, create_user)
    evaluation = start_evaluation(client, workspace)
    accuracy, issues, comfort, _, _ = workspace["criteria"]

    invalid_score = client.put(
        f"/annotator/evaluations/{evaluation['id']}/responses/{accuracy['id']}",
        json={"version": 0, "response": {"numeric_value": 6}},
    )
    assert invalid_score.status_code == 422
    assert accuracy["id"] in invalid_score.text

    invalid_option = client.put(
        f"/annotator/evaluations/{evaluation['id']}/responses/{issues['id']}",
        json={"version": 0, "response": {"selected_options": ["Not configured"]}},
    )
    assert invalid_option.status_code == 422

    other_without_comment = client.put(
        f"/annotator/evaluations/{evaluation['id']}/responses/{issues['id']}",
        json={"version": 0, "response": {"selected_options": ["Other issue"]}},
    )
    assert other_without_comment.status_code == 422
    assert "supporting comment" in other_without_comment.text

    mutually_exclusive = client.put(
        f"/annotator/evaluations/{evaluation['id']}/responses/{issues['id']}",
        json={
            "version": 0,
            "response": {
                "selected_options": ["No issue found", "Other issue"],
                "text_value": "Conflicting selection",
            },
        },
    )
    assert mutually_exclusive.status_code == 422
    assert "exclusive" in mutually_exclusive.text

    too_many_single_options = client.put(
        f"/annotator/evaluations/{evaluation['id']}/responses/{comfort['id']}",
        json={
            "version": 0,
            "response": {"selected_options": ["Comfortable", "Unsure"]},
        },
    )
    assert too_many_single_options.status_code == 422


def test_submission_validation_success_idempotency_and_locking(
    client: TestClient, db: Session, create_user
) -> None:
    workspace = setup_evaluation_workspace(client, create_user)
    evaluation = start_evaluation(client, workspace)

    incomplete = client.post(
        f"/annotator/evaluations/{evaluation['id']}/submit",
        json={"version": 0},
    )
    assert incomplete.status_code == 422
    errors = incomplete.json()["detail"]["errors"]
    assert {criterion["id"] for criterion in workspace["criteria"][:4]} <= set(errors)

    saved = client.put(
        f"/annotator/evaluations/{evaluation['id']}/responses",
        json=complete_response_payload(workspace, 0),
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["version"] == 1
    submitted = client.post(
        f"/annotator/evaluations/{evaluation['id']}/submit",
        json={"version": 1},
    )
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["status"] == "submitted"
    assert submitted.json()["version"] == 2
    assert submitted.json()["submitted_at"]

    duplicate = client.post(
        f"/annotator/evaluations/{evaluation['id']}/submit",
        json={"version": 1},
    )
    assert duplicate.status_code == 200
    assert duplicate.json()["status"] == "submitted"
    assert duplicate.json()["version"] == 2

    accuracy = workspace["criteria"][0]
    locked_edit = client.put(
        f"/annotator/evaluations/{evaluation['id']}/responses/{accuracy['id']}",
        json={"version": 2, "response": {"numeric_value": 1}},
    )
    assert locked_edit.status_code == 409
    locked_reset = client.post(
        f"/annotator/evaluations/{evaluation['id']}/reset",
        json={"version": 2},
    )
    assert locked_reset.status_code == 409
    assert db.get(Task, uuid.UUID(workspace["task"]["id"])).status is TaskStatus.COMPLETED
    assert (
        db.get(TaskAssignment, uuid.UUID(workspace["assignment"]["id"])).status
        is AssignmentStatus.SUBMITTED
    )
    event_types = set(db.scalars(select(AuditLog.event_type)))
    assert {"submission_validation_failed", "evaluation_submitted"} <= event_types


def test_rejection_validation_bypass_and_locking(
    client: TestClient, db: Session, create_user
) -> None:
    workspace = setup_evaluation_workspace(client, create_user)
    evaluation = start_evaluation(client, workspace)

    invalid = client.post(
        f"/annotator/evaluations/{evaluation['id']}/reject",
        json={"version": 0, "rejection_reason": "not_configured"},
    )
    assert invalid.status_code == 422
    missing_comment = client.post(
        f"/annotator/evaluations/{evaluation['id']}/reject",
        json={"version": 0, "rejection_reason": "missing_media"},
    )
    assert missing_comment.status_code == 422

    rejected = client.post(
        f"/annotator/evaluations/{evaluation['id']}/reject",
        json={
            "version": 0,
            "rejection_reason": "missing_media",
            "additional_comment": "The candidate image did not load.",
        },
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["status"] == "rejected"
    assert rejected.json()["rejection"]["rejection_reason"] == "missing_media"
    assert rejected.json()["responses"] == []
    assert (
        client.post(
            f"/annotator/evaluations/{evaluation['id']}/reset",
            json={"version": 1},
        ).status_code
        == 409
    )
    assert (
        client.put(
            f"/annotator/evaluations/{evaluation['id']}/responses",
            json=complete_response_payload(workspace, 1),
        ).status_code
        == 409
    )
    rejection = db.scalar(
        select(EvaluationRejection).where(
            EvaluationRejection.evaluation_session_id == uuid.UUID(evaluation["id"])
        )
    )
    assert rejection and rejection.additional_comment == "The candidate image did not load."
    assert db.scalar(select(AuditLog).where(AuditLog.event_type == "evaluation_rejected"))


def test_first_submission_keeps_task_active_until_second_annotator_finishes(
    client: TestClient, db: Session, create_user
) -> None:
    workspace = setup_evaluation_workspace(client, create_user)
    second_assignment = create_assignment_for_task(client, workspace, workspace["other"].id)

    first_evaluation = start_evaluation(client, workspace)
    save_and_submit(client, workspace, first_evaluation)
    task_id = uuid.UUID(workspace["task"]["id"])
    assert db.get(Task, task_id).status is TaskStatus.ASSIGNED

    client.cookies.clear()
    login(client, workspace["other"].email)
    second_started = client.post(f"/annotator/assignments/{second_assignment['id']}/evaluation")
    assert second_started.status_code == 200, second_started.text
    assert db.get(Task, task_id).status is TaskStatus.IN_PROGRESS

    save_and_submit(client, workspace, second_started.json())
    assert db.get(Task, task_id).status is TaskStatus.COMPLETED


def test_first_rejection_keeps_task_in_progress_while_another_assignment_is_active(
    client: TestClient, db: Session, create_user
) -> None:
    workspace = setup_evaluation_workspace(client, create_user)
    second_assignment = create_assignment_for_task(client, workspace, workspace["other"].id)

    client.cookies.clear()
    login(client, workspace["other"].email)
    second_started = client.post(f"/annotator/assignments/{second_assignment['id']}/evaluation")
    assert second_started.status_code == 200, second_started.text

    first_evaluation = start_evaluation(client, workspace)
    rejected = client.post(
        f"/annotator/evaluations/{first_evaluation['id']}/reject",
        json={"version": 0, "rejection_reason": "wrong_language"},
    )
    assert rejected.status_code == 200, rejected.text
    task_id = uuid.UUID(workspace["task"]["id"])
    assert db.get(Task, task_id).status is TaskStatus.IN_PROGRESS

    client.cookies.clear()
    login(client, workspace["other"].email)
    second_rejected = client.post(
        f"/annotator/evaluations/{second_started.json()['id']}/reject",
        json={"version": 0, "rejection_reason": "wrong_language"},
    )
    assert second_rejected.status_code == 200, second_rejected.text
    assert db.get(Task, task_id).status is TaskStatus.COMPLETED


def test_mixed_terminal_assignments_complete_task_and_cancelled_task_is_preserved(
    client: TestClient, db: Session, create_user
) -> None:
    workspace = setup_evaluation_workspace(client, create_user)
    third = create_user(email="third-worker@example.com", username="third-worker")
    fourth = create_user(email="fourth-worker@example.com", username="fourth-worker")
    for user in (third, fourth):
        response = client.post(
            f"/admin/organizations/{workspace['organization']['id']}/members",
            json={"user_id": str(user.id), "membership_role": "annotator"},
        )
        assert response.status_code == 201, response.text
        project_member = client.post(
            f"/admin/projects/{workspace['project']['id']}/members",
            json={"user_id": str(user.id), "project_role": "annotator"},
        )
        assert project_member.status_code == 201, project_member.text
    second_assignment = create_assignment_for_task(client, workspace, workspace["other"].id)
    cancelled_assignment = create_assignment_for_task(client, workspace, third.id)
    _expired_assignment = create_assignment_for_task(
        client,
        workspace,
        fourth.id,
        expires_at=datetime.now(UTC) - timedelta(minutes=5),
    )

    first_evaluation = start_evaluation(client, workspace)
    save_and_submit(client, workspace, first_evaluation)

    client.cookies.clear()
    login(client, workspace["other"].email)
    second_evaluation = client.post(f"/annotator/assignments/{second_assignment['id']}/evaluation")
    assert second_evaluation.status_code == 200, second_evaluation.text
    second_rejected = client.post(
        f"/annotator/evaluations/{second_evaluation.json()['id']}/reject",
        json={"version": 0, "rejection_reason": "wrong_language"},
    )
    assert second_rejected.status_code == 200, second_rejected.text

    client.cookies.clear()
    login(client, workspace["admin"].email)
    cancelled = client.post(f"/admin/assignments/{cancelled_assignment['id']}/cancel")
    assert cancelled.status_code == 200, cancelled.text

    client.cookies.clear()
    login(client, fourth.email)
    assert client.get("/annotator/assignments").status_code == 200

    task_id = uuid.UUID(workspace["task"]["id"])
    assignment_statuses = set(
        db.scalars(select(TaskAssignment.status).where(TaskAssignment.task_id == task_id))
    )
    assert assignment_statuses == {
        AssignmentStatus.SUBMITTED,
        AssignmentStatus.CANCELLED,
        AssignmentStatus.EXPIRED,
    }
    evaluation_statuses = set(
        db.scalars(select(EvaluationSession.status).where(EvaluationSession.task_id == task_id))
    )
    assert evaluation_statuses == {EvaluationStatus.SUBMITTED, EvaluationStatus.REJECTED}
    assert db.get(Task, task_id).status is TaskStatus.COMPLETED

    task = db.get(Task, task_id)
    task.status = TaskStatus.CANCELLED
    db.flush()
    recalculate_task_status(db, task_id)
    assert task.status is TaskStatus.CANCELLED


def test_annotator_ownership_and_cross_organization_admin_access(
    client: TestClient, create_user
) -> None:
    workspace = setup_evaluation_workspace(client, create_user)
    evaluation = start_evaluation(client, workspace)

    client.cookies.clear()
    login(client, workspace["other"].email)
    assert (
        client.post(
            f"/annotator/assignments/{workspace['assignment']['id']}/evaluation"
        ).status_code
        == 404
    )
    assert client.get(f"/annotator/evaluations/{evaluation['id']}/responses").status_code == 405
    assert (
        client.post(
            f"/annotator/evaluations/{evaluation['id']}/reset", json={"version": 0}
        ).status_code
        == 404
    )

    other_admin = create_user(
        email="other-admin@example.com",
        username="other-admin",
        role=UserRole.ADMIN,
    )
    client.cookies.clear()
    login(client, other_admin.email)
    other_org = client.post(
        "/admin/organizations",
        json={"name": "Other Organization", "slug": "other-organization"},
    )
    assert other_org.status_code == 201
    assert client.get(f"/admin/evaluations/{evaluation['id']}").status_code == 404
    assert (
        client.get(f"/admin/projects/{workspace['project']['id']}/evaluations").status_code == 404
    )


def test_task_navigation_respects_owned_filtered_queue(client: TestClient, create_user) -> None:
    workspace = setup_evaluation_workspace(client, create_user)
    second = client.post(
        f"/admin/projects/{workspace['project']['id']}/tasks",
        json={
            "external_id": "evaluation-002",
            "task_type": "text",
            "source_payload": {"text": "Second"},
            "priority": 10,
        },
    ).json()
    third = client.post(
        f"/admin/projects/{workspace['project']['id']}/tasks",
        json={
            "external_id": "evaluation-003",
            "task_type": "text",
            "source_payload": {"text": "Third"},
            "priority": 1,
        },
    ).json()
    second_assignment = client.post(
        f"/admin/tasks/{second['id']}/assignments",
        json={"annotator_id": str(workspace["annotator"].id)},
    ).json()
    third_assignment = client.post(
        f"/admin/tasks/{third['id']}/assignments",
        json={"annotator_id": str(workspace["annotator"].id)},
    ).json()

    client.cookies.clear()
    login(client, workspace["annotator"].email)
    navigation = client.get(
        f"/annotator/assignments/{workspace['assignment']['id']}/navigation",
        params={"project_id": workspace["project"]["id"], "status": "assigned"},
    )
    assert navigation.status_code == 200, navigation.text
    assert navigation.json() == {
        "previous_assignment_id": second_assignment["id"],
        "next_assignment_id": third_assignment["id"],
        "current_position": 2,
        "total_assignments": 3,
    }


def test_navigation_expires_overdue_previous_and_next_before_positioning(
    client: TestClient, db: Session, create_user
) -> None:
    workspace = setup_evaluation_workspace(client, create_user)
    annotator_id = workspace["annotator"].id
    _, high_active = create_task_assignment(
        client,
        workspace,
        external_id="navigation-high-active",
        priority=20,
        annotator_id=annotator_id,
    )
    previous_task, expired_previous = create_task_assignment(
        client,
        workspace,
        external_id="navigation-expired-previous",
        priority=10,
        annotator_id=annotator_id,
        expires_at=datetime.now(UTC) - timedelta(minutes=10),
    )
    next_task, expired_next = create_task_assignment(
        client,
        workspace,
        external_id="navigation-expired-next",
        priority=1,
        annotator_id=annotator_id,
        expires_at=datetime.now(UTC) - timedelta(minutes=5),
    )
    _, low_active = create_task_assignment(
        client,
        workspace,
        external_id="navigation-low-active",
        priority=0,
        annotator_id=annotator_id,
    )

    client.cookies.clear()
    login(client, workspace["annotator"].email)
    navigation = client.get(
        f"/annotator/assignments/{workspace['assignment']['id']}/navigation",
        params={"project_id": workspace["project"]["id"]},
    )
    assert navigation.status_code == 200, navigation.text
    assert navigation.json() == {
        "previous_assignment_id": high_active["id"],
        "next_assignment_id": low_active["id"],
        "current_position": 2,
        "total_assignments": 3,
    }
    for assignment in (expired_previous, expired_next):
        assert (
            db.get(TaskAssignment, uuid.UUID(assignment["id"])).status is AssignmentStatus.EXPIRED
        )
    for task in (previous_task, next_task):
        assert db.get(Task, uuid.UUID(task["id"])).status is TaskStatus.PENDING


def test_navigation_defaults_exclude_cancelled_and_expired_but_filters_can_include_them(
    client: TestClient, db: Session, create_user
) -> None:
    workspace = setup_evaluation_workspace(client, create_user)
    annotator_id = workspace["annotator"].id
    _, cancelled_assignment = create_task_assignment(
        client,
        workspace,
        external_id="navigation-cancelled",
        priority=10,
        annotator_id=annotator_id,
    )
    _, expired_assignment = create_task_assignment(
        client,
        workspace,
        external_id="navigation-expired",
        priority=1,
        annotator_id=annotator_id,
        expires_at=datetime.now(UTC) - timedelta(minutes=5),
    )
    _, submitted_assignment = create_task_assignment(
        client,
        workspace,
        external_id="navigation-submitted",
        priority=0,
        annotator_id=annotator_id,
    )
    cancelled = client.post(f"/admin/assignments/{cancelled_assignment['id']}/cancel")
    assert cancelled.status_code == 200, cancelled.text
    stored_submitted = db.get(TaskAssignment, uuid.UUID(submitted_assignment["id"]))
    stored_submitted.status = AssignmentStatus.SUBMITTED
    db.commit()

    client.cookies.clear()
    login(client, workspace["annotator"].email)
    default_navigation = client.get(
        f"/annotator/assignments/{workspace['assignment']['id']}/navigation",
        params={"project_id": workspace["project"]["id"]},
    )
    assert default_navigation.status_code == 200, default_navigation.text
    assert default_navigation.json() == {
        "previous_assignment_id": None,
        "next_assignment_id": submitted_assignment["id"],
        "current_position": 1,
        "total_assignments": 2,
    }

    assigned_only = client.get(
        f"/annotator/assignments/{workspace['assignment']['id']}/navigation",
        params={"project_id": workspace["project"]["id"], "status": "assigned"},
    )
    assert assigned_only.status_code == 200, assigned_only.text
    assert assigned_only.json()["total_assignments"] == 1

    for assignment, status_value in (
        (cancelled_assignment, "cancelled"),
        (expired_assignment, "expired"),
    ):
        explicitly_filtered = client.get(
            f"/annotator/assignments/{assignment['id']}/navigation",
            params={"project_id": workspace["project"]["id"], "status": status_value},
        )
        assert explicitly_filtered.status_code == 200, explicitly_filtered.text
        assert explicitly_filtered.json()["current_position"] == 1
        assert explicitly_filtered.json()["total_assignments"] == 1

    mismatched_filter = client.get(
        f"/annotator/assignments/{workspace['assignment']['id']}/navigation",
        params={"project_id": workspace["project"]["id"], "status": "submitted"},
    )
    assert mismatched_filter.status_code == 404


def test_admin_read_only_evaluation_list_and_detail(
    client: TestClient, db: Session, create_user
) -> None:
    workspace = setup_evaluation_workspace(client, create_user)
    evaluation = start_evaluation(client, workspace)
    saved = client.put(
        f"/annotator/evaluations/{evaluation['id']}/responses",
        json=complete_response_payload(workspace, 0),
    )
    assert saved.status_code == 200
    assert (
        client.post(
            f"/annotator/evaluations/{evaluation['id']}/submit",
            json={"version": 1},
        ).status_code
        == 200
    )
    db.add(
        AuditLog(
            user_id=workspace["annotator"].id,
            event_type="evaluation_unrelated",
            success=True,
            details={"evaluation_id": str(uuid.uuid4())},
        )
    )
    db.commit()

    client.cookies.clear()
    login(client, workspace["admin"].email)
    listed = client.get(
        f"/admin/projects/{workspace['project']['id']}/evaluations",
        params={"status": "submitted", "outcome": "submitted"},
    )
    assert listed.status_code == 200, listed.text
    assert listed.json()["total"] == 1
    listed_item = listed.json()["items"][0]
    assert listed_item["task_external_id"] == "evaluation-001"
    assert listed_item["task_type"] == "multimodal"
    assert listed_item["batch_id"] is None
    assert listed_item["batch_name"] is None
    assert listed_item["annotator_display_name"] == workspace["annotator"].display_name
    detail = client.get(f"/admin/evaluations/{evaluation['id']}")
    assert detail.status_code == 200, detail.text
    assert detail.json()["status"] == "submitted"
    assert len(detail.json()["responses"]) == 5
    assert detail.json()["project_name"] == "Universal Evaluation"
    assert detail.json()["annotator_display_name"] == workspace["annotator"].display_name
    assert detail.json()["annotator_username"] == workspace["annotator"].username
    assert all(event["actor_display_name"] for event in detail.json()["audit_events"])
    assert any(
        event["event_type"] == "evaluation_submitted" for event in detail.json()["audit_events"]
    )
    assert all(
        event["event_type"] != "evaluation_unrelated" for event in detail.json()["audit_events"]
    )


def test_non_https_media_payloads_are_rejected(client: TestClient, create_user) -> None:
    workspace = setup_evaluation_workspace(client, create_user)
    for index, media_url in enumerate(
        (
            "javascript:alert(1)",
            "http://media.example.test/video.mp4",
            "s3://private-bucket/video.mp4",
            "gs://private-bucket/video.mp4",
            "storage://project/object-id",
        )
    ):
        invalid = client.post(
            f"/admin/projects/{workspace['project']['id']}/tasks",
            json={
                "external_id": f"invalid-media-{index}",
                "task_type": "video",
                "source_payload": {
                    "media": {
                        "layout": "single",
                        "items": [
                            {
                                "id": "video",
                                "label": "Invalid video",
                                "media_type": "video",
                                "url": media_url,
                            }
                        ],
                    }
                },
            },
        )
        assert invalid.status_code == 422
        assert "Media URL must use HTTPS" in invalid.text


def test_https_media_payload_is_accepted_without_embedded_credentials(
    client: TestClient, create_user
) -> None:
    workspace = setup_evaluation_workspace(client, create_user)
    accepted = client.post(
        f"/admin/projects/{workspace['project']['id']}/tasks",
        json={
            "external_id": "https-media",
            "task_type": "video",
            "source_payload": {
                "media": {
                    "layout": "single",
                    "items": [
                        {
                            "id": "video",
                            "label": "Renderable video",
                            "media_type": "video",
                            "url": "https://media.example.test/video.mp4",
                        }
                    ],
                }
            },
        },
    )
    assert accepted.status_code == 201, accepted.text

    credentials = client.post(
        f"/admin/projects/{workspace['project']['id']}/tasks",
        json={
            "external_id": "credential-media",
            "task_type": "image",
            "source_payload": {
                "media": {
                    "layout": "single",
                    "items": [
                        {
                            "id": "image",
                            "label": "Credential URL",
                            "media_type": "image",
                            "url": "https://user:password@media.example.test/image.png",
                        }
                    ],
                }
            },
        },
    )
    assert credentials.status_code == 422
    assert "must not include credentials" in credentials.text


def test_evaluation_lifecycle_uses_terminal_outcomes_instead_of_locked_state() -> None:
    assert [status.value for status in EvaluationStatus] == [
        "draft",
        "in_progress",
        "submitted",
        "rejected",
    ]


def test_evaluation_database_context_constraints(
    client: TestClient, db: Session, create_user
) -> None:
    workspace = setup_evaluation_workspace(client, create_user)
    evaluation = start_evaluation(client, workspace)
    stored = db.get(EvaluationSession, uuid.UUID(evaluation["id"]))
    assert stored is not None
    stored.project_id = uuid.uuid4()
    try:
        db.flush()
    except Exception as exc:
        assert "FOREIGN KEY" in str(exc).upper()
        db.rollback()
    else:
        raise AssertionError("Evaluation context mismatch was accepted by the database")

    stored = db.get(EvaluationSession, uuid.UUID(evaluation["id"]))
    assert stored is not None and stored.status is EvaluationStatus.IN_PROGRESS
