import hashlib
import json
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from test_evaluations import setup_evaluation_workspace, start_evaluation
from test_reviews import login, reviewer_queue, setup_review_workspace, submit_task

from rubricflow_api.domain_models import OrganizationMembership, Project, ProjectStatus, Task
from rubricflow_api.evaluation_models import EvaluationSession
from rubricflow_api.export_models import DatasetExport, ExportStatus
from rubricflow_api.models import AuditLog, UserRole


def approved_workspace(client: TestClient, create_user, db, *, external_id="export-task"):
    workspace = setup_review_workspace(client, create_user)
    submitted = submit_task(client, workspace, external_id)
    project = db.get(Project, uuid.UUID(workspace["project"]["id"]))
    project.status = ProjectStatus.ACTIVE
    db.commit()
    queue = reviewer_queue(client, workspace["reviewers"][0].email)
    review = queue["items"][0]
    approved = client.post(
        f"/reviewer/reviews/{review['id']}/approve",
        json={
            "version": review["version"],
            "comments": [{"criterion_id": None, "comment": "Approved for export."}],
        },
    )
    assert approved.status_code == 200, approved.text
    client.cookies.clear()
    login(client, workspace["admin"].email)
    return workspace, submitted, approved.json()


def test_completed_export_is_private_immutable_jsonl_with_checksum(client, db, create_user) -> None:
    workspace, submitted, _ = approved_workspace(client, create_user, db)
    task = db.get(Task, uuid.UUID(submitted["task"]["id"]))
    evaluation = db.get(EvaluationSession, uuid.UUID(submitted["evaluation"]["id"]))
    snapshot_source = {
        "media": {
            "layout": "single",
            "items": [
                {
                    "id": "reference",
                    "label": "Reference image",
                    "media_type": "image",
                    "url": "https://media.example.test/export-reference.png",
                    "alt_text": "Export reference",
                    "role": "context",
                }
            ],
        }
    }
    evaluation.task_snapshot = {
        **evaluation.task_snapshot,
        "source_payload": snapshot_source,
    }
    evaluation.media_snapshot = snapshot_source["media"]
    task.source_payload = {"prompt": "A later live-row value must not replace the snapshot"}
    db.commit()
    response = client.post(
        f"/admin/projects/{workspace['project']['id']}/exports",
        json={"format": "jsonl", "filters": {"final_outcome": "approved"}},
    )
    assert response.status_code == 201, response.text
    export = response.json()
    assert export["status"] == "completed"
    assert export["schema_version"] == "1.0"
    assert export["total_records"] == export["exported_records"] == 1
    assert export["artifact_available"] is True
    assert "artifact" not in export
    detail = client.get(f"/admin/projects/{workspace['project']['id']}/exports/{export['id']}")
    assert detail.status_code == 200
    assert detail.json() == export
    assert not any("path" in key or "filename" in key for key in detail.json())

    download = client.get(
        f"/admin/projects/{workspace['project']['id']}/exports/{export['id']}/download"
    )
    assert download.status_code == 200
    assert download.headers["content-type"].startswith("application/x-ndjson")
    assert download.headers["content-disposition"].startswith("attachment;")
    assert hashlib.sha256(download.content).hexdigest() == export["checksum"]
    record = json.loads(download.text)
    assert record["schema_version"] == "1.0"
    assert record["task"]["external_id"] == "export-task"
    assert record["task"]["source_payload"] == snapshot_source
    assert record["task"]["media"] == snapshot_source["media"]
    assert (
        record["task"]["source_payload"]["media"]["items"][0]["url"]
        == "https://media.example.test/export-reference.png"
    )
    assert record["rubric"]["snapshot"] == submitted["evaluation"]["rubric"]
    assert record["evaluation"]["responses"][0]["value"] == ("Complete rationale for export-task")
    assert record["evaluation"]["final_rationale"] == "Complete rationale for export-task"
    assert record["review"]["decision"] == "approved"
    assert record["review"]["comments"][0]["comment"] == "Approved for export."
    assert record["provenance"]["canonical_outcome"] == "approved"
    serialized = download.text.casefold()
    for private_value in (
        workspace["annotator"].email,
        workspace["annotator"].username,
        workspace["annotator"].display_name,
        workspace["reviewers"][0].email,
        workspace["reviewers"][0].username,
        workspace["reviewers"][0].display_name,
    ):
        assert private_value.casefold() not in serialized
    stored = db.get(DatasetExport, uuid.UUID(export["id"]))
    original = stored.artifact_content
    stored.filters_json = {"tampered": True}
    with pytest.raises(ValueError, match="immutable"):
        db.commit()
    db.rollback()
    assert db.get(DatasetExport, stored.id).artifact_content == original
    events = set(
        db.scalars(
            select(AuditLog.event_type).where(
                AuditLog.event_type.in_(
                    (
                        "dataset_export_requested",
                        "dataset_export_completed",
                        "dataset_export_downloaded",
                    )
                )
            )
        )
    )
    assert events == {
        "dataset_export_requested",
        "dataset_export_completed",
        "dataset_export_downloaded",
    }


