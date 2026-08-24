from __future__ import annotations

from sqlalchemy import or_, select

from rubricflow_api.config import settings
from rubricflow_api.database import SessionLocal
from rubricflow_api.models import User, UserRole
from rubricflow_api.schemas import AnnotatorCreate
from rubricflow_api.security import hash_password, normalize_email, normalize_username


def bootstrap_admin() -> bool:
    if not (
        settings.admin_bootstrap_email
        and settings.admin_bootstrap_username
        and settings.admin_bootstrap_password
    ):
        raise RuntimeError(
            "ADMIN_BOOTSTRAP_EMAIL, ADMIN_BOOTSTRAP_USERNAME, and "
            "ADMIN_BOOTSTRAP_PASSWORD are required"
        )
    email = normalize_email(settings.admin_bootstrap_email)
    username = normalize_username(settings.admin_bootstrap_username)
    AnnotatorCreate(
        email=email,
        username=username,
        password=settings.admin_bootstrap_password.get_secret_value(),
    )

    with SessionLocal() as db:
        existing = db.scalar(
            select(User).where(or_(User.email == email, User.username == username))
        )
        if existing is not None:
            if (
                existing.email == email
                and existing.username == username
                and existing.role is UserRole.ADMIN
            ):
                return False
            raise RuntimeError("Bootstrap email or username is already assigned to another account")
        db.add(
            User(
                display_name=username.replace("-", " ").replace(".", " ").title(),
                email=email,
                username=username,
                password_hash=hash_password(settings.admin_bootstrap_password.get_secret_value()),
                role=UserRole.ADMIN,
                is_active=True,
                is_verified=True,
            )
        )
        db.commit()
        return True


def main() -> None:
    created = bootstrap_admin()
    print("Admin account created" if created else "Admin account already exists")


if __name__ == "__main__":
    main()
