from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from rubricflow_api import workspaces
from rubricflow_api.domain_models import Task, TaskBatch
from rubricflow_api.models import UserRole


def login(client: TestClient, email: str) -> None:
    response = client.post(
        "/auth/login",
        json={"email": email, "password": "CorrectHorseBattery1!"},
    )
    assert response.status_code == 200


def workspace(
    client: TestClient,
    create_user,
    *,
    suffix: str,
    project_type: str,
) -> tuple[dict, dict]:
    admin = create_user(
        email=f"{suffix}@example.com",
        username=suffix,
        role=UserRole.ADMIN,
    )
    login(client, admin.email)
    organization = client.post(
        "/admin/organizations",
        json={"name": f"{suffix} organization", "slug": f"{suffix}-organization"},
    )
    assert organization.status_code == 201, organization.text
    project = client.post(
        f"/admin/organizations/{organization.json()['id']}/projects",
        json={
            "name": f"{suffix} project",
            "slug": f"{suffix}-project",
            "project_type": project_type,
        },
    )
    assert project.status_code == 201, project.text
    return organization.json(), project.json()


def media_item(
    identifier: str,
    media_type: str,
    role: str = "source",
    *,
    language: str | None = None,
) -> dict[str, Any]:
    return {
        "id": identifier,
        "label": identifier.replace("_", " ").title(),
        "media_type": media_type,
        "text": f"{identifier} content" if media_type == "text" else None,
        "url": None if media_type == "text" else f"https://media.example.test/{identifier}",
        "language": language,
        "role": role,
        "alt_text": "Accessible description" if media_type == "image" else None,
        "copy_allowed": False,
    }


def source_payload(task_type: str) -> dict[str, Any]:
    if task_type == "translation":
        layout = "side_by_side"
        items = [
            media_item("source", "text", "source", language="en"),
            media_item("translation", "text", "translation", language="fr"),
        ]
    elif task_type == "preference_comparison":
        layout = "preference_pair"
        items = [
            media_item("candidate_a", "text", "candidate_a"),
            media_item("candidate_b", "text", "candidate_b"),
        ]
    elif task_type == "multimodal":
        layout = "stacked"
        items = [
            media_item("prompt", "text"),
            media_item("image", "image", "context"),
        ]
    else:
        layout = "single"
        items = [media_item("primary", task_type)]
    return {
        "source": {
            "source_name": "QA fixture",
            "source_reference": "row-42",
            "language": "en",
        },
        "media": {"layout": layout, "items": items},
    }


@pytest.mark.parametrize(
    ("project_type", "task_type"),
    [
        ("text_evaluation", "text"),
        ("image_evaluation", "image"),
        ("audio_evaluation", "audio"),
        ("video_evaluation", "video"),
        ("multimodal_evaluation", "multimodal"),
        ("translation_evaluation", "translation"),
        ("preference_evaluation", "preference_comparison"),
    ],
)
def test_creates_every_supported_task_type(
    client: TestClient,
    create_user,
    project_type: str,
    task_type: str,
) -> None:
    _, project = workspace(
        client,
        create_user,
        suffix=f"{task_type.replace('_', '-')}-admin",
        project_type=project_type,
    )
    response = client.post(
        f"/admin/projects/{project['id']}/tasks",
        json={
            "external_id": f"{task_type}-001",
            "task_type": task_type,
            "source_payload": source_payload(task_type),
            "metadata": {"split": "gold"},
            "priority": 3,
        },
    )
    assert response.status_code == 201, response.text
    assert response.json()["task_type"] == task_type
    assert response.json()["source_payload"]["source"]["source_reference"] == "row-42"