def test_export_filters_zero_results_and_history_pagination(client, db, create_user) -> None:
    workspace, _, _ = approved_workspace(client, create_user, db, external_id="filter-task")
    project_id = workspace["project"]["id"]
    empty = client.post(
        f"/admin/projects/{project_id}/exports",
        json={"filters": {"task_type": "image"}},
    )
    assert empty.status_code == 422
    assert "No eligible canonical results" in empty.json()["detail"]
    invalid = client.post(
        f"/admin/projects/{project_id}/exports",
        json={
            "filters": {
                "submitted_from": "2030-01-02T00:00:00Z",
                "submitted_to": "2030-01-01T00:00:00Z",
            }
        },
    )
    assert invalid.status_code == 422
    for _ in range(2):
        assert client.post(f"/admin/projects/{project_id}/exports", json={}).status_code == 201
    first_page = client.get(
        f"/admin/projects/{project_id}/exports", params={"page": 1, "page_size": 1}
    ).json()
    second_page = client.get(
        f"/admin/projects/{project_id}/exports", params={"page": 2, "page_size": 1}
    ).json()
    assert first_page["total"] == 2
    assert first_page["pages"] == 2
    assert first_page["items"][0]["id"] != second_page["items"][0]["id"]
    assert first_page["items"][0]["requester_display_name"] == workspace["admin"].display_name


def test_ineligible_and_incomplete_exports_do_not_download(client, db, create_user) -> None:
    workspace = setup_review_workspace(client, create_user)
    project = db.get(Project, uuid.UUID(workspace["project"]["id"]))
    project.status = ProjectStatus.ACTIVE
    pending = DatasetExport(
        organization_id=project.organization_id,
        project_id=project.id,
        requested_by_user_id=workspace["admin"].id,
        status=ExportStatus.PENDING.value,
        format="jsonl",
        schema_version="1.0",
        filters_json={},
    )
    db.add(pending)
    db.commit()
    login(client, workspace["admin"].email)
    no_records = client.post(f"/admin/projects/{project.id}/exports", json={})
    assert no_records.status_code == 422
    blocked = client.get(f"/admin/projects/{project.id}/exports/{pending.id}/download")
    assert blocked.status_code == 409


def test_cancelled_and_in_progress_work_are_excluded(client, db, create_user) -> None:
    workspace, _, _ = approved_workspace(client, create_user, db)
    project_id = workspace["project"]["id"]
    cancelled_task = client.post(
        f"/admin/projects/{project_id}/tasks",
        json={
            "external_id": "cancelled-export-task",
            "task_type": "text",
            "source_payload": {"prompt": "Never export this cancelled task"},
        },
    )
    assert cancelled_task.status_code == 201, cancelled_task.text
    cancelled = client.post(
        f"/admin/projects/{project_id}/tasks/{cancelled_task.json()['id']}/cancel"
    )
    assert cancelled.status_code == 200, cancelled.text

    active_task = client.post(
        f"/admin/projects/{project_id}/tasks",
        json={
            "external_id": "in-progress-export-task",
            "task_type": "text",
            "source_payload": {"prompt": "Never export this active task"},
        },
    )
    assert active_task.status_code == 201, active_task.text
    assignment = client.post(
        f"/admin/tasks/{active_task.json()['id']}/assignments",
        json={"annotator_id": str(workspace["annotator"].id)},
    )
    assert assignment.status_code == 201, assignment.text
    client.cookies.clear()
    login(client, workspace["annotator"].email)
    started = client.post(f"/annotator/assignments/{assignment.json()['id']}/evaluation")
    assert started.status_code == 200, started.text
    client.cookies.clear()
    login(client, workspace["admin"].email)

    export = client.post(f"/admin/projects/{project_id}/exports", json={})
    assert export.status_code == 201, export.text
    assert export.json()["exported_records"] == 1
    artifact = client.get(
        f"/admin/projects/{project_id}/exports/{export.json()['id']}/download"
    ).text
    assert "export-task" in artifact
    assert "cancelled-export-task" not in artifact
    assert "in-progress-export-task" not in artifact


