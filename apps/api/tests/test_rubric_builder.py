from __future__ import annotations

from fastapi.testclient import TestClient

from rubricflow_api.models import UserRole


def login(client: TestClient, email: str) -> None:
    response = client.post(
        "/auth/login",
        json={"email": email, "password": "CorrectHorseBattery1!"},
    )
    assert response.status_code == 200, response.text


def create_workspace(client: TestClient, create_user, *, suffix: str = "builder") -> dict:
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
            "project_type": "multimodal_evaluation",
        },
    )
    assert project.status_code == 201, project.text
    rubric = client.post(
        f"/admin/projects/{project.json()['id']}/rubrics",
        json={
            "name": "Complete quality rubric",
            "description": "Configured entirely through the rubric builder.",
            "instructions": {
                "title": "Evaluation guidance",
                "formatted_text": "Review every criterion.",
                "playback_notes": "Play media once at normal speed before replaying.",
                "rejection_guidance": "Reject only when evaluation is impossible.",
                "rejection_reasons": [
                    {
                        "value": "missing_media",
                        "label": "Required media is missing",
                        "comment_required": True,
                    },
                    {
                        "value": "wrong_language",
                        "label": "Media uses the wrong language",
                        "comment_required": False,
                    },
                ],
            },
        },
    )
    assert rubric.status_code == 201, rubric.text
    return {
        "admin": admin,
        "organization": organization.json(),
        "project": project.json(),
        "rubric": rubric.json(),
    }


def criterion_url(workspace: dict) -> str:
    return (
        f"/admin/projects/{workspace['project']['id']}/rubrics/{workspace['rubric']['id']}/criteria"
    )


def test_builder_supports_every_criterion_type_and_rubric_setting(
    client: TestClient, create_user
) -> None:
    workspace = create_workspace(client, create_user)
    criteria = [
        {
            "name": "Accuracy",
            "description": "Score factual accuracy.",
            "display_order": 0,
            "criterion_type": "numeric_score",
            "is_required": True,
            "minimum_score": 1,
            "maximum_score": 5,
            "configuration": {"helper_text": "1 is poor; 5 is excellent."},
        },
        {
            "name": "Verdict",
            "display_order": 1,
            "criterion_type": "single_select",
            "is_required": False,
            "allowed_options": ["Pass", "Borderline", "Fail"],
            "configuration": {
                "render_as": "radio",
                "comment_required_options": ["Borderline"],
            },
        },
        {
            "name": "Observed issues",
            "display_order": 2,
            "criterion_type": "multi_select",
            "allowed_options": ["Timing", "Tone", "Other", "No issue"],
            "configuration": {
                "comment_required_options": ["Other"],
                "exclusive_options": ["No issue"],
                "max_selected": 3,
                "max_length": 2_000,
            },
        },
        {
            "name": "Acceptable",
            "display_order": 3,
            "criterion_type": "boolean",
            "is_required": True,
        },
        {
            "name": "Final rationale",
            "display_order": 4,
            "criterion_type": "text",
            "is_required": False,
            "configuration": {
                "is_final_rationale": True,
                "helper_text": "Explain the overall decision.",
                "max_length": 5_000,
            },
        },
        {
            "name": "Inline rejection",
            "display_order": 5,
            "criterion_type": "rejection_reason",
            "is_required": False,
            "configuration": {"render_as": "normal", "max_length": 1_000},
        },
    ]
    created = []
    for payload in criteria:
        response = client.post(criterion_url(workspace), json=payload)
        assert response.status_code == 201, response.text
        created.append(response.json())

    assert [criterion["criterion_type"] for criterion in created] == [
        "numeric_score",
        "single_select",
        "multi_select",
        "boolean",
        "text",
        "rejection_reason",
    ]
    assert created[0]["minimum_score"] == 1
    assert created[0]["maximum_score"] == 5
    assert created[1]["is_required"] is False
    assert created[1]["configuration"]["comment_required_options"] == ["Borderline"]
    assert created[2]["configuration"]["exclusive_options"] == ["No issue"]
    assert created[2]["configuration"]["max_selected"] == 3
    assert created[4]["configuration"]["is_final_rationale"] is True

    listed = client.get(criterion_url(workspace))
    assert listed.status_code == 200, listed.text
    assert [criterion["name"] for criterion in listed.json()] == [
        criterion["name"] for criterion in criteria
    ]
    published = client.post(f"/admin/rubrics/{workspace['rubric']['id']}/publish")
    assert published.status_code == 200, published.text
    assert published.json()["instructions"]["playback_notes"].startswith("Play media")
    assert published.json()["instructions"]["rejection_reasons"][0]["comment_required"] is True