@pytest.mark.parametrize(
    "payload",
    [
        {
            "external_id": "missing-text-media",
            "task_type": "text",
            "source_payload": {},
        },
        {
            "external_id": "missing-text-field",
            "task_type": "text",
            "source_payload": {"source": {"source_name": "Import"}},
        },
        {
            "external_id": "empty-legacy-text",
            "task_type": "text",
            "source_payload": {"text": ""},
        },
        {
            "external_id": "blank-legacy-text",
            "task_type": "text",
            "source_payload": {"prompt": "   \n"},
        },
        {
            "external_id": "malformed-legacy-text",
            "task_type": "text",
            "source_payload": {"text": {"value": "not a string"}},
        },
        {
            "external_id": "blank-structured-text",
            "task_type": "text",
            "source_payload": {
                "media": {
                    "layout": "single",
                    "items": [media_item("blank", "text") | {"text": "  \n"}],
                }
            },
        },
        {
            "external_id": "missing-media",
            "task_type": "image",
            "source_payload": {},
        },
        {
            "external_id": "insecure-url",
            "task_type": "image",
            "source_payload": {
                "media": {
                    "layout": "single",
                    "items": [
                        {
                            "id": "image",
                            "label": "Image",
                            "media_type": "image",
                            "url": "http://example.test/image.png",
                        }
                    ],
                }
            },
        },
        {
            "external_id": "bad-translation",
            "task_type": "translation",
            "source_payload": {
                "media": {
                    "layout": "side_by_side",
                    "items": [
                        media_item("source", "text", "source"),
                        media_item("translation", "text", "translation"),
                    ],
                }
            },
        },
        {
            "external_id": "bad-preference",
            "task_type": "preference_comparison",
            "source_payload": {
                "media": {
                    "layout": "stacked",
                    "items": [
                        media_item("a", "text", "candidate_a"),
                        media_item("b", "text", "candidate_b"),
                    ],
                }
            },
        },
    ],
)
def test_rejects_invalid_media_and_task_configurations(
    client: TestClient,
    create_user,
    payload: dict,
) -> None:
    project_type = {
        "text": "text_evaluation",
        "image": "image_evaluation",
        "translation": "translation_evaluation",
        "preference_comparison": "preference_evaluation",
    }[payload["task_type"]]
    _, project = workspace(
        client,
        create_user,
        suffix=f"invalid-{payload['external_id']}",
        project_type=project_type,
    )
    response = client.post(f"/admin/projects/{project['id']}/tasks", json=payload)
    assert response.status_code == 422