def test_export_access_is_role_tenant_and_project_scoped(client, db, create_user) -> None:
    workspace, _, _ = approved_workspace(client, create_user, db)
    project_id = workspace["project"]["id"]
    export = client.post(f"/admin/projects/{project_id}/exports", json={}).json()
    other_admin = create_user(
        email="other-export-admin@example.com",
        username="other-export-admin",
        role=UserRole.ADMIN,
    )
    client.cookies.clear()
    login(client, other_admin.email)
    other_org = client.post(
        "/admin/organizations", json={"name": "Other Export Org", "slug": "other-export-org"}
    ).json()
    other_project = client.post(
        f"/admin/organizations/{other_org['id']}/projects",
        json={
            "name": "Other Export Project",
            "slug": "other-export-project",
            "project_type": "text_evaluation",
        },
    ).json()
    assert client.get(f"/admin/projects/{project_id}/exports/{export['id']}").status_code == 404
    assert (
        client.get(f"/admin/projects/{other_project['id']}/exports/{export['id']}").status_code
        == 404
    )
    client.cookies.clear()
    login(client, workspace["annotator"].email)
    assert client.get(f"/admin/projects/{project_id}/exports").status_code == 403


def test_project_membership_admin_can_export_but_unmanaged_admin_cannot(
    client, db, create_user
) -> None:
    workspace, _, _ = approved_workspace(client, create_user, db)
    organization_admin = create_user(
        email="org-export-admin@example.com",
        username="org-export-admin",
        role=UserRole.ADMIN,
    )
    db.add(
        OrganizationMembership(
            organization_id=uuid.UUID(workspace["organization"]["id"]),
            user_id=organization_admin.id,
            membership_role="admin",
        )
    )
    db.commit()
    client.cookies.clear()
    login(client, organization_admin.email)
    response = client.post(f"/admin/projects/{workspace['project']['id']}/exports", json={})
    assert response.status_code == 201, response.text


def test_export_execution_is_single_use_and_failure_is_terminal(
    client, db, create_user, monkeypatch
) -> None:
    from rubricflow_api import export_service

    workspace, _, _ = approved_workspace(client, create_user, db)
    project = db.get(Project, uuid.UUID(workspace["project"]["id"]))
    completed = client.post(f"/admin/projects/{project.id}/exports", json={}).json()
    with pytest.raises(Exception) as duplicate:
        export_service.execute_export_job(
            db,
            uuid.UUID(completed["id"]),
            project,
            export_service.ExportFilters(),
        )
    assert getattr(duplicate.value, "status_code", None) == 409

    def fail_generation(*args, **kwargs):
        del args, kwargs
        raise RuntimeError("private serialization detail")

    monkeypatch.setattr(export_service, "generate_artifact", fail_generation)
    failed = client.post(f"/admin/projects/{project.id}/exports", json={})
    assert failed.status_code == 500
    assert failed.json()["detail"] == "Export generation failed"
    stored = db.scalar(
        select(DatasetExport)
        .where(DatasetExport.status == ExportStatus.FAILED.value)
        .order_by(DatasetExport.created_at.desc())
    )
    assert stored is not None
    assert stored.failure_reason == "Export generation failed"
    assert stored.artifact_content is None
    assert "private serialization detail" not in stored.failure_reason
    blocked = client.get(f"/admin/projects/{project.id}/exports/{stored.id}/download")
    assert blocked.status_code == 409
    events = set(
        db.scalars(
            select(AuditLog.event_type).where(
                AuditLog.event_type.in_(("dataset_export_requested", "dataset_export_failed"))
            )
        )
    )
    assert events == {"dataset_export_requested", "dataset_export_failed"}


