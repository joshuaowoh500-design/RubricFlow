from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from rubricflow_api.models import AuditLog, RefreshToken, UserRole


def login(client: TestClient, email: str, password: str = "CorrectHorseBattery1!"):
    return client.post("/auth/login", json={"email": email, "password": password})


def test_successful_login_and_me(client: TestClient, create_user) -> None:
    user = create_user(email="person@example.com", username="person")

    response = login(client, "PERSON@EXAMPLE.COM")

    assert response.status_code == 200
    assert response.json()["user"]["id"] == str(user.id)
    assert response.json()["user"]["role"] == "annotator"
    assert "password_hash" not in response.text
    assert client.cookies.get("refresh_token")
    assert client.cookies.get("access_token")
    assert client.get("/auth/me").status_code == 200


def test_failed_login_is_generic_and_audited(client: TestClient, db: Session, create_user) -> None:
    create_user(email="person@example.com", username="person")

    response = login(client, "person@example.com", "incorrect-password")

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid email or password"
    audit = db.scalar(select(AuditLog).where(AuditLog.event_type == "login_failed"))
    assert audit is not None and audit.success is False


def test_inactive_account_rejected(client: TestClient, create_user) -> None:
    create_user(email="inactive@example.com", username="inactive", is_active=False)

    response = login(client, "inactive@example.com")

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid email or password"


def test_login_rate_limit(client: TestClient) -> None:
    responses = [login(client, "rate-limit@example.com", "wrong") for _ in range(6)]

    assert [response.status_code for response in responses[:5]] == [401] * 5
    assert responses[5].status_code == 429


def test_refresh_rotation_and_reuse_revokes_family(
    client: TestClient, db: Session, create_user
) -> None:
    create_user(email="person@example.com", username="person")
    assert login(client, "person@example.com").status_code == 200
    first_refresh = client.cookies.get("refresh_token")

    rotated = client.post("/auth/refresh")
    second_refresh = client.cookies.get("refresh_token")

    assert rotated.status_code == 200
    assert first_refresh and second_refresh and first_refresh != second_refresh
    stored_tokens = db.scalars(select(RefreshToken)).all()
    assert all(token.token_hash not in {first_refresh, second_refresh} for token in stored_tokens)
    client.cookies.set("refresh_token", first_refresh)
    reused = client.post("/auth/refresh")
    assert reused.status_code == 401
    tokens = db.scalars(select(RefreshToken)).all()
    assert len(tokens) == 2
    assert all(token.revoked_at is not None for token in tokens)


def test_revoked_token_rejected(client: TestClient, db: Session, create_user) -> None:
    create_user(email="person@example.com", username="person")
    assert login(client, "person@example.com").status_code == 200
    raw_refresh = client.cookies.get("refresh_token")
    token = db.scalar(select(RefreshToken))
    assert token is not None
    token.revoked_at = datetime.now(UTC)
    db.commit()
    client.cookies.set("refresh_token", raw_refresh)

    assert client.post("/auth/refresh").status_code == 401


def test_annotator_activity_updates_idle_clock(
    client: TestClient, db: Session, create_user
) -> None:
    create_user(email="person@example.com", username="person")
    assert login(client, "person@example.com").status_code == 200
    token = db.scalar(select(RefreshToken))
    assert token is not None
    prior_activity = datetime.now(UTC) - timedelta(minutes=9)
    token.last_activity_at = prior_activity
    db.commit()

    response = client.post("/auth/activity")

    assert response.status_code == 200
    db.refresh(token)
    assert token.last_activity_at.replace(tzinfo=UTC) > prior_activity


def test_annotator_activity_tolerates_concurrent_refresh_rotation(
    client: TestClient, db: Session, create_user
) -> None:
    create_user(email="person@example.com", username="person")
    assert login(client, "person@example.com").status_code == 200
    first_refresh = client.cookies.get("refresh_token")
    assert first_refresh
    assert client.post("/auth/refresh").status_code == 200
    replacement_refresh = client.cookies.get("refresh_token")
    assert replacement_refresh and replacement_refresh != first_refresh

    client.cookies.set("refresh_token", first_refresh)
    response = client.post("/auth/activity")

    assert response.status_code == 200
    active_tokens = db.scalars(select(RefreshToken).where(RefreshToken.revoked_at.is_(None))).all()
    assert len(active_tokens) == 1
    client.cookies.set("refresh_token", replacement_refresh)


def test_background_requests_and_refresh_do_not_extend_annotator_activity(
    client: TestClient, db: Session, create_user
) -> None:
    create_user(email="person@example.com", username="person")
    assert login(client, "person@example.com").status_code == 200
    token = db.scalar(select(RefreshToken))
    assert token is not None
    prior_activity = datetime.now(UTC) - timedelta(minutes=5)
    token.last_activity_at = prior_activity
    db.commit()

    assert client.get("/auth/me").status_code == 200
    db.refresh(token)
    assert token.last_activity_at.replace(tzinfo=UTC) == prior_activity

    assert client.post("/auth/refresh").status_code == 200
    active_token = db.scalar(select(RefreshToken).where(RefreshToken.revoked_at.is_(None)))
    assert active_token is not None
    assert active_token.last_activity_at.replace(tzinfo=UTC) == prior_activity


