import os
from collections.abc import Generator

os.environ.setdefault("JWT_SIGNING_SECRET", "test-only-signing-secret-that-is-at-least-32-bytes")
os.environ.setdefault("AUTH_COOKIE_SECURE", "false")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from rubricflow_api.database import Base, get_db
from rubricflow_api.main import app
from rubricflow_api.models import User, UserRole
from rubricflow_api.security import hash_password

engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)


@event.listens_for(engine, "connect")
def enable_sqlite_foreign_keys(dbapi_connection, connection_record) -> None:
    del connection_record
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)


@pytest.fixture(autouse=True)
def reset_database() -> Generator[None, None, None]:
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield


@pytest.fixture
def db() -> Generator[Session, None, None]:
    with TestingSession() as session:
        yield session


@pytest.fixture
def client(db: Session) -> Generator[TestClient, None, None]:
    def override_get_db() -> Generator[Session, None, None]:
        yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def create_user(db: Session):
    def factory(
        *,
        email: str,
        username: str,
        password: str = "CorrectHorseBattery1!",
        role: UserRole = UserRole.ANNOTATOR,
        is_active: bool = True,
    ) -> User:
        user = User(
            display_name=username.replace("-", " ").replace(".", " ").title(),
            email=email.casefold(),
            username=username.casefold(),
            password_hash=hash_password(password),
            role=role,
            is_active=is_active,
            is_verified=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user

    return factory