def test_builder_rejects_empty_duplicate_and_invalid_select_options(
    client: TestClient, create_user
) -> None:
    workspace = create_workspace(client, create_user)
    invalid_payloads = [
        {
            "name": "Missing options",
            "display_order": 0,
            "criterion_type": "single_select",
        },
        {
            "name": "Empty option",
            "display_order": 0,
            "criterion_type": "single_select",
            "allowed_options": ["Pass", " "],
        },
        {
            "name": "Duplicate option",
            "display_order": 0,
            "criterion_type": "multi_select",
            "allowed_options": ["Issue", "Issue"],
        },
        {
            "name": "Unknown comment option",
            "display_order": 0,
            "criterion_type": "multi_select",
            "allowed_options": ["Issue"],
            "configuration": {"comment_required_options": ["Other"]},
        },
        {
            "name": "Single select exclusive",
            "display_order": 0,
            "criterion_type": "single_select",
            "allowed_options": ["Pass", "Fail"],
            "configuration": {"exclusive_options": ["Pass"]},
        },
        {
            "name": "Too many selections",
            "display_order": 0,
            "criterion_type": "multi_select",
            "allowed_options": ["A", "B"],
            "configuration": {"max_selected": 3},
        },
        {
            "name": "Duplicate comment rules",
            "display_order": 0,
            "criterion_type": "multi_select",
            "allowed_options": ["Other"],
            "configuration": {"comment_required_options": ["Other", "Other"]},
        },
        {
            "name": "Unrenderable rejection reason",
            "display_order": 0,
            "criterion_type": "rejection_reason",
            "configuration": {"render_as": "dropdown"},
        },
    ]
    for payload in invalid_payloads:
        response = client.post(criterion_url(workspace), json=payload)
        assert response.status_code == 422, (payload["name"], response.text)


def test_builder_rejects_type_incompatible_bounds_options_and_partial_edits(
    client: TestClient, create_user
) -> None:
    workspace = create_workspace(client, create_user)
    invalid_payloads = [
        {
            "name": "Numeric with options",
            "display_order": 0,
            "criterion_type": "numeric_score",
            "allowed_options": ["One"],
        },
        {
            "name": "Text with bounds",
            "display_order": 0,
            "criterion_type": "text",
            "minimum_score": 1,
        },
        {
            "name": "Reversed range",
            "display_order": 0,
            "criterion_type": "numeric_score",
            "minimum_score": 5,
            "maximum_score": 1,
        },
    ]
    for payload in invalid_payloads:
        response = client.post(criterion_url(workspace), json=payload)
        assert response.status_code == 422, (payload["name"], response.text)

    select = client.post(
        criterion_url(workspace),
        json={
            "name": "Classification",
            "display_order": 0,
            "criterion_type": "single_select",
            "allowed_options": ["A", "B"],
        },
    )
    assert select.status_code == 201, select.text
    incompatible_partial_update = client.patch(
        f"{criterion_url(workspace)}/{select.json()['id']}",
        json={"criterion_type": "boolean"},
    )
    assert incompatible_partial_update.status_code == 422
    cleaned_update = client.patch(
        f"{criterion_url(workspace)}/{select.json()['id']}",
        json={
            "criterion_type": "boolean",
            "allowed_options": None,
            "configuration": {},
        },
    )
    assert cleaned_update.status_code == 200, cleaned_update.text