def test_annotator_refresh_after_idle_timeout_revokes_family_and_clears_cookies(
    client: TestClient, db: Session, create_user
) -> None:
    annotator = create_user(email="person@example.com", username="person")
    assert login(client, annotator.email).status_code == 200
    assert client.post("/auth/refresh").status_code == 200
    raw_refresh = client.cookies.get("refresh_token")
    tokens_before_expiry = db.scalars(select(RefreshToken)).all()
    token = next(stored for stored in tokens_before_expiry if stored.revoked_at is None)
    assert raw_refresh and len(tokens_before_expiry) == 2
    token.last_activity_at = datetime.now(UTC) - timedelta(minutes=11)
    db.commit()

    response = client.post("/auth/refresh")

    assert response.status_code == 401
    assert response.json()["detail"] == "Session expired due to inactivity"
    assert client.cookies.get("access_token") is None
    assert client.cookies.get("refresh_token") is None
    tokens = db.scalars(select(RefreshToken).where(RefreshToken.family_id == token.family_id)).all()
    assert tokens and all(stored.revoked_at is not None for stored in tokens)
    audit = db.scalar(select(AuditLog).where(AuditLog.event_type == "annotator_idle_timeout"))
    assert audit is not None and audit.user_id == annotator.id

    client.cookies.set("refresh_token", raw_refresh)
    assert client.post("/auth/refresh").status_code == 401


def test_annotator_activity_after_idle_timeout_revokes_token_family(
    client: TestClient, db: Session, create_user
) -> None:
    create_user(email="person@example.com", username="person")
    assert login(client, "person@example.com").status_code == 200
    token = db.scalar(select(RefreshToken))
    assert token is not None
    token.last_activity_at = datetime.now(UTC) - timedelta(minutes=11)
    db.commit()

    response = client.post("/auth/activity")

    assert response.status_code == 401
    db.refresh(token)
    assert token.revoked_at is not None
    assert client.cookies.get("refresh_token") is None


@pytest.mark.parametrize("role", [UserRole.ADMIN, UserRole.REVIEWER])
def test_non_annotator_refresh_lifecycle_has_no_idle_timeout(
    client: TestClient, db: Session, create_user, role: UserRole
) -> None:
    user = create_user(
        email=f"{role.value}@example.com",
        username=role.value,
        role=role,
    )
    assert login(client, user.email).status_code == 200
    token = db.scalar(select(RefreshToken))
    assert token is not None
    token.last_activity_at = datetime.now(UTC) - timedelta(days=1)
    db.commit()

    assert client.post("/auth/refresh").status_code == 200
    assert client.post("/auth/activity").status_code == 403


def test_logout_revokes_refresh_token(client: TestClient, db: Session, create_user) -> None:
    create_user(email="person@example.com", username="person")
    assert login(client, "person@example.com").status_code == 200

    response = client.post("/auth/logout")

    assert response.status_code == 200
    token = db.scalar(select(RefreshToken))
    assert token is not None and token.revoked_at is not None


def test_role_protected_endpoints(client: TestClient, create_user) -> None:
    create_user(email="annotator@example.com", username="annotator")
    assert login(client, "annotator@example.com").status_code == 200
    assert client.get("/annotator/me").status_code == 200
    assert (
        client.post(
            "/admin/annotators",
            json={
                "email": "another@example.com",
                "username": "another",
                "password": "AnotherSecurePass1!",
            },
        ).status_code
        == 403
    )

    client.cookies.clear()
    create_user(email="admin@example.com", username="admin", role=UserRole.ADMIN)
    assert login(client, "admin@example.com").status_code == 200
    assert client.get("/annotator/me").status_code == 403


def test_admin_creates_annotator_and_duplicates_are_rejected(
    client: TestClient, db: Session, create_user
) -> None:
    create_user(email="admin@example.com", username="admin", role=UserRole.ADMIN)
    assert login(client, "admin@example.com").status_code == 200
    payload = {
        "email": "  NEW@Example.COM ",
        "username": "New.User",
        "password": "AnotherSecurePass1!",
    }

    created = client.post("/admin/annotators", json=payload)
    duplicate_email = client.post(
        "/admin/annotators",
        json={**payload, "username": "different"},
    )
    duplicate_username = client.post(
        "/admin/annotators",
        json={**payload, "email": "different@example.com"},
    )

    assert created.status_code == 201
    assert created.json()["role"] == "annotator"
    assert created.json()["email"] == "new@example.com"
    assert created.json()["username"] == "new.user"
    assert duplicate_email.status_code == 409
    assert duplicate_username.status_code == 409
    assert db.scalar(select(AuditLog).where(AuditLog.event_type == "annotator_created"))

    attempted_admin = client.post(
        "/admin/annotators",
        json={
            **payload,
            "email": "admin-two@example.com",
            "username": "admin.two",
            "role": "admin",
        },
    )
    assert attempted_admin.status_code == 422


def test_admin_deactivates_account_and_event_is_audited(
    client: TestClient, db: Session, create_user
) -> None:
    admin = create_user(email="admin@example.com", username="admin", role=UserRole.ADMIN)
    annotator = create_user(email="person@example.com", username="person")
    assert login(client, annotator.email).status_code == 200
    client.cookies.clear()
    assert login(client, admin.email).status_code == 200
    organization = client.post(
        "/admin/organizations",
        json={"name": "Account lifecycle", "slug": "account-lifecycle"},
    )
    assert organization.status_code == 201
    membership = client.post(
        f"/admin/organizations/{organization.json()['id']}/members",
        json={"user_id": str(annotator.id), "membership_role": "annotator"},
    )
    assert membership.status_code == 201

    response = client.patch(f"/admin/users/{annotator.id}/status", json={"is_active": False})

    assert response.status_code == 200
    assert response.json()["is_active"] is False
    audit = db.scalar(select(AuditLog).where(AuditLog.event_type == "account_deactivated"))
    assert audit is not None and audit.success is True
    annotator_tokens = db.scalars(
        select(RefreshToken).where(RefreshToken.user_id == annotator.id)
    ).all()
    assert annotator_tokens and all(token.revoked_at is not None for token in annotator_tokens)
