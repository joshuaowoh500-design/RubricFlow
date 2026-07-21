from datetime import UTC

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
    from datetime import datetime

    token.revoked_at = datetime.now(UTC)
    db.commit()
    client.cookies.set("refresh_token", raw_refresh)

    assert client.post("/auth/refresh").status_code == 401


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

    response = client.patch(f"/admin/users/{annotator.id}/status", json={"is_active": False})

    assert response.status_code == 200
    assert response.json()["is_active"] is False
    audit = db.scalar(select(AuditLog).where(AuditLog.event_type == "account_deactivated"))
    assert audit is not None and audit.success is True
    annotator_tokens = db.scalars(
        select(RefreshToken).where(RefreshToken.user_id == annotator.id)
    ).all()
    assert annotator_tokens and all(token.revoked_at is not None for token in annotator_tokens)
