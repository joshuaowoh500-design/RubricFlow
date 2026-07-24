from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Cookie, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import select, update

from rubricflow_api.audit import record_audit_event
from rubricflow_api.config import settings
from rubricflow_api.dependencies import CurrentUser, DbSession
from rubricflow_api.models import RefreshToken, User, UserRole
from rubricflow_api.rate_limit import LoginRateLimiter
from rubricflow_api.schemas import AuthResponse, LoginRequest, MessageResponse, UserResponse
from rubricflow_api.security import (
    DUMMY_PASSWORD_HASH,
    create_access_token,
    generate_refresh_token,
    hash_refresh_token,
    refresh_expiry,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["authentication"])
ANNOTATOR_IDLE_TIMEOUT = timedelta(minutes=10)
login_limiter = LoginRateLimiter(
    settings.login_rate_limit_attempts, settings.login_rate_limit_window_seconds
)


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _set_auth_cookies(response: Response, access_token: str, refresh_token: str) -> None:
    common = {
        "httponly": True,
        "secure": settings.auth_cookie_secure,
        "samesite": "lax",
        "path": "/",
    }
    response.set_cookie(
        "access_token", access_token, max_age=settings.access_token_minutes * 60, **common
    )
    response.set_cookie(
        "refresh_token", refresh_token, max_age=settings.refresh_token_days * 86400, **common
    )


def _clear_auth_cookies(response: Response) -> None:
    response.delete_cookie("access_token", path="/")
    response.delete_cookie("refresh_token", path="/")


def _invalid_session_response(detail: str = "Invalid session") -> JSONResponse:
    response = JSONResponse(
        status_code=status.HTTP_401_UNAUTHORIZED,
        content={"detail": detail},
    )
    _clear_auth_cookies(response)
    return response


def _revoke_family(db: DbSession, family_id: uuid.UUID, now: datetime) -> None:
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )


def _annotator_idle_expired(token: RefreshToken, now: datetime) -> bool:
    if token.user.role is not UserRole.ANNOTATOR:
        return False
    idle_deadline = _as_utc(token.last_activity_at) + ANNOTATOR_IDLE_TIMEOUT
    return idle_deadline <= now


def _expire_idle_family(
    db: DbSession,
    token: RefreshToken,
    request: Request,
    now: datetime,
) -> JSONResponse:
    _revoke_family(db, token.family_id, now)
    record_audit_event(
        db,
        "annotator_idle_timeout",
        False,
        user_id=token.user_id,
        ip_address=_client_ip(request),
        details={"refresh_token_family_id": str(token.family_id)},
    )
    db.commit()
    return _invalid_session_response("Session expired due to inactivity")


def _create_refresh_record(
    db: DbSession,
    user: User,
    *,
    family_id: uuid.UUID | None = None,
    last_activity_at: datetime | None = None,
) -> tuple[str, RefreshToken]:
    raw_token = generate_refresh_token()
    record = RefreshToken(
        user_id=user.id,
        family_id=family_id or uuid.uuid4(),
        token_hash=hash_refresh_token(raw_token),
        expires_at=refresh_expiry(),
        last_activity_at=last_activity_at or datetime.now(UTC),
    )
    db.add(record)
    db.flush()
    return raw_token, record


def _auth_response(user: User, access_token: str) -> AuthResponse:
    return AuthResponse(
        access_token=access_token,
        expires_in=settings.access_token_minutes * 60,
        user=UserResponse.model_validate(user),
    )


@router.post("/login", response_model=AuthResponse)
def login(
    payload: LoginRequest, request: Request, response: Response, db: DbSession
) -> AuthResponse:
    ip_address = _client_ip(request)
    rate_key = f"{ip_address or 'unknown'}:{payload.email}"
    if not login_limiter.check(rate_key):
        record_audit_event(
            db, "login_failed", False, ip_address=ip_address, details={"reason": "rate_limited"}
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Too many login attempts"
        )

    user = db.scalar(select(User).where(User.email == str(payload.email)))
    password_valid = verify_password(
        payload.password, user.password_hash if user is not None else DUMMY_PASSWORD_HASH
    )
    if user is None or not password_valid or not user.is_active:
        record_audit_event(
            db,
            "login_failed",
            False,
            user_id=user.id if user else None,
            ip_address=ip_address,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password"
        )

    login_limiter.reset(rate_key)
    user.last_login_at = datetime.now(UTC)
    refresh_token, _ = _create_refresh_record(db, user)
    access_token = create_access_token(user.id, user.role.value)
    record_audit_event(db, "login_success", True, user_id=user.id, ip_address=ip_address)
    db.commit()
    db.refresh(user)
    _set_auth_cookies(response, access_token, refresh_token)
    return _auth_response(user, access_token)


