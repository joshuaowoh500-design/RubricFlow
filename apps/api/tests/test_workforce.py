import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from rubricflow_api.domain_models import (
    MembershipRole,
    Organization,
    OrganizationMembership,
    Project,
    ProjectMembership,
    ProjectMembershipRole,
    ProjectType,
)
from rubricflow_api.models import AuditLog, User, UserRole

PASSWORD = "CorrectHorseBattery1!"


def login(client: TestClient, email: str) -> None:
    response = client.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200, response.text


def create_organization(client: TestClient, slug: str) -> dict:
    response = client.post(
        "/admin/organizations",
        json={"name": slug.replace("-", " ").title(), "slug": slug},
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_project(
    client: TestClient, organization_id: str, slug: str = "workforce-project"
) -> dict:
    response = client.post(
        f"/admin/organizations/{organization_id}/projects",
        json={
            "name": "Workforce Project",
            "slug": slug,
            "project_type": "text_evaluation",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_workforce_user(
    client: TestClient,
    organization_id: str,
    *,
    role: str,
    username: str,
) -> dict:
    response = client.post(
        "/admin/users",
        json={
            "display_name": username.replace("-", " ").title(),
            "email": f"{username}@example.com",
            "username": username,
            "password": PASSWORD,
            "role": role,
            "organization_id": organization_id,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_admin_creates_searches_filters_and_edits_all_workforce_roles(
    client: TestClient, db: Session, create_user
) -> None:
    owner = create_user(email="owner@example.com", username="owner", role=UserRole.ADMIN)
    login(client, owner.email)
    organization = create_organization(client, "workforce-directory")

    annotator = create_workforce_user(
        client, organization["id"], role="annotator", username="ada-annotator"
    )
    reviewer = create_workforce_user(
        client, organization["id"], role="reviewer", username="riley-reviewer"
    )
    organization_admin = create_workforce_user(
        client, organization["id"], role="admin", username="alex-admin"
    )

    assert annotator["display_name"] == "Ada Annotator"
    assert annotator["organization_memberships"][0]["membership_role"] == "annotator"
    assert reviewer["organization_memberships"][0]["membership_role"] == "reviewer"
    assert organization_admin["organization_memberships"][0]["membership_role"] == "admin"

    search = client.get(
        "/admin/users",
        params={"organization_id": organization["id"], "search": "RILEY"},
    )
    assert search.status_code == 200
    assert [item["username"] for item in search.json()["items"]] == ["riley-reviewer"]
    filtered = client.get(
        "/admin/users",
        params={"organization_id": organization["id"], "role": "admin", "status": "active"},
    )
    assert {item["username"] for item in filtered.json()["items"]} == {"alex-admin", "owner"}

    edited = client.patch(
        f"/admin/users/{annotator['id']}",
        json={
            "display_name": "Ada Lovelace",
            "email": "ada.lovelace@example.com",
            "username": "ada.lovelace",
        },
    )
    assert edited.status_code == 200
    assert edited.json()["display_name"] == "Ada Lovelace"
    assert edited.json()["email"] == "ada.lovelace@example.com"
    assert db.scalar(select(AuditLog).where(AuditLog.event_type == "workforce_user_updated"))


def test_admin_manages_organization_project_memberships_roles_and_account_lifecycle(
    client: TestClient, db: Session, create_user
) -> None:
    owner = create_user(email="owner@example.com", username="owner", role=UserRole.ADMIN)
    login(client, owner.email)
    first = create_organization(client, "first-workforce")
    second = create_organization(client, "second-workforce")
    project = create_project(client, second["id"])
    worker = create_workforce_user(client, first["id"], role="annotator", username="mobile-worker")

    added_organization = client.post(
        f"/admin/organizations/{second['id']}/members",
        json={"user_id": worker["id"], "membership_role": "annotator"},
    )
    assert added_organization.status_code == 201
    added_project = client.post(
        f"/admin/projects/{project['id']}/members",
        json={"user_id": worker["id"], "project_role": "annotator"},
    )
    assert added_project.status_code == 201
    assert added_project.json()["display_name"] == "Mobile Worker"
    assert added_project.json()["email"] == "mobile-worker@example.com"

    changed_role = client.patch(f"/admin/users/{worker['id']}/role", json={"role": "reviewer"})
    assert changed_role.status_code == 200, changed_role.text
    assert changed_role.json()["role"] == "reviewer"
    assert {
        membership["membership_role"]
        for membership in changed_role.json()["organization_memberships"]
        if membership["is_active"]
    } == {"reviewer"}
    assert changed_role.json()["project_memberships"][0]["project_role"] == "reviewer"

    listed_project = client.get(f"/admin/projects/{project['id']}/members")
    assert listed_project.status_code == 200
    assert listed_project.json()["items"][0]["username"] == "mobile-worker"
    assert (
        client.delete(f"/admin/projects/{project['id']}/members/{worker['id']}").status_code == 204
    )
    assert (
        client.delete(f"/admin/organizations/{second['id']}/members/{worker['id']}").status_code
        == 204
    )
    available = client.get("/admin/users", params={"page_size": 100})
    assert worker["id"] in {item["id"] for item in available.json()["items"]}
    assert (
        client.post(
            f"/admin/organizations/{second['id']}/members",
            json={"user_id": worker["id"], "membership_role": "reviewer"},
        ).status_code
        == 201
    )
    assert (
        client.delete(f"/admin/organizations/{second['id']}/members/{worker['id']}").status_code
        == 204
    )

    deactivated = client.patch(f"/admin/users/{worker['id']}/status", json={"is_active": False})
    assert deactivated.status_code == 200
    assert deactivated.json()["is_active"] is False
    inactive = client.get(
        "/admin/users",
        params={"organization_id": first["id"], "status": "inactive"},
    )
    assert [item["id"] for item in inactive.json()["items"]] == [worker["id"]]
    assert (
        client.patch(f"/admin/users/{worker['id']}/status", json={"is_active": True}).status_code
        == 200
    )
    assert (
        client.patch(f"/admin/users/{worker['id']}/status", json={"is_active": False}).status_code
        == 200
    )
    assert client.delete(f"/admin/users/{worker['id']}").status_code == 204
    stored = db.get(User, uuid.UUID(worker["id"]))
    assert stored is not None and stored.deleted_at is not None and not stored.is_active
    client.cookies.clear()
    assert (
        client.post(
            "/auth/login",
            json={"email": "mobile-worker@example.com", "password": PASSWORD},
        ).status_code
        == 401
    )


def test_admin_and_owner_permissions_are_organization_scoped_and_non_disclosing(
    client: TestClient, create_user
) -> None:
    first_owner = create_user(
        email="first-owner@example.com", username="first-owner", role=UserRole.ADMIN
    )
    second_owner = create_user(
        email="second-owner@example.com", username="second-owner", role=UserRole.ADMIN
    )
    login(client, first_owner.email)
    first = create_organization(client, "first-tenant")
    organization_admin = create_workforce_user(
        client, first["id"], role="admin", username="organization-admin"
    )
    owner_candidate = create_user(
        email="owner-candidate@example.com",
        username="owner-candidate",
        role=UserRole.ADMIN,
    )

    client.cookies.clear()
    login(client, second_owner.email)
    second = create_organization(client, "second-tenant")
    hidden_worker = create_workforce_user(
        client, second["id"], role="annotator", username="hidden-worker"
    )

    client.cookies.clear()
    login(client, first_owner.email)
    assert (
        client.post(
            f"/admin/organizations/{first['id']}/members",
            json={"user_id": hidden_worker["id"], "membership_role": "annotator"},
        ).status_code
        == 201
    )
    client.cookies.clear()
    login(client, organization_admin["email"])
    created_admin = create_workforce_user(
        client, first["id"], role="admin", username="additional-admin"
    )
    assert created_admin["role"] == "admin"
    assert client.get("/admin/users", params={"organization_id": second["id"]}).status_code == 404
    scoped_directory = client.get("/admin/users", params={"organization_id": first["id"]})
    assert hidden_worker["id"] not in {item["id"] for item in scoped_directory.json()["items"]}
    assert (
        client.patch(
            f"/admin/users/{hidden_worker['id']}", json={"display_name": "Leaked Name"}
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/admin/users/{hidden_worker['id']}/status", json={"is_active": False}
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/admin/organizations/{second['id']}/members",
            json={"user_id": str(owner_candidate.id), "membership_role": "admin"},
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/admin/organizations/{first['id']}/members",
            json={"user_id": str(owner_candidate.id), "membership_role": "owner"},
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/admin/organizations/{first['id']}/members/{first_owner.id}",
            json={"membership_role": "admin"},
        ).status_code
        == 403
    )
    assert (
        client.patch(f"/admin/users/{first_owner.id}/role", json={"role": "annotator"}).status_code
        == 403
    )


@pytest.mark.parametrize("role", [UserRole.ANNOTATOR, UserRole.REVIEWER])
def test_non_admin_roles_cannot_access_workforce_admin_endpoints(
    client: TestClient, create_user, role: UserRole
) -> None:
    user = create_user(
        email=f"{role.value}@example.com",
        username=role.value,
        role=role,
    )
    login(client, user.email)

    assert client.get("/admin/users").status_code == 403
    assert (
        client.post(
            "/admin/users",
            json={
                "display_name": "Unauthorized User",
                "email": "unauthorized@example.com",
                "username": "unauthorized",
                "password": PASSWORD,
                "role": "annotator",
                "organization_id": str(uuid.uuid4()),
            },
        ).status_code
        == 403
    )


def test_project_membership_database_rejects_cross_tenant_records(db: Session, create_user) -> None:
    owner = create_user(email="owner@example.com", username="owner", role=UserRole.ADMIN)
    annotator = create_user(email="worker@example.com", username="worker")
    first = Organization(name="First", slug="first-project-members", created_by_id=owner.id)
    second = Organization(name="Second", slug="second-project-members", created_by_id=owner.id)
    db.add_all([first, second])
    db.flush()
    db.add(
        OrganizationMembership(
            organization_id=first.id,
            user_id=annotator.id,
            membership_role=MembershipRole.ANNOTATOR,
        )
    )
    project = Project(
        organization_id=second.id,
        name="Second project",
        slug="second-project",
        project_type=ProjectType.TEXT_EVALUATION,
        created_by_id=owner.id,
    )
    db.add(project)
    db.commit()

    db.add(
        ProjectMembership(
            organization_id=first.id,
            project_id=project.id,
            user_id=annotator.id,
            project_role=ProjectMembershipRole.ANNOTATOR,
        )
    )
    with pytest.raises(IntegrityError):
        db.flush()


def test_project_membership_removal_rejects_active_work_until_account_deactivation(
    client: TestClient, create_user
) -> None:
    owner = create_user(email="owner@example.com", username="owner", role=UserRole.ADMIN)
    login(client, owner.email)
    organization = create_organization(client, "active-workforce")
    project = create_project(client, organization["id"], "active-membership-project")
    annotator = create_workforce_user(
        client, organization["id"], role="annotator", username="active-annotator"
    )
    assert (
        client.post(
            f"/admin/projects/{project['id']}/members",
            json={"user_id": annotator["id"], "project_role": "annotator"},
        ).status_code
        == 201
    )
    task = client.post(
        f"/admin/projects/{project['id']}/tasks",
        json={
            "external_id": "active-work-item",
            "task_type": "text",
            "source_payload": {"prompt": "Protect this assignment"},
        },
    )
    assert task.status_code == 201
    rubric = client.post(
        f"/admin/projects/{project['id']}/rubrics",
        json={"name": "Workforce rubric", "version": 1},
    )
    assert rubric.status_code == 201
    criterion = client.post(
        f"/admin/projects/{project['id']}/rubrics/{rubric.json()['id']}/criteria",
        json={
            "name": "Rationale",
            "display_order": 0,
            "criterion_type": "text",
        },
    )
    assert criterion.status_code == 201
    assert client.post(f"/admin/rubrics/{rubric.json()['id']}/publish").status_code == 200
    assert (
        client.post(
            f"/admin/tasks/{task.json()['id']}/assignments",
            json={"annotator_id": annotator["id"]},
        ).status_code
        == 201
    )

    blocked = client.delete(f"/admin/projects/{project['id']}/members/{annotator['id']}")
    assert blocked.status_code == 409
    assert "active work" in blocked.json()["detail"]
    assert (
        client.patch(
            f"/admin/users/{annotator['id']}/status", json={"is_active": False}
        ).status_code
        == 200
    )
    assert (
        client.delete(f"/admin/projects/{project['id']}/members/{annotator['id']}").status_code
        == 204
    )
