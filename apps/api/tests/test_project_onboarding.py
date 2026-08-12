from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from rubricflow_api.models import AuditLog, UserRole


def login(client: TestClient, email: str) -> None:
    response = client.post(
        "/auth/login",
        json={"email": email, "password": "CorrectHorseBattery1!"},
    )
    assert response.status_code == 200, response.text


def create_workspace(client: TestClient, create_user, *, suffix: str = "onboarding") -> dict:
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
            "name": f"{suffix.title()} Project",
            "slug": f"{suffix}-project",
            "project_type": "text_evaluation",
        },
    )
    assert project.status_code == 201, project.text
    return {
        "admin": admin,
        "organization": organization.json(),
        "project": project.json(),
    }


def add_project_worker(
    client: TestClient,
    create_user,
    workspace: dict,
    *,
    role: str,
    suffix: str,
):
    user = create_user(
        email=f"{suffix}@example.com",
        username=suffix,
        role=UserRole(role),
    )
    organization_membership = client.post(
        f"/admin/organizations/{workspace['organization']['id']}/members",
        json={"user_id": str(user.id), "membership_role": role},
    )
    assert organization_membership.status_code == 201, organization_membership.text
    project_membership = client.post(
        f"/admin/projects/{workspace['project']['id']}/members",
        json={"user_id": str(user.id), "project_role": role},
    )
    assert project_membership.status_code == 201, project_membership.text
    return user


def publish_rubric(client: TestClient, project_id: str) -> dict:
    rubric = client.post(
        f"/admin/projects/{project_id}/rubrics",
        json={"name": "Production rubric", "version": 1},
    )
    assert rubric.status_code == 201, rubric.text
    criterion = client.post(
        f"/admin/projects/{project_id}/rubrics/{rubric.json()['id']}/criteria",
        json={
            "name": "Quality rationale",
            "display_order": 0,
            "criterion_type": "text",
            "is_required": True,
        },
    )
    assert criterion.status_code == 201, criterion.text
    published = client.post(f"/admin/rubrics/{rubric.json()['id']}/publish")
    assert published.status_code == 200, published.text
    return published.json()


