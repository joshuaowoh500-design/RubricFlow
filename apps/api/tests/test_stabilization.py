import uuid
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from rubricflow_api.assignment_services import recalculate_task_status
from rubricflow_api.domain_models import (
    AssignmentStatus,
    CriterionType,
    Rubric,
    RubricCriterion,
    RubricStatus,
    Task,
    TaskAssignment,
    TaskStatus,
)
from rubricflow_api.models import AuditLog, UserRole


def login(client: TestClient, email: str) -> None:
    response = client.post(
        "/auth/login",
        json={"email": email, "password": "CorrectHorseBattery1!"},
    )
    assert response.status_code == 200, response.text


def admin_project(client: TestClient, create_user, *, suffix: str = "primary") -> dict:
    admin = create_user(
        email=f"{suffix}-admin@example.com",
        username=f"{suffix}-admin",
        role=UserRole.ADMIN,
    )
    login(client, admin.email)
    organization = client.post(
        "/admin/organizations",
        json={"name": f"{suffix.title()} Organization", "slug": f"{suffix}-organization"},
    )
    assert organization.status_code == 201, organization.text
    project = client.post(
        f"/admin/organizations/{organization.json()['id']}/projects",
        json={
            "name": f"{suffix.title()} Evaluation",
            "slug": f"{suffix}-evaluation",
            "project_type": "text_evaluation",
        },
    )
    assert project.status_code == 201, project.text
    return {"admin": admin, "organization": organization.json(), "project": project.json()}


def create_rubric(
    client: TestClient,
    project_id: str,
    *,
    version: int = 1,
    name: str = "Quality rubric",
    with_criterion: bool = True,
) -> tuple[dict, dict | None]:
    response = client.post(
        f"/admin/projects/{project_id}/rubrics",
        json={
            "name": name,
            "version": version,
            "instructions": {
                "title": "Evaluation guidance",
                "formatted_text": "Judge the response.",
                "rejection_reasons": [
                    {
                        "value": "invalid_task",
                        "label": "Invalid task",
                        "comment_required": False,
                    }
                ],
            },
        },
    )
    assert response.status_code == 201, response.text
    rubric = response.json()
    if not with_criterion:
        return rubric, None
    criterion = client.post(
        f"/admin/projects/{project_id}/rubrics/{rubric['id']}/criteria",
        json={
            "name": "Rationale",
            "display_order": 0,
            "criterion_type": "text",
            "is_required": True,
            "configuration": {"is_final_rationale": True, "max_length": 2000},
        },
    )
    assert criterion.status_code == 201, criterion.text
    return rubric, criterion.json()


def publish(client: TestClient, rubric_id: str) -> dict:
    response = client.post(f"/admin/rubrics/{rubric_id}/publish")
    assert response.status_code == 200, response.text
    return response.json()


def add_annotator(client: TestClient, create_user, organization_id: str, *, suffix: str):
    annotator = create_user(
        email=f"{suffix}-annotator@example.com",
        username=f"{suffix}-annotator",
    )
    response = client.post(
        f"/admin/organizations/{organization_id}/members",
        json={"user_id": str(annotator.id), "membership_role": "annotator"},
    )
    assert response.status_code == 201, response.text
    return annotator


def create_task_assignment(
    client: TestClient,
    project_id: str,
    annotator_id: uuid.UUID,
    *,
    external_id: str = "task-1",
) -> tuple[dict, dict]:
    task_response = client.post(
        f"/admin/projects/{project_id}/tasks",
        json={
            "external_id": external_id,
            "task_type": "text",
            "source_payload": {"prompt": "Evaluate this"},
        },
    )
    assert task_response.status_code == 201, task_response.text
    assignment_response = client.post(
        f"/admin/tasks/{task_response.json()['id']}/assignments",
        json={"annotator_id": str(annotator_id)},
    )
    assert assignment_response.status_code == 201, assignment_response.text
    return task_response.json(), assignment_response.json()


def add_assignment(client: TestClient, task_id: str, annotator_id: uuid.UUID) -> dict:
    response = client.post(
        f"/admin/tasks/{task_id}/assignments",
        json={"annotator_id": str(annotator_id)},
    )
    assert response.status_code == 201, response.text
    return response.json()


