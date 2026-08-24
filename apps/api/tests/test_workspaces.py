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


def test_pagination_contract_search_bounds_and_tenant_counts(client, create_user) -> None:
    first = create_user(
        email="pagination-admin@example.com", username="pagination-admin", role=UserRole.ADMIN
    )
    second = create_user(
        email="pagination-other@example.com", username="pagination-other", role=UserRole.ADMIN
    )
    login(client, first.email)
    organization = create_org(client, "pagination-org")
    project = create_project(client, organization["id"], "pagination-project")
    for index in range(5):
        response = client.post(
            f"/admin/projects/{project['id']}/batches",
            json={"name": f"Import {index:02d}"},
        )
        assert response.status_code == 201, response.text

    first_page = client.get(
        f"/admin/projects/{project['id']}/batches", params={"page": 1, "page_size": 2}
    ).json()
    middle_page = client.get(
        f"/admin/projects/{project['id']}/batches", params={"page": 2, "page_size": 2}
    ).json()
    last_page = client.get(
        f"/admin/projects/{project['id']}/batches", params={"page": 3, "page_size": 2}
    ).json()
    assert (first_page["total"], first_page["pages"], len(first_page["items"])) == (5, 3, 2)
    assert len(middle_page["items"]) == 2
    assert len(last_page["items"]) == 1
    assert all(item["task_count"] == 0 for item in first_page["items"])
    assert not (
        {item["id"] for item in first_page["items"]} & {item["id"] for item in middle_page["items"]}
    )

    searched = client.get(
        f"/admin/projects/{project['id']}/batches",
        params={"page": 1, "page_size": 1, "search": "Import 03"},
    ).json()
    assert searched["total"] == 1
    assert searched["items"][0]["name"] == "Import 03"
    out_of_range = client.get(
        f"/admin/projects/{project['id']}/batches", params={"page": 99, "page_size": 2}
    ).json()
    assert out_of_range["items"] == []
    assert out_of_range["total"] == 5
    assert (
        client.get(
            f"/admin/projects/{project['id']}/batches", params={"page_size": 101}
        ).status_code
        == 422
    )

    client.cookies.clear()
    login(client, second.email)
    create_org(client, "pagination-other-org")
    assert client.get(f"/admin/projects/{project['id']}/batches").status_code == 404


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


def add_project_annotator(client: TestClient, project_id: str, user_id: uuid.UUID) -> None:
    response = client.post(
        f"/admin/projects/{project_id}/members",
        json={"user_id": str(user_id), "project_role": "annotator"},
    )
    assert response.status_code == 201, response.text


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
    add_project_annotator(client, project["id"], annotator.id)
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
        add_project_annotator(client, project["id"], user.id)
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
    add_project_annotator(client, project["id"], annotator.id)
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
    add_project_annotator(client, project["id"], annotator.id)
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