@router.post("/refresh", response_model=AuthResponse)
def refresh(
    request: Request,
    response: Response,
    db: DbSession,
    refresh_token: Annotated[str | None, Cookie()] = None,
) -> AuthResponse | Response:
    if refresh_token is None:
        return _invalid_session_response()

    token_hash = hash_refresh_token(refresh_token)
    token = db.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == token_hash).with_for_update()
    )
    now = datetime.now(UTC)
    if token is None:
        record_audit_event(db, "token_refresh", False, ip_address=_client_ip(request))
        db.commit()
        return _invalid_session_response()

    if token.revoked_at is not None:
        _revoke_family(db, token.family_id, now)
        record_audit_event(
            db,
            "token_reuse_detected",
            False,
            user_id=token.user_id,
            ip_address=_client_ip(request),
        )
        db.commit()
        return _invalid_session_response()

    if _as_utc(token.expires_at) <= now or not token.user.is_active:
        _revoke_family(db, token.family_id, now)
        record_audit_event(
            db, "token_refresh", False, user_id=token.user_id, ip_address=_client_ip(request)
        )
        db.commit()
        return _invalid_session_response()

    if _annotator_idle_expired(token, now):
        return _expire_idle_family(db, token, request, now)

    token.revoked_at = now
    token.last_used_at = now
    new_raw_token, replacement = _create_refresh_record(
        db,
        token.user,
        family_id=token.family_id,
        last_activity_at=_as_utc(token.last_activity_at),
    )
    token.replaced_by_id = replacement.id
    access_token = create_access_token(token.user.id, token.user.role.value)
    record_audit_event(
        db, "token_refresh", True, user_id=token.user_id, ip_address=_client_ip(request)
    )
    db.commit()
    db.refresh(token.user)
    _set_auth_cookies(response, access_token, new_raw_token)
    return _auth_response(token.user, access_token)


@router.post("/activity", response_model=MessageResponse)
def continue_annotator_session(
    request: Request,
    db: DbSession,
    user: CurrentUser,
    refresh_token: Annotated[str | None, Cookie()] = None,
) -> MessageResponse | Response:
    if refresh_token is None:
        return _invalid_session_response()

    presented_token = db.scalar(
        select(RefreshToken)
        .where(RefreshToken.token_hash == hash_refresh_token(refresh_token))
        .with_for_update()
    )
    now = datetime.now(UTC)
    if (
        presented_token is None
        or presented_token.user_id != user.id
        or _as_utc(presented_token.expires_at) <= now
        or not presented_token.user.is_active
    ):
        if presented_token is not None:
            _revoke_family(db, presented_token.family_id, now)
            db.commit()
        return _invalid_session_response()

    if user.role is not UserRole.ANNOTATOR:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Annotator session activity is not enabled for this role",
        )

    token = presented_token
    if token.revoked_at is not None:
        if token.replaced_by_id is None:
            _revoke_family(db, token.family_id, now)
            db.commit()
            return _invalid_session_response()
        active_token = db.scalar(
            select(RefreshToken)
            .where(
                RefreshToken.family_id == token.family_id,
                RefreshToken.revoked_at.is_(None),
            )
            .with_for_update()
        )
        if active_token is None:
            return _invalid_session_response()
        token = active_token

    if _annotator_idle_expired(token, now):
        return _expire_idle_family(db, token, request, now)

    db.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == token.family_id, RefreshToken.revoked_at.is_(None))
        .values(last_activity_at=now)
    )
    db.commit()
    return MessageResponse(message="Session activity recorded")


@router.post("/logout", response_model=MessageResponse)
def logout(
    request: Request,
    response: Response,
    db: DbSession,
    refresh_token: Annotated[str | None, Cookie()] = None,
) -> MessageResponse:
    user_id = None
    if refresh_token:
        token = db.scalar(
            select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(refresh_token))
        )
        if token is not None:
            user_id = token.user_id
            _revoke_family(db, token.family_id, datetime.now(UTC))
    record_audit_event(db, "logout", True, user_id=user_id, ip_address=_client_ip(request))
    db.commit()
    _clear_auth_cookies(response)
    return MessageResponse(message="Logged out")


@router.get("/me", response_model=UserResponse)
def me(user: CurrentUser) -> User:
    return user