def submit_assignment(
    client: TestClient,
    *,
    annotator_email: str,
    assignment_id: str,
    criterion_id: str,
) -> dict:
    client.cookies.clear()
    login(client, annotator_email)
    started = client.post(f"/annotator/assignments/{assignment_id}/evaluation")
    assert started.status_code == 200, started.text
    saved = client.put(
        f"/annotator/evaluations/{started.json()['id']}/responses",
        json={
            "version": started.json()["version"],
            "responses": [{"criterion_id": criterion_id, "text_value": "A complete rationale."}],
        },
    )
    assert saved.status_code == 200, saved.text
    submitted = client.post(
        f"/annotator/evaluations/{started.json()['id']}/submit",
        json={"version": saved.json()["version"]},
    )
    assert submitted.status_code == 200, submitted.text
    return submitted.json()


def reject_assignment(client: TestClient, *, annotator_email: str, assignment_id: str) -> dict:
    client.cookies.clear()
    login(client, annotator_email)
    started = client.post(f"/annotator/assignments/{assignment_id}/evaluation")
    assert started.status_code == 200, started.text
    rejected = client.post(
        f"/annotator/evaluations/{started.json()['id']}/reject",
        json={"version": started.json()["version"], "rejection_reason": "invalid_task"},
    )
    assert rejected.status_code == 200, rejected.text
    return rejected.json()


