import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from rubricflow_api.domain_models import TaskAssignment
from rubricflow_api.models import AuditLog, UserRole


def login(client: TestClient, email: str) -> None:
    response = client.post(
        "/auth/login", json={"email": email, "password": "CorrectHorseBattery1!"}
    )
    assert response.status_code == 200


def create_org(client: TestClient, slug: str = "acme-enterprise") -> dict:
    response = client.post("/admin/organizations", json={"name": "Acme Enterprise", "slug": slug})
    assert response.status_code == 201, response.text
    return response.json()


def create_project(client: TestClient, organization_id: str, slug: str = "quality-eval") -> dict:
    response = client.post(
        f"/admin/organizations/{organization_id}/projects",
        json={
            "name": "Quality Evaluation",
            "slug": slug,
            "description": "Foundation workflow",
            "project_type": "text_evaluation",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_organization_project_membership_and_cross_org_isolation(client, create_user) -> None:
    first = create_user(
        email="first-admin@example.com", username="first-admin", role=UserRole.ADMIN
    )
    second = create_user(
        email="second-admin@example.com", username="second-admin", role=UserRole.ADMIN
    )
    annotator = create_user(email="worker@example.com", username="worker")
    login(client, first.email)
    first_org = create_org(client, "first-company")
    project = create_project(client, first_org["id"])
    member = client.post(
        f"/admin/organizations/{first_org['id']}/members",
        json={"user_id": str(annotator.id), "membership_role": "annotator"},
    )
    assert member.status_code == 201
    assert (
        client.patch(
            f"/admin/projects/{project['id']}/status", json={"status": "active"}
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/admin/projects/{project['id']}/status", json={"status": "draft"}
        ).status_code
        == 409
    )

    client.cookies.clear()
    login(client, second.email)
    second_org = create_org(client, "second-company")
    assert client.get(f"/admin/organizations/{first_org['id']}/projects").status_code == 404
    assert client.get(f"/admin/projects/{project['id']}").status_code == 404
    organizations = client.get("/admin/organizations").json()["items"]
    assert [organization["id"] for organization in organizations] == [second_org["id"]]


def test_rubric_criteria_crud_and_reorder_are_audited(
    client: TestClient, db: Session, create_user
) -> None:
    admin = create_user(email="admin@example.com", username="admin", role=UserRole.ADMIN)
    login(client, admin.email)
    organization = create_org(client)
    project = create_project(client, organization["id"])
    rubric = client.post(
        f"/admin/projects/{project['id']}/rubrics",
        json={"name": "Quality Rubric", "version": 1},
    ).json()
    first = client.post(
        f"/admin/projects/{project['id']}/rubrics/{rubric['id']}/criteria",
        json={
            "name": "Accuracy",
            "display_order": 0,
            "criterion_type": "numeric_score",
            "minimum_score": 1,
            "maximum_score": 5,
        },
    )
    second = client.post(
        f"/admin/projects/{project['id']}/rubrics/{rubric['id']}/criteria",
        json={
            "name": "Acceptable",
            "display_order": 1,
            "criterion_type": "boolean",
        },
    )
    assert first.status_code == second.status_code == 201
    reordered = client.post(
        f"/admin/projects/{project['id']}/rubrics/{rubric['id']}/criteria/reorder",
        json={"criterion_ids": [second.json()["id"], first.json()["id"]]},
    )
    assert reordered.status_code == 200
    assert [item["name"] for item in reordered.json()] == ["Acceptable", "Accuracy"]
    assert (
        client.patch(
            f"/admin/projects/{project['id']}/rubrics/{rubric['id']}/criteria/{first.json()['id']}",
            json={"maximum_score": 7},
        ).status_code
        == 200
    )
    assert (
        client.delete(
            f"/admin/projects/{project['id']}/rubrics/{rubric['id']}/criteria/{second.json()['id']}"
        ).status_code
        == 204
    )
    events = set(db.scalars(select(AuditLog.event_type)))
    assert {
        "rubric_created",
        "rubric_criterion_created",
        "rubric_criteria_reordered",
        "rubric_criterion_updated",
        "rubric_criterion_deleted",
    } <= events


def test_bulk_tasks_filtering_and_duplicate_assignment_prevention(client, create_user) -> None:
    admin = create_user(email="admin@example.com", username="admin", role=UserRole.ADMIN)
    annotator = create_user(email="worker@example.com", username="worker")
    login(client, admin.email)
    organization = create_org(client)
    project = create_project(client, organization["id"])
    batch = client.post(
        f"/admin/projects/{project['id']}/batches",
        json={"name": "Initial import", "status": "active"},
    )
    assert batch.status_code == 201
    assert (
        client.post(
            f"/admin/organizations/{organization['id']}/members",
            json={"user_id": str(annotator.id), "membership_role": "annotator"},
        ).status_code
        == 201
    )
    tasks = client.post(
        f"/admin/projects/{project['id']}/tasks/bulk",
        json={
            "tasks": [
                {
                    "batch_id": batch.json()["id"],
                    "external_id": "sample-001",
                    "task_type": "text",
                    "source_payload": {"prompt": "First"},
                    "priority": 8,
                },
                {
                    "external_id": "sample-002",
                    "task_type": "text",
                    "source_payload": {"prompt": "Second"},
                    "priority": 1,
                },
            ]
        },
    )
    assert tasks.status_code == 201, tasks.text
    task_id = tasks.json()[0]["id"]
    assignment_payload = {"annotator_id": str(annotator.id)}
    assert (
        client.post(f"/admin/tasks/{task_id}/assignments", json=assignment_payload).status_code
        == 201
    )
    assert (
        client.post(f"/admin/tasks/{task_id}/assignments", json=assignment_payload).status_code
        == 409
    )
    filtered = client.get(
        f"/admin/projects/{project['id']}/tasks",
        params={
            "annotator_id": str(annotator.id),
            "batch_id": batch.json()["id"],
            "priority": 8,
        },
    ).json()
    assert filtered["total"] == 1
    assert filtered["items"][0]["external_id"] == "sample-001"


def test_annotator_queue_is_owned_and_start_is_audited(
    client: TestClient, db: Session, create_user
) -> None:
    admin = create_user(email="admin@example.com", username="admin", role=UserRole.ADMIN)
    annotator = create_user(email="worker@example.com", username="worker")
    other = create_user(email="other@example.com", username="other")
    login(client, admin.email)
    organization = create_org(client)
    project = create_project(client, organization["id"])
    for user in (annotator, other):
        assert (
            client.post(
                f"/admin/organizations/{organization['id']}/members",
                json={"user_id": str(user.id), "membership_role": "annotator"},
            ).status_code
            == 201
        )
    task = client.post(
        f"/admin/projects/{project['id']}/tasks",
        json={
            "external_id": "queue-001",
            "task_type": "text",
            "source_payload": {"prompt": "Evaluate"},
            "metadata": {"language": "en"},
            "priority": 3,
        },
    ).json()
    assignment = client.post(
        f"/admin/tasks/{task['id']}/assignments", json={"annotator_id": str(annotator.id)}
    ).json()

    client.cookies.clear()
    login(client, other.email)
    assert client.get(f"/annotator/assignments/{assignment['id']}/task").status_code == 404

    client.cookies.clear()
    login(client, annotator.email)
    queue = client.get("/annotator/assignments").json()
    assert queue["total"] == 1
    assert queue["items"][0]["external_id"] == "queue-001"
    detail = client.get(f"/annotator/assignments/{assignment['id']}/task")
    assert detail.status_code == 200
    assert detail.json()["task"]["metadata"] == {"language": "en"}
    started = client.post(f"/annotator/assignments/{assignment['id']}/start")
    assert started.status_code == 200
    assert started.json()["status"] == "in_progress"
    stored = db.get(TaskAssignment, uuid.UUID(assignment["id"]))
    assert stored is not None and stored.started_at is not None
    assert db.scalar(select(AuditLog).where(AuditLog.event_type == "task_assignment_started"))