def create_task(client: TestClient, project_id: str, external_id: str = "task-001") -> dict:
    response = client.post(
        f"/admin/projects/{project_id}/tasks",
        json={
            "external_id": external_id,
            "task_type": "text",
            "source_payload": {"prompt": "Evaluate this response."},
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def ready_workspace(client: TestClient, create_user, *, suffix: str = "ready") -> dict:
    workspace = create_workspace(client, create_user, suffix=suffix)
    workspace["annotator"] = add_project_worker(
        client,
        create_user,
        workspace,
        role="annotator",
        suffix=f"{suffix}-annotator",
    )
    workspace["reviewer"] = add_project_worker(
        client,
        create_user,
        workspace,
        role="reviewer",
        suffix=f"{suffix}-reviewer",
    )
    workspace["rubric"] = publish_rubric(client, workspace["project"]["id"])
    workspace["task"] = create_task(client, workspace["project"]["id"])
    assignment = client.post(
        f"/admin/tasks/{workspace['task']['id']}/assignments",
        json={"annotator_id": str(workspace["annotator"].id)},
    )
    assert assignment.status_code == 201, assignment.text
    workspace["assignment"] = assignment.json()
    return workspace


def test_readiness_guides_complete_setup_and_activation(
    client: TestClient, db: Session, create_user
) -> None:
    workspace = create_workspace(client, create_user)
    project_id = workspace["project"]["id"]

    initial = client.get(f"/admin/projects/{project_id}/readiness")
    assert initial.status_code == 200, initial.text
    initial_payload = initial.json()
    assert initial_payload["ready_to_activate"] is False
    assert initial_payload["allowed_transitions"] == ["active", "archived"]
    by_key = {item["key"]: item for item in initial_payload["items"]}
    assert by_key["settings"]["complete"] is True
    assert {key for key, item in by_key.items() if item["required"] and not item["complete"]} == {
        "workforce",
        "rubric",
        "tasks",
        "assignments",
        "reviewers",
    }

    annotator = add_project_worker(
        client,
        create_user,
        workspace,
        role="annotator",
        suffix="onboarding-annotator",
    )
    add_project_worker(
        client,
        create_user,
        workspace,
        role="reviewer",
        suffix="onboarding-reviewer",
    )
    publish_rubric(client, project_id)
    task = create_task(client, project_id)
    assignment = client.post(
        f"/admin/tasks/{task['id']}/assignments",
        json={"annotator_id": str(annotator.id)},
    )
    assert assignment.status_code == 201, assignment.text

    complete = client.get(f"/admin/projects/{project_id}/readiness")
    assert complete.status_code == 200
    assert complete.json()["ready_to_activate"] is True
    assert complete.json()["blocking_reasons"] == []
    assert all(item["complete"] for item in complete.json()["items"] if item["required"])

    activated = client.patch(
        f"/admin/projects/{project_id}/status",
        json={"status": "active"},
    )
    assert activated.status_code == 200, activated.text
    assert activated.json()["status"] == "active"
    assert db.scalar(select(AuditLog).where(AuditLog.event_type == "project_status_changed"))


def test_assignment_creation_requires_published_rubric(client: TestClient, create_user) -> None:
    workspace = create_workspace(client, create_user, suffix="rubric-gate")
    annotator = add_project_worker(
        client,
        create_user,
        workspace,
        role="annotator",
        suffix="rubric-gate-annotator",
    )
    task = create_task(client, workspace["project"]["id"])

    response = client.post(
        f"/admin/tasks/{task['id']}/assignments",
        json={"annotator_id": str(annotator.id)},
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "Assignments require a published rubric"


def test_review_required_activation_needs_eligible_organization_reviewer(
    client: TestClient, create_user
) -> None:
    workspace = create_workspace(client, create_user, suffix="reviewer-gate")
    annotator = add_project_worker(
        client,
        create_user,
        workspace,
        role="annotator",
        suffix="reviewer-gate-annotator",
    )
    publish_rubric(client, workspace["project"]["id"])
    task = create_task(client, workspace["project"]["id"])
    assert (
        client.post(
            f"/admin/tasks/{task['id']}/assignments",
            json={"annotator_id": str(annotator.id)},
        ).status_code
        == 201
    )

    readiness = client.get(f"/admin/projects/{workspace['project']['id']}/readiness").json()
    assert readiness["ready_to_activate"] is False
    reviewer_item = next(item for item in readiness["items"] if item["key"] == "reviewers")
    assert reviewer_item["required"] is True
    assert reviewer_item["complete"] is False
    blocked = client.patch(
        f"/admin/projects/{workspace['project']['id']}/status",
        json={"status": "active"},
    )
    assert blocked.status_code == 409
    assert "Reviewer" in blocked.text

    reviewer = create_user(
        email="reviewer-gate-reviewer@example.com",
        username="reviewer-gate-reviewer",
        role=UserRole.REVIEWER,
    )
    reviewer_membership = client.post(
        f"/admin/organizations/{workspace['organization']['id']}/members",
        json={"user_id": str(reviewer.id), "membership_role": "reviewer"},
    )
    assert reviewer_membership.status_code == 201, reviewer_membership.text
    reviewer_project_membership = client.post(
        f"/admin/projects/{workspace['project']['id']}/members",
        json={"user_id": str(reviewer.id), "project_role": "reviewer"},
    )
    assert reviewer_project_membership.status_code == 201
    ready = client.get(f"/admin/projects/{workspace['project']['id']}/readiness").json()
    assert ready["ready_to_activate"] is True
    assert ready["active_reviewers"] == 1
    assert (
        client.patch(
            f"/admin/projects/{workspace['project']['id']}/status",
            json={"status": "active"},
        ).status_code
        == 200
    )


def test_paused_completed_and_archived_projects_reject_work_creation(
    client: TestClient, create_user
) -> None:
    workspace = ready_workspace(client, create_user, suffix="lifecycle")
    project_id = workspace["project"]["id"]
    assert (
        client.patch(f"/admin/projects/{project_id}/status", json={"status": "active"}).status_code
        == 200
    )
    assert (
        client.patch(f"/admin/projects/{project_id}/status", json={"status": "paused"}).status_code
        == 200
    )

    endpoints = [
        (
            f"/admin/projects/{project_id}/batches",
            {"name": "Paused batch"},
        ),
        (
            f"/admin/projects/{project_id}/tasks",
            {
                "external_id": "paused-task",
                "task_type": "text",
                "source_payload": {"prompt": "Paused task"},
            },
        ),
        (
            f"/admin/projects/{project_id}/tasks/bulk",
            {
                "tasks": [
                    {
                        "external_id": "paused-bulk-task",
                        "task_type": "text",
                        "source_payload": {"prompt": "Paused bulk task"},
                    }
                ]
            },
        ),
    ]
    for endpoint, payload in endpoints:
        response = client.post(endpoint, json=payload)
        assert response.status_code == 409
        assert "project is paused" in response.text

    second_task = create_task_after_reactivation(client, workspace)
    assert (
        client.patch(f"/admin/projects/{project_id}/status", json={"status": "paused"}).status_code
        == 200
    )
    assignment = client.post(
        f"/admin/tasks/{second_task['id']}/assignments",
        json={"annotator_id": str(workspace["annotator"].id)},
    )
    assert assignment.status_code == 409
    assert "project is paused" in assignment.text

    assert (
        client.patch(
            f"/admin/projects/{project_id}/status", json={"status": "completed"}
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/admin/projects/{project_id}/tasks",
            json={
                "external_id": "completed-task",
                "task_type": "text",
                "source_payload": {"prompt": "Completed task"},
            },
        ).status_code
        == 409
    )
    assert (
        client.patch(
            f"/admin/projects/{project_id}/settings",
            json={
                "required_annotations_per_task": 1,
                "review_required": True,
                "completion_policy": "all_assigned",
                "rejected_evaluations_count_as_valid": False,
            },
        ).status_code
        == 409
    )
    assert (
        client.patch(
            f"/admin/projects/{project_id}/status", json={"status": "archived"}
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/admin/projects/{project_id}/batches",
            json={"name": "Archived batch"},
        ).status_code
        == 409
    )


def create_task_after_reactivation(client: TestClient, workspace: dict) -> dict:
    project_id = workspace["project"]["id"]
    reactivated = client.patch(f"/admin/projects/{project_id}/status", json={"status": "active"})
    assert reactivated.status_code == 200, reactivated.text
    return create_task(client, project_id, external_id="second-task")


def test_readiness_is_non_disclosing_across_organizations(client: TestClient, create_user) -> None:
    first = create_workspace(client, create_user, suffix="first-tenant")
    second_admin = create_user(
        email="second-tenant-admin@example.com",
        username="second-tenant-admin",
        role=UserRole.ADMIN,
    )
    client.cookies.clear()
    login(client, second_admin.email)
    create_workspace_for_authenticated_admin(client, suffix="second-tenant")

    response = client.get(f"/admin/projects/{first['project']['id']}/readiness")
    assert response.status_code == 404
    assert response.json()["detail"] == "Organization not found"


def create_workspace_for_authenticated_admin(client: TestClient, *, suffix: str) -> None:
    organization = client.post(
        "/admin/organizations",
        json={"name": f"{suffix.title()} Organization", "slug": f"{suffix}-organization"},
    )
    assert organization.status_code == 201, organization.text