def test_task_creation_locks_project_lifecycle(
    client: TestClient,
    create_user,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, project = workspace(
        client,
        create_user,
        suffix="task-lifecycle-lock",
        project_type="text_evaluation",
    )
    lock_requests: list[bool] = []
    original_managed_project = workspaces.managed_project

    def record_managed_project(*args, for_update: bool = False, **kwargs):
        lock_requests.append(for_update)
        return original_managed_project(*args, for_update=for_update, **kwargs)

    monkeypatch.setattr(workspaces, "managed_project", record_managed_project)
    task_payload = {
        "task_type": "text",
        "source_payload": source_payload("text"),
    }

    individual = client.post(
        f"/admin/projects/{project['id']}/tasks",
        json={"external_id": "locked-individual", **task_payload},
    )
    bulk = client.post(
        f"/admin/projects/{project['id']}/tasks/bulk",
        json={"tasks": [{"external_id": "locked-bulk", **task_payload}]},
    )
    atomic_batch = client.post(
        f"/admin/projects/{project['id']}/batches/with-tasks",
        json={
            "name": "Locked atomic batch",
            "tasks": [{"external_id": "locked-atomic", **task_payload}],
        },
    )

    assert individual.status_code == 201, individual.text
    assert bulk.status_code == 201, bulk.text
    assert atomic_batch.status_code == 201, atomic_batch.text
    assert lock_requests == [True, True, True]


def test_accepts_meaningful_legacy_text_payload(client: TestClient, create_user) -> None:
    _, project = workspace(
        client,
        create_user,
        suffix="legacy-text",
        project_type="text_evaluation",
    )
    response = client.post(
        f"/admin/projects/{project['id']}/tasks",
        json={
            "external_id": "legacy-text",
            "task_type": "text",
            "source_payload": {"prompt": "  Meaningful legacy prompt  "},
        },
    )
    assert response.status_code == 201, response.text


def test_invalid_atomic_batch_text_rolls_back_everything(
    client: TestClient,
    db: Session,
    create_user,
) -> None:
    _, project = workspace(
        client,
        create_user,
        suffix="invalid-atomic-text",
        project_type="text_evaluation",
    )
    response = client.post(
        f"/admin/projects/{project['id']}/batches/with-tasks",
        json={
            "name": "Invalid text import",
            "tasks": [
                {
                    "external_id": "valid-entry",
                    "task_type": "text",
                    "source_payload": source_payload("text"),
                },
                {
                    "external_id": "invalid-entry",
                    "task_type": "text",
                    "source_payload": {"text": "   "},
                },
            ],
        },
    )
    assert response.status_code == 422
    assert db.scalar(select(func.count(TaskBatch.id))) == 0
    assert db.scalar(select(func.count(Task.id))) == 0


def test_atomic_batch_creation_and_duplicate_failure(
    client: TestClient,
    db: Session,
    create_user,
) -> None:
    _, project = workspace(
        client,
        create_user,
        suffix="batch-admin",
        project_type="text_evaluation",
    )
    tasks = [
        {
            "external_id": f"batch-{index}",
            "task_type": "text",
            "source_payload": source_payload("text"),
        }
        for index in range(2)
    ]
    created = client.post(
        f"/admin/projects/{project['id']}/batches/with-tasks",
        json={"name": "Import 1", "description": "Atomic import", "tasks": tasks},
    )
    assert created.status_code == 201, created.text
    assert len(created.json()["tasks"]) == 2
    assert all(
        task["batch_id"] == created.json()["batch"]["id"] for task in created.json()["tasks"]
    )

    failed = client.post(
        f"/admin/projects/{project['id']}/batches/with-tasks",
        json={
            "name": "Import 2",
            "tasks": [
                {
                    "external_id": "new-entry",
                    "task_type": "text",
                    "source_payload": source_payload("text"),
                },
                tasks[0],
            ],
        },
    )
    assert failed.status_code == 409
    assert db.scalar(select(func.count(TaskBatch.id))) == 1
    assert db.scalar(select(func.count(Task.id))) == 2

    malformed = client.post(
        f"/admin/projects/{project['id']}/batches/with-tasks",
        json={"name": "Duplicate request", "tasks": [tasks[0], tasks[0]]},
    )
    assert malformed.status_code == 422
    assert db.scalar(select(func.count(TaskBatch.id))) == 1


def test_task_edit_cancel_remove_and_listing_context(
    client: TestClient,
    create_user,
) -> None:
    _, project = workspace(
        client,
        create_user,
        suffix="lifecycle-admin",
        project_type="text_evaluation",
    )
    batch = client.post(
        f"/admin/projects/{project['id']}/batches/with-tasks",
        json={
            "name": "Human batch",
            "tasks": [
                {
                    "external_id": "editable",
                    "task_type": "text",
                    "source_payload": source_payload("text"),
                },
                {
                    "external_id": "removable",
                    "task_type": "text",
                    "source_payload": source_payload("text"),
                },
            ],
        },
    ).json()
    editable = batch["tasks"][0]
    removable = batch["tasks"][1]
    updated = client.put(
        f"/admin/projects/{project['id']}/tasks/{editable['id']}",
        json={
            "batch_id": batch["batch"]["id"],
            "external_id": "edited",
            "task_type": "text",
            "source_payload": source_payload("text"),
            "metadata": {"owner": "QA"},
            "priority": 8,
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["priority"] == 8
    cancelled = client.post(f"/admin/projects/{project['id']}/tasks/{editable['id']}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    assert (
        client.delete(f"/admin/projects/{project['id']}/tasks/{removable['id']}").status_code == 204
    )
    listed = client.get(f"/admin/projects/{project['id']}/tasks").json()
    assert listed["total"] == 1
    assert listed["items"][0]["external_id"] == "edited"


def test_project_type_lifecycle_authorization_and_cross_tenant_boundaries(
    client: TestClient,
    create_user,
) -> None:
    first_org, project = workspace(
        client,
        create_user,
        suffix="first-ingestion-admin",
        project_type="text_evaluation",
    )
    incompatible = client.post(
        f"/admin/projects/{project['id']}/tasks",
        json={
            "external_id": "wrong-type",
            "task_type": "image",
            "source_payload": source_payload("image"),
        },
    )
    assert incompatible.status_code == 422

    assert (
        client.patch(
            f"/admin/projects/{project['id']}/status",
            json={"status": "archived"},
        ).status_code
        == 200
    )
    blocked = client.post(
        f"/admin/projects/{project['id']}/tasks",
        json={
            "external_id": "archived",
            "task_type": "text",
            "source_payload": source_payload("text"),
        },
    )
    assert blocked.status_code == 409

    second_admin = create_user(
        email="second-ingestion-admin@example.com",
        username="second-ingestion-admin",
        role=UserRole.ADMIN,
    )
    client.cookies.clear()
    login(client, second_admin.email)
    workspace(
        client,
        lambda **_: second_admin,
        suffix="second-ingestion",
        project_type="text_evaluation",
    )
    hidden = client.get(f"/admin/projects/{project['id']}/tasks")
    assert hidden.status_code == 404
    assert "Organization not found" in hidden.text

    annotator = create_user(
        email="ingestion-annotator@example.com",
        username="ingestion-annotator",
    )
    client.cookies.clear()
    login(client, annotator.email)
    denied = client.get(f"/admin/projects/{project['id']}/tasks")
    assert denied.status_code == 403
    assert first_org["id"]
