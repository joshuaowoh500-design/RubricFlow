import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from rubricflow_api.domain_models import (
    AssignmentStatus,
    MembershipRole,
    Organization,
    OrganizationMembership,
    Project,
    ProjectType,
    Rubric,
    Task,
    TaskAssignment,
    TaskBatch,
    TaskStatus,
)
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


def publish_minimal_rubric(client: TestClient, project_id: str) -> dict:
    rubric = client.post(
        f"/admin/projects/{project_id}/rubrics",
        json={"name": "Assignment rubric", "version": 1},
    )
    assert rubric.status_code == 201, rubric.text
    criterion = client.post(
        f"/admin/projects/{project_id}/rubrics/{rubric.json()['id']}/criteria",
        json={
            "name": "Rationale",
            "display_order": 0,
            "criterion_type": "text",
        },
    )
    assert criterion.status_code == 201, criterion.text
    published = client.post(f"/admin/rubrics/{rubric.json()['id']}/publish")
    assert published.status_code == 200, published.text
    return published.json()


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
    not_ready = client.patch(f"/admin/projects/{project['id']}/status", json={"status": "active"})
    assert not_ready.status_code == 409
    assert not_ready.json()["detail"]["message"] == "Project is not ready to activate"
    assert (
        client.patch(
            f"/admin/projects/{project['id']}/status", json={"status": "archived"}
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/admin/projects/{project['id']}/status", json={"status": "active"}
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
    publish_minimal_rubric(client, project["id"])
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
    publish_minimal_rubric(client, project["id"])
    assert (
        client.post(
            f"/admin/tasks/{task['id']}/assignments",
            json={
                "annotator_id": str(annotator.id),
                "expires_at": "2026-07-21T10:00:00",
            },
        ).status_code
        == 422
    )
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


def test_database_rejects_cross_tenant_projects_and_batches(db: Session, create_user) -> None:
    admin = create_user(email="admin@example.com", username="admin", role=UserRole.ADMIN)
    first_org = Organization(name="First", slug="first-org", created_by_id=admin.id)
    second_org = Organization(name="Second", slug="second-org", created_by_id=admin.id)
    db.add_all([first_org, second_org])
    db.flush()
    first_project = Project(
        organization_id=first_org.id,
        name="First project",
        slug="first-project",
        project_type=ProjectType.TEXT_EVALUATION,
        created_by_id=admin.id,
    )
    second_project = Project(
        organization_id=second_org.id,
        name="Second project",
        slug="second-project",
        project_type=ProjectType.TEXT_EVALUATION,
        created_by_id=admin.id,
    )
    db.add_all([first_project, second_project])
    db.flush()
    second_batch = TaskBatch(
        project_id=second_project.id, name="Second batch", created_by_id=admin.id
    )
    db.add(second_batch)
    db.commit()

    db.add(
        Rubric(
            organization_id=second_org.id,
            project_id=first_project.id,
            name="Invalid rubric",
            version=1,
            created_by_id=admin.id,
        )
    )
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()

    db.add(
        Task(
            organization_id=second_org.id,
            project_id=first_project.id,
            external_id="invalid-tenant-task",
            task_type="text",
            source_payload={},
            task_metadata={},
            created_by_id=admin.id,
        )
    )
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()

    db.add(
        Task(
            organization_id=first_org.id,
            project_id=first_project.id,
            batch_id=second_batch.id,
            external_id="invalid-batch-task",
            task_type="text",
            source_payload={},
            task_metadata={},
            created_by_id=admin.id,
        )
    )
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


def test_overdue_assignment_expires_before_queue_detail_and_start(
    client: TestClient, db: Session, create_user
) -> None:
    admin = create_user(email="admin@example.com", username="admin", role=UserRole.ADMIN)
    annotator = create_user(email="expired-worker@example.com", username="expired-worker")
    login(client, admin.email)
    organization = create_org(client, "expiration-org")
    project = create_project(client, organization["id"], "expiration-project")
    assert (
        client.post(
            f"/admin/organizations/{organization['id']}/members",
            json={"user_id": str(annotator.id), "membership_role": "annotator"},
        ).status_code
        == 201
    )
    task = client.post(
        f"/admin/projects/{project['id']}/tasks",
        json={
            "external_id": "expires-001",
            "task_type": "text",
            "source_payload": {"prompt": "Expired"},
        },
    ).json()
    publish_minimal_rubric(client, project["id"])
    assignment = client.post(
        f"/admin/tasks/{task['id']}/assignments",
        json={
            "annotator_id": str(annotator.id),
            "expires_at": (datetime.now(UTC) - timedelta(minutes=1)).isoformat(),
        },
    ).json()

    client.cookies.clear()
    login(client, annotator.email)
    queue = client.get("/annotator/assignments")
    assert queue.status_code == 200
    assert queue.json()["items"][0]["status"] == "expired"
    assert client.get("/annotator/assignments", params={"status": "assigned"}).json()["total"] == 0
    detail = client.get(f"/annotator/assignments/{assignment['id']}/task")
    assert detail.status_code == 200
    assert detail.json()["assignment"]["status"] == "expired"
    start = client.post(f"/annotator/assignments/{assignment['id']}/start")
    assert start.status_code == 409
    assert db.get(Task, uuid.UUID(task["id"])).status is TaskStatus.PENDING
    assert db.scalar(select(AuditLog).where(AuditLog.event_type == "task_assignment_expired"))


def test_removing_annotator_cancels_active_assignments_and_revokes_access(
    client: TestClient, db: Session, create_user
) -> None:
    admin = create_user(email="admin@example.com", username="admin", role=UserRole.ADMIN)
    annotator = create_user(email="removed-worker@example.com", username="removed-worker")
    login(client, admin.email)
    organization = create_org(client, "removal-org")
    project = create_project(client, organization["id"], "removal-project")
    assert (
        client.post(
            f"/admin/organizations/{organization['id']}/members",
            json={"user_id": str(annotator.id), "membership_role": "annotator"},
        ).status_code
        == 201
    )
    task = client.post(
        f"/admin/projects/{project['id']}/tasks",
        json={
            "external_id": "remove-001",
            "task_type": "text",
            "source_payload": {"prompt": "Remove"},
        },
    ).json()
    publish_minimal_rubric(client, project["id"])
    assignment = client.post(
        f"/admin/tasks/{task['id']}/assignments",
        json={"annotator_id": str(annotator.id)},
    ).json()

    removed = client.delete(f"/admin/organizations/{organization['id']}/members/{annotator.id}")
    assert removed.status_code == 204
    stored_assignment = db.get(TaskAssignment, uuid.UUID(assignment["id"]))
    assert stored_assignment.status is AssignmentStatus.CANCELLED
    assert db.get(Task, uuid.UUID(task["id"])).status is TaskStatus.PENDING
    assert (
        db.scalar(
            select(TaskAssignment.id).where(
                TaskAssignment.annotator_id == annotator.id,
                TaskAssignment.status.in_(
                    (
                        AssignmentStatus.ASSIGNED,
                        AssignmentStatus.IN_PROGRESS,
                        AssignmentStatus.RETURNED,
                    )
                ),
            )
        )
        is None
    )
    assert db.scalar(
        select(AuditLog).where(
            AuditLog.event_type == "task_assignment_cancelled_membership_removed"
        )
    )

    client.cookies.clear()
    login(client, annotator.email)
    assert client.get(f"/annotator/assignments/{assignment['id']}/task").status_code == 404
    assert client.get("/annotator/assignments").json()["total"] == 0


def test_only_owners_manage_ownership_and_final_owner_is_protected(
    client: TestClient, db: Session, create_user
) -> None:
    owner = create_user(email="owner@example.com", username="owner", role=UserRole.ADMIN)
    organization_admin = create_user(
        email="org-admin@example.com", username="org-admin", role=UserRole.ADMIN
    )
    candidate = create_user(
        email="candidate@example.com", username="candidate", role=UserRole.ADMIN
    )
    login(client, owner.email)
    organization = create_org(client, "ownership-org")
    assert (
        client.post(
            f"/admin/organizations/{organization['id']}/members",
            json={"user_id": str(organization_admin.id), "membership_role": "admin"},
        ).status_code
        == 201
    )

    final_owner_removal = client.delete(
        f"/admin/organizations/{organization['id']}/members/{owner.id}"
    )
    assert final_owner_removal.status_code == 409

    client.cookies.clear()
    login(client, organization_admin.email)
    assert (
        client.post(
            f"/admin/organizations/{organization['id']}/members",
            json={"user_id": str(candidate.id), "membership_role": "owner"},
        ).status_code
        == 403
    )
    assert (
        client.delete(f"/admin/organizations/{organization['id']}/members/{owner.id}").status_code
        == 403
    )

    client.cookies.clear()
    login(client, owner.email)
    addition = client.post(
        f"/admin/organizations/{organization['id']}/members",
        json={"user_id": str(candidate.id), "membership_role": "owner"},
    )
    assert addition.status_code == 201
    assert addition.json()["membership_role"] == "owner"
    assert db.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == uuid.UUID(organization["id"]),
            OrganizationMembership.user_id == candidate.id,
            OrganizationMembership.membership_role == MembershipRole.OWNER,
            OrganizationMembership.is_active.is_(True),
        )
    )
    assert (
        client.delete(
            f"/admin/organizations/{organization['id']}/members/{candidate.id}"
        ).status_code
        == 204
    )
