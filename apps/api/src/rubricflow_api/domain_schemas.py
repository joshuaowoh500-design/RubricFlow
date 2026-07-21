from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from rubricflow_api.domain_models import (
    AssignmentStatus,
    BatchStatus,
    CriterionType,
    MembershipRole,
    ProjectStatus,
    ProjectType,
    TaskStatus,
)

slug_pattern = re.compile(r"^[a-z0-9][a-z0-9-]{1,78}[a-z0-9]$")


def normalize_slug(value: str) -> str:
    normalized = value.strip().casefold()
    if not slug_pattern.fullmatch(normalized):
        raise ValueError("Slug must contain lowercase letters, numbers, and hyphens")
    return normalized


def normalize_options(value: list[str] | None) -> list[str] | None:
    if value is None:
        return None
    cleaned = [option.strip() for option in value if option.strip()]
    if not cleaned or len(cleaned) != len(value) or len(cleaned) != len(set(cleaned)):
        raise ValueError("allowed_options must contain unique non-empty values")
    return cleaned


class StrictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Page[T](BaseModel):
    items: list[T]
    page: int
    page_size: int
    total: int
    pages: int


class OrganizationCreate(StrictRequest):
    name: str = Field(min_length=2, max_length=160)
    slug: str = Field(min_length=3, max_length=80)

    @field_validator("slug")
    @classmethod
    def validate_slug(cls, value: str) -> str:
        return normalize_slug(value)


class OrganizationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    slug: str
    is_active: bool
    created_at: datetime
    updated_at: datetime
    created_by_id: uuid.UUID


class MembershipCreate(StrictRequest):
    user_id: uuid.UUID
    membership_role: MembershipRole


class MembershipResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    organization_id: uuid.UUID
    user_id: uuid.UUID
    membership_role: MembershipRole
    is_active: bool
    created_at: datetime


class ProjectCreate(StrictRequest):
    name: str = Field(min_length=2, max_length=160)
    slug: str = Field(min_length=3, max_length=80)
    description: str | None = Field(default=None, max_length=5000)
    project_type: ProjectType

    @field_validator("slug")
    @classmethod
    def validate_slug(cls, value: str) -> str:
        return normalize_slug(value)


class ProjectStatusUpdate(StrictRequest):
    status: ProjectStatus


class ProjectResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    organization_id: uuid.UUID
    name: str
    slug: str
    description: str | None
    project_type: ProjectType
    status: ProjectStatus
    created_by_id: uuid.UUID
    created_at: datetime
    updated_at: datetime


class RubricCreate(StrictRequest):
    name: str = Field(min_length=2, max_length=160)
    description: str | None = Field(default=None, max_length=5000)
    version: int = Field(default=1, ge=1)


class RubricResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    organization_id: uuid.UUID
    project_id: uuid.UUID
    name: str
    description: str | None
    version: int
    is_active: bool
    created_by_id: uuid.UUID
    created_at: datetime
    updated_at: datetime


class CriterionCreate(StrictRequest):
    name: str = Field(min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=5000)
    display_order: int = Field(ge=0)
    criterion_type: CriterionType
    is_required: bool = True
    minimum_score: int | None = None
    maximum_score: int | None = None
    allowed_options: list[str] | None = None

    @field_validator("allowed_options")
    @classmethod
    def validate_options(cls, value: list[str] | None) -> list[str] | None:
        return normalize_options(value)

    @model_validator(mode="after")
    def validate_configuration(self):
        if (
            self.minimum_score is not None
            and self.maximum_score is not None
            and self.minimum_score > self.maximum_score
        ):
            raise ValueError("minimum_score cannot exceed maximum_score")
        return self


class CriterionUpdate(StrictRequest):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=5000)
    criterion_type: CriterionType | None = None
    is_required: bool | None = None
    minimum_score: int | None = None
    maximum_score: int | None = None
    allowed_options: list[str] | None = None

    @field_validator("allowed_options")
    @classmethod
    def validate_options(cls, value: list[str] | None) -> list[str] | None:
        return normalize_options(value)


class CriterionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    rubric_id: uuid.UUID
    name: str
    description: str | None
    display_order: int
    criterion_type: CriterionType
    is_required: bool
    minimum_score: int | None
    maximum_score: int | None
    allowed_options: list[str] | None
    created_at: datetime
    updated_at: datetime


class CriterionReorder(StrictRequest):
    criterion_ids: list[uuid.UUID] = Field(min_length=1)


class BatchCreate(StrictRequest):
    name: str = Field(min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=5000)
    status: BatchStatus = BatchStatus.DRAFT


class BatchResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    description: str | None
    status: BatchStatus
    created_by_id: uuid.UUID
    created_at: datetime
    updated_at: datetime


class TaskCreate(StrictRequest):
    batch_id: uuid.UUID | None = None
    external_id: str = Field(min_length=1, max_length=160)
    task_type: str = Field(min_length=1, max_length=80)
    source_payload: dict[str, Any]
    metadata: dict[str, Any] = Field(default_factory=dict)
    priority: int = Field(default=0, ge=0)


class BulkTaskCreate(StrictRequest):
    tasks: list[TaskCreate] = Field(min_length=1, max_length=1000)


class TaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    organization_id: uuid.UUID
    project_id: uuid.UUID
    batch_id: uuid.UUID | None
    external_id: str
    task_type: str
    source_payload: dict[str, Any]
    metadata: dict[str, Any] = Field(validation_alias="task_metadata")
    status: TaskStatus
    priority: int
    created_by_id: uuid.UUID
    created_at: datetime
    updated_at: datetime


class AssignmentCreate(StrictRequest):
    annotator_id: uuid.UUID
    expires_at: datetime | None = None

    @field_validator("expires_at")
    @classmethod
    def normalize_expiration(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("expires_at must include a timezone offset")
        return value.astimezone(UTC)


class BulkAssignmentItem(StrictRequest):
    task_id: uuid.UUID
    annotator_id: uuid.UUID
    expires_at: datetime | None = None

    @field_validator("expires_at")
    @classmethod
    def normalize_expiration(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("expires_at must include a timezone offset")
        return value.astimezone(UTC)


class BulkAssignmentCreate(StrictRequest):
    assignments: list[BulkAssignmentItem] = Field(min_length=1, max_length=1000)


class AssignmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    task_id: uuid.UUID
    annotator_id: uuid.UUID
    assigned_by_id: uuid.UUID
    status: AssignmentStatus
    assigned_at: datetime
    started_at: datetime | None
    submitted_at: datetime | None
    expires_at: datetime | None
    created_at: datetime
    updated_at: datetime


class AssignmentQueueItem(AssignmentResponse):
    project_id: uuid.UUID
    project_name: str
    external_id: str
    priority: int


class AssignedTaskDetail(BaseModel):
    assignment: AssignmentResponse
    task: TaskResponse
    project: ProjectResponse