def test_builder_edits_deletes_and_reorders_criteria(client: TestClient, create_user) -> None:
    workspace = create_workspace(client, create_user)
    first = client.post(
        criterion_url(workspace),
        json={
            "name": "First",
            "display_order": 0,
            "criterion_type": "boolean",
            "is_required": True,
        },
    )
    second = client.post(
        criterion_url(workspace),
        json={
            "name": "Second",
            "display_order": 1,
            "criterion_type": "text",
            "is_required": False,
        },
    )
    assert first.status_code == second.status_code == 201
    edited = client.patch(
        f"{criterion_url(workspace)}/{first.json()['id']}",
        json={
            "name": "Edited first",
            "description": "Updated description",
            "is_required": False,
            "configuration": {"helper_text": "Updated helper"},
        },
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["is_required"] is False

    reordered = client.post(
        f"{criterion_url(workspace)}/reorder",
        json={"criterion_ids": [second.json()["id"], first.json()["id"]]},
    )
    assert reordered.status_code == 200, reordered.text
    assert [item["name"] for item in reordered.json()] == ["Second", "Edited first"]
    deleted = client.delete(f"{criterion_url(workspace)}/{first.json()['id']}")
    assert deleted.status_code == 204
    remaining = client.get(criterion_url(workspace)).json()
    assert [item["name"] for item in remaining] == ["Second"]
    assert remaining[0]["display_order"] == 0
    appended = client.post(
        criterion_url(workspace),
        json={
            "name": "Third",
            "display_order": 1,
            "criterion_type": "boolean",
        },
    )
    assert appended.status_code == 201, appended.text


def test_builder_publish_validation_and_published_immutability(
    client: TestClient, create_user
) -> None:
    workspace = create_workspace(client, create_user)
    empty_publish = client.post(f"/admin/rubrics/{workspace['rubric']['id']}/publish")
    assert empty_publish.status_code == 422
    assert "at least one criterion" in empty_publish.text

    criterion = client.post(
        criterion_url(workspace),
        json={
            "name": "Rationale",
            "display_order": 0,
            "criterion_type": "text",
            "configuration": {"is_final_rationale": True},
        },
    )
    assert criterion.status_code == 201, criterion.text
    published = client.post(f"/admin/rubrics/{workspace['rubric']['id']}/publish")
    assert published.status_code == 200, published.text

    assert (
        client.patch(
            f"/admin/projects/{workspace['project']['id']}/rubrics/{workspace['rubric']['id']}",
            json={"name": "Changed"},
        ).status_code
        == 409
    )
    assert (
        client.patch(
            f"{criterion_url(workspace)}/{criterion.json()['id']}",
            json={"name": "Changed"},
        ).status_code
        == 409
    )
    assert client.delete(f"{criterion_url(workspace)}/{criterion.json()['id']}").status_code == 409
    assert (
        client.post(
            f"{criterion_url(workspace)}/reorder",
            json={"criterion_ids": [criterion.json()["id"]]},
        ).status_code
        == 409
    )


def test_builder_authorization_and_cross_organization_access_are_isolated(
    client: TestClient, create_user
) -> None:
    first = create_workspace(client, create_user, suffix="first-builder")
    annotator = create_user(email="builder-annotator@example.com", username="builder-annotator")
    reviewer = create_user(
        email="builder-reviewer@example.com",
        username="builder-reviewer",
        role=UserRole.REVIEWER,
    )
    criterion_payload = {
        "name": "Blocked",
        "display_order": 0,
        "criterion_type": "boolean",
    }
    for user in (annotator, reviewer):
        client.cookies.clear()
        login(client, user.email)
        response = client.post(criterion_url(first), json=criterion_payload)
        assert response.status_code == 403

    client.cookies.clear()
    create_workspace(client, create_user, suffix="second-builder")
    foreign_list = client.get(criterion_url(first))
    foreign_update = client.patch(
        f"/admin/projects/{first['project']['id']}/rubrics/{first['rubric']['id']}",
        json={"name": "Cross-tenant change"},
    )
    assert foreign_list.status_code == foreign_update.status_code == 404
