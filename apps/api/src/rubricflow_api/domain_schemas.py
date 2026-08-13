from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from rubricflow_api.domain_models import (
    AssignmentStatus,
    BatchStatus,
    CompletionPolicy,
    CriterionType,
    MembershipRole,
    ProjectMembershipRole,
    ProjectStatus,
    ProjectType,
    RubricStatus,
    TaskStatus,
    TaskType,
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


def ensure_criterion_configuration(
    criterion_type: CriterionType,
    minimum_score: int | None,
    maximum_score: int | None,
    allowed_options: list[str] | None,
    configuration: dict[str, Any],
) -> None:
    from rubricflow_api.evaluation_schemas import CriterionConfiguration

    configured = CriterionConfiguration.model_validate(configuration)
    option_set = set(allowed_options or [])
    if minimum_score is not None and maximum_score is not None and minimum_score > maximum_score:
        raise ValueError("minimum_score cannot exceed maximum_score")
    if criterion_type is CriterionType.NUMERIC_SCORE:
        if allowed_options is not None:
            raise ValueError("Numeric criteria cannot define allowed_options")
    elif minimum_score is not None or maximum_score is not None:
        raise ValueError("Score bounds require a numeric criterion")
    if criterion_type in (CriterionType.SINGLE_SELECT, CriterionType.MULTI_SELECT):
        if not option_set:
            raise ValueError("Select criteria require allowed_options")
        referenced_options = set(configured.comment_required_options) | set(
            configured.exclusive_options
        )
        if not referenced_options <= option_set:
            raise ValueError("Criterion configuration references an option that is not allowed")
        if configured.max_selected is not None and configured.max_selected > len(option_set):
            raise ValueError("max_selected cannot exceed the number of allowed options")
        if criterion_type is CriterionType.SINGLE_SELECT and configured.max_selected is not None:
            raise ValueError("max_selected requires a multi-select criterion")
        if criterion_type is CriterionType.SINGLE_SELECT and configured.exclusive_options:
            raise ValueError("Exclusive options require a multi-select criterion")
    elif allowed_options is not None:
        raise ValueError("allowed_options require a select criterion")
    elif configured.comment_required_options or configured.exclusive_options:
        raise ValueError("Option rules require a select criterion")
    if criterion_type is not CriterionType.MULTI_SELECT and configured.max_selected is not None:
        raise ValueError("max_selected requires a multi-select criterion")
    if criterion_type is CriterionType.REJECTION_REASON and configured.render_as not in (
        None,
        "normal",
    ):
        raise ValueError("Rejection reason render_as must be normal when specified")
    if (
        criterion_type
        not in (
            CriterionType.SINGLE_SELECT,
            CriterionType.MULTI_SELECT,
            CriterionType.REJECTION_REASON,
        )
        and configured.render_as is not None
    ):
        raise ValueError("render_as requires a select or rejection reason criterion")
    if configured.is_final_rationale and criterion_type is not CriterionType.TEXT:
        raise ValueError("Final rationale configuration requires a text criterion")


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


class MembershipRoleUpdate(StrictRequest):
    membership_role: MembershipRole


class ProjectMembershipCreate(StrictRequest):
    user_id: uuid.UUID
    project_role: ProjectMembershipRole


class ProjectMembershipRoleUpdate(StrictRequest):
    project_role: ProjectMembershipRole


class ProjectMembershipResponse(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    project_id: uuid.UUID
    user_id: uuid.UUID
    display_name: str
    username: str
    email: str
    account_role: str
    project_role: ProjectMembershipRole
    account_status: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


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


class ProjectSettingsUpdate(StrictRequest):
    required_annotations_per_task: int = Field(ge=1)
    review_required: bool
    completion_policy: CompletionPolicy
    rejected_evaluations_count_as_valid: bool


class ProjectResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    organization_id: uuid.UUID
    name: str
    slug: str
    description: str | None
    project_type: ProjectType
    status: ProjectStatus
    required_annotations_per_task: int
    review_required: bool
    completion_policy: CompletionPolicy
    rejected_evaluations_count_as_valid: bool
    created_by_id: uuid.UUID
    created_at: datetime
    updated_at: datetime


class ProjectReadinessItem(BaseModel):
    key: str
    label: str
    complete: bool
    required: bool
    detail: str
    action: str


class ProjectReadinessResponse(BaseModel):
    project_id: uuid.UUID
    status: ProjectStatus
    ready_to_activate: bool
    blocking_reasons: list[str]
    activation_blocking_reasons: list[str]
    allowed_transitions: list[ProjectStatus]
    active_annotators: int
    active_reviewers: int
    published_rubrics: int
    task_count: int
    assignment_ready_task_count: int
    items: list[ProjectReadinessItem]


class RubricCreate(StrictRequest):
    name: str = Field(min_length=2, max_length=160)
    description: str | None = Field(default=None, max_length=5000)
    version: int = Field(default=1, ge=1)
    instructions: dict[str, Any] = Field(default_factory=dict)

    @field_validator("instructions")
    @classmethod
    def validate_instructions(cls, value: dict[str, Any]) -> dict[str, Any]:
        from rubricflow_api.evaluation_schemas import InstructionSnapshot

        return InstructionSnapshot.model_validate(value).model_dump(mode="json")


class RubricUpdate(StrictRequest):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    description: str | None = Field(default=None, max_length=5000)
    instructions: dict[str, Any] | None = None

    @field_validator("instructions")
    @classmethod
    def validate_instructions(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        if value is None:
            return None
        from rubricflow_api.evaluation_schemas import InstructionSnapshot

        return InstructionSnapshot.model_validate(value).model_dump(mode="json")

    @model_validator(mode="after")
    def reject_null_required_fields(self):
        for field_name in ("name", "instructions"):
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null")
        return self


class RubricResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    organization_id: uuid.UUID
    project_id: uuid.UUID
    name: str
    description: str | None
    instructions: dict[str, Any]
    version: int
    status: RubricStatus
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
    configuration: dict[str, Any] = Field(default_factory=dict)

    @field_validator("configuration")
    @classmethod
    def validate_configuration_fields(cls, value: dict[str, Any]) -> dict[str, Any]:
        from rubricflow_api.evaluation_schemas import CriterionConfiguration

        return CriterionConfiguration.model_validate(value).model_dump(mode="json")

    @field_validator("allowed_options")
    @classmethod
    def validate_options(cls, value: list[str] | None) -> list[str] | None:
        return normalize_options(value)

    @model_validator(mode="after")
    def validate_configuration(self):
        ensure_criterion_configuration(
            self.criterion_type,
            self.minimum_score,
            self.maximum_score,
            self.allowed_options,
            self.configuration,
        )
        return self


class CriterionUpdate(StrictRequest):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=5000)
    criterion_type: CriterionType | None = None
    is_required: bool | None = None
    minimum_score: int | None = None
    maximum_score: int | None = None
    allowed_options: list[str] | None = None
    configuration: dict[str, Any] | None = None

    @field_validator("configuration")
    @classmethod
    def validate_configuration_fields(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        if value is None:
            return None
        from rubricflow_api.evaluation_schemas import CriterionConfiguration

        return CriterionConfiguration.model_validate(value).model_dump(mode="json")

    @field_validator("allowed_options")
    @classmethod
    def validate_options(cls, value: list[str] | None) -> list[str] | None:
        return normalize_options(value)

    @model_validator(mode="after")
    def reject_null_required_fields(self):
        for field_name in ("name", "criterion_type", "is_required", "configuration"):
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null")
        return self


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
    configuration: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class CriterionReorder(StrictRequest):
    criterion_ids: list[uuid.UUID] = Field(min_length=1)


class BatchCreate(StrictRequest):
    name: str = Field(min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=5000)
    status: BatchStatus = BatchStatus.DRAFT

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Batch name cannot be blank")
        return cleaned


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
    task_count: int = 0


class SourceConfiguration(StrictRequest):
    source_name: str | None = Field(default=None, max_length=160)
    source_reference: str | None = Field(default=None, max_length=500)
    language: str | None = Field(default=None, max_length=35)

    @field_validator("source_name", "source_reference", "language")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


def validate_task_configuration(task_type: TaskType, source_payload: dict[str, Any]) -> None:
    from rubricflow_api.evaluation_schemas import MediaConfiguration, MediaLayout, MediaType

    media_value = source_payload.get("media")
    if media_value is None:
        # Existing text inventory predates the structured media envelope. Accept
        # only its known text keys, and only when they contain meaningful text.
        if task_type is TaskType.TEXT and any(
            isinstance(source_payload.get(key), str) and source_payload[key].strip()
            for key in ("text", "prompt", "input", "response", "content")
        ):
            return
        raise ValueError("Text tasks require non-blank text content")
    media = MediaConfiguration.model_validate(media_value)
    source = source_payload.get("source")
    if source is not None:
        SourceConfiguration.model_validate(source)
    items = media.items
    item_types = [item.media_type for item in items]
    if task_type is TaskType.TEXT:
        if len(items) != 1 or item_types != [MediaType.TEXT]:
            raise ValueError("Text tasks require exactly one text item")
    elif task_type in (TaskType.IMAGE, TaskType.AUDIO, TaskType.VIDEO):
        required_type = MediaType(task_type.value)
        if len(items) != 1 or item_types != [required_type]:
            raise ValueError(
                f"{task_type.value.title()} tasks require exactly one {task_type.value} item"
            )
    elif task_type is TaskType.MULTIMODAL:
        if len(items) < 2 or len(set(item_types)) < 2:
            raise ValueError("Multimodal tasks require at least two items of different media types")
    elif task_type is TaskType.TRANSLATION:
        if (
            len(items) != 2
            or any(item.media_type is not MediaType.TEXT for item in items)
            or {item.role for item in items} != {"source", "translation"}
            or any(not item.language for item in items)
        ):
            raise ValueError(
                "Translation tasks require source and translation text items with languages"
            )
    elif task_type is TaskType.PREFERENCE_COMPARISON:
        candidates = [item for item in items if item.role in {"candidate_a", "candidate_b"}]
        if (
            media.layout is not MediaLayout.PREFERENCE_PAIR
            or len(candidates) != 2
            or {item.role for item in candidates} != {"candidate_a", "candidate_b"}
        ):
            raise ValueError(
                "Preference comparison tasks require a preference_pair layout "
                "and candidate_a and candidate_b items"
            )


class TaskCreate(StrictRequest):
    batch_id: uuid.UUID | None = None
    external_id: str = Field(min_length=1, max_length=160)
    task_type: TaskType
    source_payload: dict[str, Any]
    metadata: dict[str, Any] = Field(default_factory=dict)
    priority: int = Field(default=0, ge=0)

    @field_validator("external_id")
    @classmethod
    def normalize_external_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("external_id cannot be blank")
        return cleaned

    @model_validator(mode="after")
    def validate_configuration(self):
        validate_task_configuration(self.task_type, self.source_payload)
        return self


class TaskUpdate(StrictRequest):
    external_id: str = Field(min_length=1, max_length=160)
    task_type: TaskType
    source_payload: dict[str, Any]
    metadata: dict[str, Any] = Field(default_factory=dict)
    priority: int = Field(default=0, ge=0)
    batch_id: uuid.UUID | None = None

    @field_validator("external_id")
    @classmethod
    def normalize_external_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("external_id cannot be blank")
        return cleaned

    @model_validator(mode="after")
    def validate_configuration(self):
        validate_task_configuration(self.task_type, self.source_payload)
        return self


class BulkTaskCreate(StrictRequest):
    tasks: list[TaskCreate] = Field(min_length=1, max_length=1000)


class BatchWithTasksCreate(StrictRequest):
    name: str = Field(min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=5000)
    tasks: list[TaskCreate] = Field(min_length=1, max_length=1000)

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Batch name cannot be blank")
        return cleaned


class BatchWithTasksResponse(BaseModel):
    batch: BatchResponse
    tasks: list[TaskResponse]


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


class AdminAssignmentResponse(AssignmentResponse):
    project_id: uuid.UUID
    project_name: str
    task_external_id: str
    task_status: TaskStatus
    batch_id: uuid.UUID | None
    batch_name: str | None
    annotator_display_name: str
    annotator_username: str
    annotator_email: str
    evaluation_status: str | None = None
    review_status: str | None = None


class AssignmentHistoryItem(BaseModel):
    event_type: str
    created_at: datetime
    actor_id: uuid.UUID | None
    details: dict[str, Any] | None


class AdminAssignmentDetail(AdminAssignmentResponse):
    history: list[AssignmentHistoryItem]


class AnnotatorWorkload(BaseModel):
    annotator_id: uuid.UUID
    display_name: str
    username: str
    email: str
    active_count: int
    pending_count: int
    in_progress_count: int
    completed_count: int


class AssignmentQueueItem(AssignmentResponse):
    project_id: uuid.UUID
    project_name: str
    external_id: str
    priority: int


class AssignedTaskDetail(BaseModel):
    assignment: AssignmentResponse
    task: TaskResponse
    project: ProjectResponse