def test_admin_assignment_administration_listing_detail_bulk_cancel_and_reassign(
    client: TestClient, create_user
) -> None:
    admin = create_user(
        email="assignment-admin@example.com", username="assignment-admin", role=UserRole.ADMIN
    )
    first = create_user(email="assignment-first@example.com", username="assignment-first")
    second = create_user(email="assignment-second@example.com", username="assignment-second")
    missing_project = create_user(
        email="assignment-missing@example.com", username="assignment-missing"
    )
    login(client, admin.email)
    organization = create_org(client, "assignment-admin-org")
    project = create_project(client, organization["id"], "assignment-admin-project")
    for annotator in (first, second, missing_project):
        assert (
            client.post(
                f"/admin/organizations/{organization['id']}/members",
                json={"user_id": str(annotator.id), "membership_role": "annotator"},
            ).status_code
            == 201
        )
    for annotator in (first, second):
        add_project_annotator(client, project["id"], annotator.id)
    publish_minimal_rubric(client, project["id"])
    batch = client.post(
        f"/admin/projects/{project['id']}/batches", json={"name": "Assignment batch"}
    ).json()
    tasks = client.post(
        f"/admin/projects/{project['id']}/tasks/bulk",
        json={
            "tasks": [
                {
                    "external_id": "assignment-search-a",
                    "task_type": "text",
                    "source_payload": {"prompt": "A"},
                    "batch_id": batch["id"],
                },
                {
                    "external_id": "assignment-search-b",
                    "task_type": "text",
                    "source_payload": {"prompt": "B"},
                    "batch_id": batch["id"],
                },
            ]
        },
    ).json()

    missing = client.post(
        f"/admin/tasks/{tasks[0]['id']}/assignments",
        json={"annotator_id": str(missing_project.id)},
    )
    assert missing.status_code == 400
    created = client.post(
        f"/admin/tasks/{tasks[0]['id']}/assignments",
        json={"annotator_id": str(first.id), "expires_at": "2030-01-01T00:00:00Z"},
    )
    assert created.status_code == 201, created.text
    bulk = client.post(
        f"/admin/projects/{project['id']}/assignments/bulk",
        json={
            "assignments": [
                {"task_id": tasks[1]["id"], "annotator_id": str(first.id)},
                {"task_id": tasks[1]["id"], "annotator_id": str(second.id)},
            ]
        },
    )
    assert bulk.status_code == 201, bulk.text
    listed = client.get(
        f"/admin/projects/{project['id']}/assignments",
        params={
            "search": "assignment-search",
            "batch_id": batch["id"],
            "annotator_id": str(first.id),
        },
    )
    assert listed.status_code == 200, listed.text
    assert listed.json()["total"] == 2
    assert listed.json()["items"][0]["annotator_display_name"] == first.display_name
    assert listed.json()["items"][0]["batch_name"] == "Assignment batch"
    paginated = client.get(
        f"/admin/projects/{project['id']}/assignments", params={"page": 1, "page_size": 1}
    ).json()
    assert paginated["total"] == 3
    assert paginated["pages"] == 3
    assert len(paginated["items"]) == 1
    assert (
        client.get(
            f"/admin/projects/{project['id']}/assignments",
            params={"task_id": tasks[0]["id"], "expiration": "active", "status": "assigned"},
        ).json()["total"]
        == 1
    )
    assert (
        client.get(
            f"/admin/projects/{project['id']}/assignments",
            params={"expiration": "none"},
        ).json()["total"]
        == 2
    )
    detail = client.get(f"/admin/assignments/{created.json()['id']}")
    assert detail.status_code == 200, detail.text
    assert detail.json()["history"][0]["event_type"] == "task_assigned"
    cancelled = client.post(f"/admin/assignments/{created.json()['id']}/cancel")
    assert cancelled.status_code == 200
    reassignment_source = bulk.json()[0]
    reassigned = client.post(
        f"/admin/assignments/{reassignment_source['id']}/reassign",
        json={"annotator_id": str(second.id)},
    )
    assert reassigned.status_code == 409  # second already has active work for this task
    third_task = client.post(
        f"/admin/projects/{project['id']}/tasks",
        json={
            "external_id": "reassignment-success",
            "task_type": "text",
            "source_payload": {"prompt": "Reassign"},
        },
    ).json()
    previous = client.post(
        f"/admin/tasks/{third_task['id']}/assignments",
        json={"annotator_id": str(first.id)},
    ).json()
    reassigned = client.post(
        f"/admin/assignments/{previous['id']}/reassign",
        json={"annotator_id": str(second.id)},
    )
    assert reassigned.status_code == 200, reassigned.text
    stored_previous = client.get(f"/admin/assignments/{previous['id']}").json()
    assert stored_previous["status"] == "cancelled"
    assert any(item["event_type"] == "task_reassigned" for item in stored_previous["history"])
    workloads = client.get(f"/admin/projects/{project['id']}/assignment-workloads")
    assert workloads.status_code == 200
    assert {item["display_name"] for item in workloads.json()} == {
        first.display_name,
        second.display_name,
    }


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