def test_returned_cycle_is_superseded_by_latest_approved_canonical_result(
    client, db, create_user
) -> None:
    workspace = setup_review_workspace(client, create_user)
    submitted = submit_task(client, workspace, "corrected-export-task")
    project = db.get(Project, uuid.UUID(workspace["project"]["id"]))
    project.status = ProjectStatus.ACTIVE
    db.commit()
    first_review = reviewer_queue(client, workspace["reviewers"][0].email)["items"][0]
    returned = client.post(
        f"/reviewer/reviews/{first_review['id']}/return",
        json={
            "version": first_review["version"],
            "reason": "Clarify the final rationale",
            "comments": [{"criterion_id": None, "comment": "Stale return-cycle comment"}],
        },
    )
    assert returned.status_code == 200, returned.text
    client.cookies.clear()
    login(client, workspace["annotator"].email)
    resumed = client.post(f"/annotator/assignments/{submitted['assignment']['id']}/evaluation")
    assert resumed.status_code == 200, resumed.text
    saved = client.put(
        f"/annotator/evaluations/{submitted['evaluation']['id']}/responses",
        json={
            "version": resumed.json()["version"],
            "responses": [
                {
                    "criterion_id": workspace["criterion"]["id"],
                    "text_value": "Corrected canonical rationale",
                }
            ],
        },
    )
    resubmitted = client.post(
        f"/annotator/evaluations/{submitted['evaluation']['id']}/submit",
        json={"version": saved.json()["version"]},
    )
    assert resubmitted.status_code == 200, resubmitted.text
    second_review = reviewer_queue(client, workspace["reviewers"][0].email)["items"][0]
    approved = client.post(
        f"/reviewer/reviews/{second_review['id']}/approve",
        json={
            "version": second_review["version"],
            "comments": [{"criterion_id": None, "comment": "Canonical approval comment"}],
        },
    )
    assert approved.status_code == 200, approved.text
    client.cookies.clear()
    login(client, workspace["admin"].email)
    export = client.post(f"/admin/projects/{project.id}/exports", json={}).json()
    artifact = client.get(f"/admin/projects/{project.id}/exports/{export['id']}/download").text
    record = json.loads(artifact)
    assert record["review"]["cycle"] == 2
    assert record["review"]["decision"] == "approved"
    assert record["evaluation"]["final_rationale"] == "Corrected canonical rationale"
    assert "Canonical approval comment" in artifact
    assert "Stale return-cycle comment" not in artifact


def test_no_review_policy_valid_rejection_has_consistent_canonical_outcome(
    client, db, create_user
) -> None:
    workspace = setup_evaluation_workspace(client, create_user)
    evaluation = start_evaluation(client, workspace)
    rejected = client.post(
        f"/annotator/evaluations/{evaluation['id']}/reject",
        json={
            "version": 0,
            "rejection_reason": "missing_media",
            "additional_comment": "Required media could not be loaded.",
        },
    )
    assert rejected.status_code == 200, rejected.text
    project = db.get(Project, uuid.UUID(workspace["project"]["id"]))
    project.status = ProjectStatus.ACTIVE
    db.commit()

    client.cookies.clear()
    login(client, workspace["admin"].email)
    response = client.post(
        f"/admin/projects/{workspace['project']['id']}/exports",
        json={"filters": {"final_outcome": "rejected"}},
    )
    assert response.status_code == 201, response.text
    download = client.get(
        f"/admin/projects/{workspace['project']['id']}/exports/{response.json()['id']}/download"
    )
    record = json.loads(download.text)
    assert record["evaluation"]["status"] == "rejected"
    assert record["evaluation"]["rejection"]["outcome"] == "rejected"
    assert record["review"] is None
    assert record["provenance"]["canonical_outcome"] == "rejected"

    submitted_only = client.post(
        f"/admin/projects/{workspace['project']['id']}/exports",
        json={"filters": {"final_outcome": "submitted"}},
    )
    assert submitted_only.status_code == 422
