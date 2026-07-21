from sqlalchemy import select
from sqlalchemy.orm import Session

from rubricflow_api import bootstrap_admin as bootstrap_module
from rubricflow_api.models import User, UserRole
from rubricflow_api.security import verify_password


def test_admin_bootstrap_is_idempotent(db: Session, monkeypatch) -> None:
    monkeypatch.setattr(bootstrap_module, "SessionLocal", lambda: db)
    monkeypatch.setattr(bootstrap_module.settings, "admin_bootstrap_email", "ADMIN@Example.com")
    monkeypatch.setattr(bootstrap_module.settings, "admin_bootstrap_username", "Main.Admin")
    from pydantic import SecretStr

    monkeypatch.setattr(
        bootstrap_module.settings, "admin_bootstrap_password", SecretStr("BootstrapPassword1!")
    )

    assert bootstrap_module.bootstrap_admin() is True
    assert bootstrap_module.bootstrap_admin() is False
    users = db.scalars(select(User)).all()
    assert len(users) == 1
    assert users[0].role is UserRole.ADMIN
    assert users[0].email == "admin@example.com"
    assert verify_password("BootstrapPassword1!", users[0].password_hash)