def update_settings(client: TestClient, project_id: str, **overrides) -> dict:
    payload = {
        "required_annotations_per_task": 1,
        "review_required": True,
        "completion_policy": "all_assigned",
        "rejected_evaluations_count_as_valid": False,
        **overrides,
    }
    response = client.patch(f"/admin/projects/{project_id}/settings", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def test_new_rubric_defaults_to_draft_and_draft_can_be_edited(client, create_user) -> None:
    workspace = admin_project(client, create_user)
    rubric, _ = create_rubric(client, workspace["project"]["id"])
    assert rubric["status"] == "draft"
    updated = client.patch(
        f"/admin/projects/{workspace['project']['id']}/rubrics/{rubric['id']}",
        json={"name": "Edited quality rubric"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["name"] == "Edited quality rubric"


def test_draft_rubric_cannot_start_evaluation(client, create_user) -> None:
    workspace = admin_project(client, create_user)
    create_rubric(client, workspace["project"]["id"])
    annotator = add_annotator(client, create_user, workspace["organization"]["id"], suffix="draft")
    _, assignment = create_task_assignment(client, workspace["project"]["id"], annotator.id)
    client.cookies.clear()
    login(client, annotator.email)
    response = client.post(f"/annotator/assignments/{assignment['id']}/evaluation")
    assert response.status_code == 409
    assert response.json()["detail"] == "Project has no published rubric"


def test_valid_rubric_publishes_and_records_audit_event(client, db, create_user) -> None:
    workspace = admin_project(client, create_user)
    rubric, _ = create_rubric(client, workspace["project"]["id"])
    published = publish(client, rubric["id"])
    assert published["status"] == "published"
    assert db.scalar(select(AuditLog).where(AuditLog.event_type == "rubric_published"))


def test_publish_rejects_rubric_without_criteria_and_audits_failure(
    client, db, create_user
) -> None:
    workspace = admin_project(client, create_user)
    rubric, _ = create_rubric(client, workspace["project"]["id"], with_criterion=False)
    response = client.post(f"/admin/rubrics/{rubric['id']}/publish")
    assert response.status_code == 422
    assert "at least one criterion" in response.text
    failure = db.scalar(select(AuditLog).where(AuditLog.event_type == "rubric_publish_failed"))
    assert failure and failure.success is False


def test_publish_rejects_invalid_criterion_configuration(client, db, create_user) -> None:
    workspace = admin_project(client, create_user)
    rubric, criterion = create_rubric(client, workspace["project"]["id"])
    stored = db.get(RubricCriterion, uuid.UUID(criterion["id"]))
    assert stored is not None
    stored.criterion_type = CriterionType.NUMERIC_SCORE
    db.commit()
    response = client.post(f"/admin/rubrics/{rubric['id']}/publish")
    assert response.status_code == 422
    assert "invalid configuration" in response.text


def test_publish_rejects_more_than_one_final_rationale(client, create_user) -> None:
    workspace = admin_project(client, create_user)
    rubric, _ = create_rubric(client, workspace["project"]["id"])
    second = client.post(
        f"/admin/projects/{workspace['project']['id']}/rubrics/{rubric['id']}/criteria",
        json={
            "name": "Second rationale",
            "display_order": 1,
            "criterion_type": "text",
            "configuration": {"is_final_rationale": True},
        },
    )
    assert second.status_code == 201
    response = client.post(f"/admin/rubrics/{rubric['id']}/publish")
    assert response.status_code == 422
    assert "at most one final rationale" in response.text


def test_published_rubric_and_criteria_are_immutable(client, create_user) -> None:
    workspace = admin_project(client, create_user)
    rubric, criterion = create_rubric(client, workspace["project"]["id"])
    publish(client, rubric["id"])
    updated = client.patch(
        f"/admin/projects/{workspace['project']['id']}/rubrics/{rubric['id']}",
        json={"name": "Not allowed"},
    )
    criterion_update = client.patch(
        f"/admin/projects/{workspace['project']['id']}/rubrics/{rubric['id']}/criteria/{criterion['id']}",
        json={"name": "Not allowed"},
    )
    assert updated.status_code == criterion_update.status_code == 409
    archived = client.post(f"/admin/rubrics/{rubric['id']}/archive")
    assert archived.status_code == 200, archived.text
    assert (
        client.patch(
            f"/admin/projects/{workspace['project']['id']}/rubrics/{rubric['id']}",
            json={"name": "Still not allowed"},
        ).status_code
        == 409
    )
    assert (
        client.delete(
            f"/admin/projects/{workspace['project']['id']}/rubrics/{rubric['id']}/criteria/{criterion['id']}"
        ).status_code
        == 409
    )


def test_create_version_copies_instructions_and_criteria(client, create_user) -> None:
    workspace = admin_project(client, create_user)
    rubric, criterion = create_rubric(client, workspace["project"]["id"])
    publish(client, rubric["id"])
    response = client.post(f"/admin/rubrics/{rubric['id']}/versions")
    assert response.status_code == 201, response.text
    clone = response.json()
    assert clone["version"] == 2
    assert clone["status"] == "draft"
    assert clone["instructions"] == rubric["instructions"]
    criteria = client.get(
        f"/admin/projects/{workspace['project']['id']}/rubrics/{clone['id']}/criteria"
    ).json()
    assert len(criteria) == 1
    assert criteria[0]["name"] == criterion["name"]
    assert criteria[0]["id"] != criterion["id"]
    clone_update = client.patch(
        f"/admin/projects/{workspace['project']['id']}/rubrics/{clone['id']}",
        json={
            "name": "Clone only",
            "instructions": {"title": "Clone instructions"},
        },
    )
    assert clone_update.status_code == 200, clone_update.text
    criterion_update = client.patch(
        f"/admin/projects/{workspace['project']['id']}/rubrics/{clone['id']}/criteria/{criteria[0]['id']}",
        json={"name": "Clone criterion"},
    )
    assert criterion_update.status_code == 200, criterion_update.text
    source = next(
        item
        for item in client.get(f"/admin/projects/{workspace['project']['id']}/rubrics").json()
        if item["id"] == rubric["id"]
    )
    source_criteria = client.get(
        f"/admin/projects/{workspace['project']['id']}/rubrics/{rubric['id']}/criteria"
    ).json()
    assert source["name"] == rubric["name"]
    assert source["instructions"] == rubric["instructions"]
    assert source_criteria[0]["name"] == criterion["name"]


def test_patch_rejects_null_for_required_rubric_and_criterion_fields(client, create_user) -> None:
    workspace = admin_project(client, create_user)
    rubric, criterion = create_rubric(client, workspace["project"]["id"])
    for payload in ({"name": None}, {"instructions": None}):
        response = client.patch(
            f"/admin/projects/{workspace['project']['id']}/rubrics/{rubric['id']}",
            json=payload,
        )
        assert response.status_code == 422, response.text
    for payload in (
        {"name": None},
        {"criterion_type": None},
        {"is_required": None},
        {"configuration": None},
    ):
        response = client.patch(
            f"/admin/projects/{workspace['project']['id']}/rubrics/{rubric['id']}/criteria/{criterion['id']}",
            json=payload,
        )
        assert response.status_code == 422, response.text


def test_archived_rubric_is_not_selected_for_new_evaluation(client, create_user) -> None:
    workspace = admin_project(client, create_user)
    rubric, _ = create_rubric(client, workspace["project"]["id"])
    publish(client, rubric["id"])
    archived = client.post(f"/admin/rubrics/{rubric['id']}/archive")
    assert archived.status_code == 200, archived.text
    assert archived.json()["status"] == "archived"
    annotator = add_annotator(
        client, create_user, workspace["organization"]["id"], suffix="archived"
    )
    _, assignment = create_task_assignment(client, workspace["project"]["id"], annotator.id)
    client.cookies.clear()
    login(client, annotator.email)
    assert client.post(f"/annotator/assignments/{assignment['id']}/evaluation").status_code == 409


def test_only_published_rubric_cannot_be_archived_while_assignments_are_active(
    client, create_user
) -> None:
    workspace = admin_project(client, create_user)
    rubric, _ = create_rubric(client, workspace["project"]["id"])
    publish(client, rubric["id"])
    annotator = add_annotator(client, create_user, workspace["organization"]["id"], suffix="active")
    create_task_assignment(client, workspace["project"]["id"], annotator.id)
    blocked = client.post(f"/admin/rubrics/{rubric['id']}/archive")
    assert blocked.status_code == 409
    clone = client.post(f"/admin/rubrics/{rubric['id']}/versions").json()
    publish(client, clone["id"])
    assert client.post(f"/admin/rubrics/{rubric['id']}/archive").status_code == 200


def test_latest_published_rubric_is_snapshotted_and_snapshot_stays_stable(
    client, db, create_user
) -> None:
    workspace = admin_project(client, create_user)
    first, _ = create_rubric(client, workspace["project"]["id"])
    publish(client, first["id"])
    second = client.post(f"/admin/rubrics/{first['id']}/versions").json()
    updated = client.patch(
        f"/admin/projects/{workspace['project']['id']}/rubrics/{second['id']}",
        json={"name": "Latest rubric"},
    )
    assert updated.status_code == 200
    publish(client, second["id"])
    annotator = add_annotator(client, create_user, workspace["organization"]["id"], suffix="latest")
    _, assignment = create_task_assignment(client, workspace["project"]["id"], annotator.id)
    client.cookies.clear()
    login(client, annotator.email)
    started = client.post(f"/annotator/assignments/{assignment['id']}/evaluation")
    assert started.status_code == 200, started.text
    assert started.json()["rubric_id"] == second["id"]
    assert started.json()["rubric_version"] == 2
    stored = db.get(Rubric, uuid.UUID(second["id"]))
    assert stored is not None
    stored.name = "Changed outside the API"
    db.commit()
    resumed = client.post(f"/annotator/assignments/{assignment['id']}/evaluation")
    assert resumed.json()["rubric"]["name"] == "Latest rubric"


def test_all_assigned_policy_waits_for_every_annotator_then_awaits_review(
    client, db, create_user
) -> None:
    workspace = admin_project(client, create_user)
    rubric, criterion = create_rubric(client, workspace["project"]["id"])
    publish(client, rubric["id"])
    first = add_annotator(client, create_user, workspace["organization"]["id"], suffix="all-first")
    second = add_annotator(
        client, create_user, workspace["organization"]["id"], suffix="all-second"
    )
    task, first_assignment = create_task_assignment(client, workspace["project"]["id"], first.id)
    second_assignment = add_assignment(client, task["id"], second.id)
    submit_assignment(
        client,
        annotator_email=first.email,
        assignment_id=first_assignment["id"],
        criterion_id=criterion["id"],
    )
    assert db.get(Task, uuid.UUID(task["id"])).status is TaskStatus.ASSIGNED
    submit_assignment(
        client,
        annotator_email=second.email,
        assignment_id=second_assignment["id"],
        criterion_id=criterion["id"],
    )
    assert db.get(Task, uuid.UUID(task["id"])).status is TaskStatus.AWAITING_REVIEW


def test_minimum_required_policy_can_complete_with_other_assignments_active(
    client, db, create_user
) -> None:
    workspace = admin_project(client, create_user)
    rubric, criterion = create_rubric(client, workspace["project"]["id"])
    publish(client, rubric["id"])
    update_settings(
        client,
        workspace["project"]["id"],
        completion_policy="minimum_required",
        review_required=False,
    )
    first = add_annotator(
        client, create_user, workspace["organization"]["id"], suffix="minimum-first"
    )
    second = add_annotator(
        client, create_user, workspace["organization"]["id"], suffix="minimum-second"
    )
    task, first_assignment = create_task_assignment(client, workspace["project"]["id"], first.id)
    second_assignment = add_assignment(client, task["id"], second.id)
    submit_assignment(
        client,
        annotator_email=first.email,
        assignment_id=first_assignment["id"],
        criterion_id=criterion["id"],
    )
    assert db.get(Task, uuid.UUID(task["id"])).status is TaskStatus.COMPLETED
    assert (
        db.get(TaskAssignment, uuid.UUID(second_assignment["id"])).status
        is AssignmentStatus.ASSIGNED
    )


def test_first_valid_submission_policy_advances_to_review(client, db, create_user) -> None:
    workspace = admin_project(client, create_user)
    rubric, criterion = create_rubric(client, workspace["project"]["id"])
    publish(client, rubric["id"])
    update_settings(
        client,
        workspace["project"]["id"],
        completion_policy="first_valid_submission",
    )
    annotator = add_annotator(
        client, create_user, workspace["organization"]["id"], suffix="first-valid"
    )
    task, assignment = create_task_assignment(client, workspace["project"]["id"], annotator.id)
    submit_assignment(
        client,
        annotator_email=annotator.email,
        assignment_id=assignment["id"],
        criterion_id=criterion["id"],
    )
    assert db.get(Task, uuid.UUID(task["id"])).status is TaskStatus.AWAITING_REVIEW


def test_rejection_is_not_valid_by_default_but_project_can_explicitly_allow_it(
    client, db, create_user
) -> None:
    workspace = admin_project(client, create_user)
    rubric, _ = create_rubric(client, workspace["project"]["id"])
    publish(client, rubric["id"])
    update_settings(
        client,
        workspace["project"]["id"],
        completion_policy="first_valid_submission",
    )
    annotator = add_annotator(
        client, create_user, workspace["organization"]["id"], suffix="rejected"
    )
    task, assignment = create_task_assignment(client, workspace["project"]["id"], annotator.id)
    reject_assignment(
        client,
        annotator_email=annotator.email,
        assignment_id=assignment["id"],
    )
    stored_task = db.get(Task, uuid.UUID(task["id"]))
    assert stored_task.status is TaskStatus.PENDING
    client.cookies.clear()
    login(client, workspace["admin"].email)
    update_settings(
        client,
        workspace["project"]["id"],
        completion_policy="first_valid_submission",
        rejected_evaluations_count_as_valid=True,
    )
    assert stored_task.status is TaskStatus.AWAITING_REVIEW


def test_returned_assignment_design_reopens_awaiting_review_task(client, db, create_user) -> None:
    workspace = admin_project(client, create_user)
    rubric, criterion = create_rubric(client, workspace["project"]["id"])
    publish(client, rubric["id"])
    annotator = add_annotator(
        client, create_user, workspace["organization"]["id"], suffix="returned"
    )
    task, assignment = create_task_assignment(client, workspace["project"]["id"], annotator.id)
    submit_assignment(
        client,
        annotator_email=annotator.email,
        assignment_id=assignment["id"],
        criterion_id=criterion["id"],
    )
    stored_task = db.get(Task, uuid.UUID(task["id"]))
    stored_assignment = db.get(TaskAssignment, uuid.UUID(assignment["id"]))
    assert stored_task.status is TaskStatus.AWAITING_REVIEW
    stored_assignment.status = AssignmentStatus.RETURNED
    db.flush()
    recalculate_task_status(db, stored_task.id)
    assert stored_task.status is TaskStatus.ASSIGNED


def test_cancelled_task_is_never_reopened(client, db, create_user) -> None:
    workspace = admin_project(client, create_user)
    annotator = add_annotator(
        client, create_user, workspace["organization"]["id"], suffix="cancelled"
    )
    task, _ = create_task_assignment(client, workspace["project"]["id"], annotator.id)
    stored = db.get(Task, uuid.UUID(task["id"]))
    stored.status = TaskStatus.CANCELLED
    db.flush()
    recalculate_task_status(db, stored.id)
    assert stored.status is TaskStatus.CANCELLED


def test_project_settings_require_positive_annotation_count(client, create_user) -> None:
    workspace = admin_project(client, create_user)
    response = client.patch(
        f"/admin/projects/{workspace['project']['id']}/settings",
        json={
            "required_annotations_per_task": 0,
            "review_required": True,
            "completion_policy": "minimum_required",
            "rejected_evaluations_count_as_valid": False,
        },
    )
    assert response.status_code == 422


def test_project_settings_require_the_complete_setting_group(client, create_user) -> None:
    workspace = admin_project(client, create_user)
    response = client.patch(
        f"/admin/projects/{workspace['project']['id']}/settings",
        json={
            "required_annotations_per_task": 1,
            "review_required": True,
            "completion_policy": "all_assigned",
        },
    )
    assert response.status_code == 422


def test_overdue_in_progress_assignment_cannot_submit_or_resume(client, db, create_user) -> None:
    workspace = admin_project(client, create_user)
    rubric, criterion = create_rubric(client, workspace["project"]["id"])
    publish(client, rubric["id"])
    annotator = add_annotator(
        client, create_user, workspace["organization"]["id"], suffix="overdue-active"
    )
    task, assignment = create_task_assignment(client, workspace["project"]["id"], annotator.id)
    client.cookies.clear()
    login(client, annotator.email)
    started = client.post(f"/annotator/assignments/{assignment['id']}/evaluation")
    assert started.status_code == 200, started.text
    saved = client.put(
        f"/annotator/evaluations/{started.json()['id']}/responses",
        json={
            "version": started.json()["version"],
            "responses": [
                {"criterion_id": criterion["id"], "text_value": "Complete before expiry."}
            ],
        },
    )
    assert saved.status_code == 200, saved.text
    stored_assignment = db.get(TaskAssignment, uuid.UUID(assignment["id"]))
    assert stored_assignment is not None
    stored_assignment.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    db.commit()

    submitted = client.post(
        f"/annotator/evaluations/{started.json()['id']}/submit",
        json={"version": saved.json()["version"]},
    )
    assert submitted.status_code == 409, submitted.text
    assert client.post(f"/annotator/assignments/{assignment['id']}/evaluation").status_code == 409
    assert stored_assignment.status is AssignmentStatus.EXPIRED
    assert db.get(Task, uuid.UUID(task["id"])).status is TaskStatus.PENDING


def test_cross_organization_admin_cannot_publish_or_version_rubric(client, create_user) -> None:
    first = admin_project(client, create_user, suffix="first")
    rubric, _ = create_rubric(client, first["project"]["id"])
    client.cookies.clear()
    admin_project(client, create_user, suffix="second")
    assert client.post(f"/admin/rubrics/{rubric['id']}/publish").status_code == 404
    assert client.post(f"/admin/rubrics/{rubric['id']}/versions").status_code == 404


def test_rubric_lifecycle_enum_values_are_stable() -> None:
    assert [status.value for status in RubricStatus] == ["draft", "published", "archived"]
