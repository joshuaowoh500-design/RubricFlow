from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from rubricflow_api.domain_models import MembershipRole, ProjectMembershipRole
from rubricflow_api.models import UserRole
from rubricflow_api.security import normalize_email, normalize_username

USERNAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]{2,63}$")


class StrictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoginRequest(StrictRequest):
    email: EmailStr
    password: str = Field(min_length=1, max_length=1024)

    @field_validator("email", mode="after")
    @classmethod
    def normalize_email_value(cls, value: EmailStr) -> str:
        return normalize_email(str(value))


class AnnotatorCreate(StrictRequest):
    email: EmailStr
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=12, max_length=1024)

    @field_validator("email", mode="after")
    @classmethod
    def normalize_email_value(cls, value: EmailStr) -> str:
        return normalize_email(str(value))

    @field_validator("username")
    @classmethod
    def normalize_username_value(cls, value: str) -> str:
        normalized = normalize_username(value)
        if not USERNAME_PATTERN.fullmatch(normalized):
            raise ValueError(
                "Username may contain lowercase letters, numbers, dots, underscores, and hyphens"
            )
        return normalized


class WorkforceUserCreate(AnnotatorCreate):
    display_name: str = Field(min_length=2, max_length=160)
    role: UserRole
    organization_id: uuid.UUID

    @field_validator("display_name")
    @classmethod
    def normalize_display_name(cls, value: str) -> str:
        return " ".join(value.split())


class WorkforceUserUpdate(StrictRequest):
    display_name: str | None = Field(default=None, min_length=2, max_length=160)
    email: EmailStr | None = None
    username: str | None = Field(default=None, min_length=3, max_length=64)

    @field_validator("display_name")
    @classmethod
    def normalize_optional_display_name(cls, value: str | None) -> str | None:
        return " ".join(value.split()) if value is not None else None

    @field_validator("email", mode="after")
    @classmethod
    def normalize_optional_email(cls, value: EmailStr | None) -> str | None:
        return normalize_email(str(value)) if value is not None else None

    @field_validator("username")
    @classmethod
    def normalize_optional_username(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = normalize_username(value)
        if not USERNAME_PATTERN.fullmatch(normalized):
            raise ValueError(
                "Username may contain lowercase letters, numbers, dots, underscores, and hyphens"
            )
        return normalized

    @model_validator(mode="after")
    def require_change(self) -> WorkforceUserUpdate:
        if all(value is None for value in (self.display_name, self.email, self.username)):
            raise ValueError("At least one user field must be supplied")
        return self


class UserRoleUpdate(StrictRequest):
    role: UserRole


class WorkforceOrganizationMembership(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    organization_name: str
    membership_role: MembershipRole
    is_active: bool


class WorkforceProjectMembership(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    project_id: uuid.UUID
    project_name: str
    project_role: ProjectMembershipRole
    is_active: bool


class WorkforceUserResponse(BaseModel):
    id: uuid.UUID
    display_name: str
    email: EmailStr
    username: str
    role: UserRole
    account_status: Literal["active", "inactive", "removed"]
    is_active: bool
    is_verified: bool
    created_at: datetime
    updated_at: datetime
    last_login_at: datetime | None
    organization_memberships: list[WorkforceOrganizationMembership]
    project_memberships: list[WorkforceProjectMembership]


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    display_name: str
    email: EmailStr
    username: str
    role: UserRole
    is_active: bool
    is_verified: bool
    created_at: datetime
    updated_at: datetime
    last_login_at: datetime | None


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserResponse


class UserStatusUpdate(StrictRequest):
    is_active: bool


class MessageResponse(BaseModel):
    message: str
