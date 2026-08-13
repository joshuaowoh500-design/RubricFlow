from __future__ import annotations

import re
import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any, Literal
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from rubricflow_api.domain_models import CriterionType
from rubricflow_api.evaluation_models import EvaluationStatus

media_id_pattern = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MediaType(StrEnum):
    TEXT = "text"
    IMAGE = "image"
    AUDIO = "audio"
    VIDEO = "video"


class MediaLayout(StrEnum):
    SINGLE = "single"
    SIDE_BY_SIDE = "side_by_side"
    STACKED = "stacked"
    PROMPT_AND_RESPONSE = "prompt_and_response"
    PREFERENCE_PAIR = "preference_pair"


class MediaItem(StrictModel):
    id: str = Field(min_length=1, max_length=64)
    label: str = Field(min_length=1, max_length=160)
    media_type: MediaType
    url: str | None = Field(default=None, max_length=2048)
    text: str | None = Field(default=None, max_length=100_000)
    language: str | None = Field(default=None, max_length=35)
    role: str | None = Field(default=None, max_length=64)
    alt_text: str | None = Field(default=None, max_length=500)
    copy_allowed: bool = False

    @field_validator("id")
    @classmethod
    def validate_id(cls, value: str) -> str:
        if not media_id_pattern.fullmatch(value):
            raise ValueError("Media id may contain letters, numbers, underscores, and hyphens")
        return value

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        parsed = urlparse(value)
        if parsed.scheme != "https":
            raise ValueError("Media URL must use HTTPS")
        if not parsed.netloc:
            raise ValueError("Media URL must include a host")
        if parsed.username is not None or parsed.password is not None:
            raise ValueError("Media URL must not include credentials")
        return value

    @field_validator("text")
    @classmethod
    def normalize_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Text content cannot be blank")
        return cleaned

    @model_validator(mode="after")
    def validate_source(self):
        if self.media_type is MediaType.TEXT:
            if self.text is None:
                raise ValueError("Text media requires text content")
            if self.url is not None:
                raise ValueError("Text media cannot include a URL")
        elif self.url is None:
            raise ValueError(f"{self.media_type.value} media requires a URL")
        return self


class MediaConfiguration(StrictModel):
    layout: MediaLayout = MediaLayout.SINGLE
    items: list[MediaItem] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def validate_items(self):
        ids = [item.id for item in self.items]
        if len(ids) != len(set(ids)):
            raise ValueError("Media item ids must be unique")
        if self.layout in {MediaLayout.SIDE_BY_SIDE, MediaLayout.PREFERENCE_PAIR} and len(ids) < 2:
            raise ValueError(f"{self.layout.value} layout requires at least two media items")
        return self


class RejectionReasonSnapshot(StrictModel):
    value: str = Field(min_length=1, max_length=160)
    label: str = Field(min_length=1, max_length=160)
    comment_required: bool = False

    @field_validator("value", "label")
    @classmethod
    def normalize_required_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Rejection reason values and labels cannot be blank")
        return cleaned


class InstructionSnapshot(StrictModel):
    title: str | None = Field(default=None, max_length=200)
    formatted_text: str | None = Field(default=None, max_length=20_000)
    rejection_guidance: str | None = Field(default=None, max_length=5_000)
    playback_notes: str | None = Field(default=None, max_length=5_000)
    rejection_reasons: list[RejectionReasonSnapshot] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def validate_rejection_reasons(self):
        values = [reason.value for reason in self.rejection_reasons]
        if len(values) != len(set(values)):
            raise ValueError("Rejection reason values must be unique")
        return self


class CriterionConfiguration(StrictModel):
    helper_text: str | None = Field(default=None, max_length=2_000)
    render_as: Literal["normal", "dropdown", "radio", "buttons"] | None = None
    comment_required_options: list[str] = Field(default_factory=list, max_length=20)
    exclusive_options: list[str] = Field(default_factory=list, max_length=20)
    is_final_rationale: bool = False
    max_length: int = Field(default=10_000, ge=1, le=50_000)
    max_selected: int | None = Field(default=None, ge=1, le=100)

    @field_validator("comment_required_options", "exclusive_options")
    @classmethod
    def validate_option_rules(cls, value: list[str]) -> list[str]:
        cleaned = [option.strip() for option in value]
        if any(not option for option in cleaned) or len(cleaned) != len(set(cleaned)):
            raise ValueError("Option rules must contain unique non-empty values")
        return cleaned


class CriterionSnapshot(StrictModel):
    id: uuid.UUID
    name: str
    description: str | None = None
    display_order: int
    criterion_type: CriterionType
    is_required: bool
    minimum_score: int | None = None
    maximum_score: int | None = None
    allowed_options: list[str] | None = None
    configuration: CriterionConfiguration = Field(default_factory=CriterionConfiguration)


class RubricSnapshot(StrictModel):
    id: uuid.UUID
    name: str
    description: str | None = None
    version: int
    instructions: InstructionSnapshot = Field(default_factory=InstructionSnapshot)
    criteria: list[CriterionSnapshot]


class TaskSnapshot(StrictModel):
    id: uuid.UUID
    external_id: str
    task_type: str
    batch_id: uuid.UUID | None = None
    source_payload: dict[str, Any]
    metadata: dict[str, Any]


class ResponseValue(StrictModel):
    numeric_value: int | None = None
    boolean_value: bool | None = None
    text_value: str | None = Field(default=None, max_length=50_000)
    selected_options: list[str] | None = Field(default=None, max_length=100)


class CriterionResponseWrite(ResponseValue):
    criterion_id: uuid.UUID


class SingleResponseSave(StrictModel):
    version: int = Field(ge=0)
    response: ResponseValue


class BulkResponseSave(StrictModel):
    version: int = Field(ge=0)
    responses: list[CriterionResponseWrite] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def validate_unique_criteria(self):
        ids = [response.criterion_id for response in self.responses]
        if len(ids) != len(set(ids)):
            raise ValueError("Each criterion may appear only once per autosave request")
        return self


class EvaluationResponseRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    criterion_id: uuid.UUID
    criterion_snapshot: dict[str, Any]
    response_type: CriterionType
    numeric_value: int | None
    boolean_value: bool | None
    text_value: str | None
    selected_options: list[str] | None
    created_at: datetime
    updated_at: datetime


class RejectionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    rejection_reason: str
    additional_comment: str | None
    created_at: datetime


class ReviewFeedbackRead(BaseModel):
    id: uuid.UUID
    criterion_id: uuid.UUID | None
    comment: str
    created_at: datetime


class EvaluationRead(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    project_id: uuid.UUID
    task_id: uuid.UUID
    assignment_id: uuid.UUID
    annotator_id: uuid.UUID
    rubric_id: uuid.UUID
    rubric_version: int
    snapshot_schema_version: int
    status: EvaluationStatus
    version: int
    started_at: datetime
    last_saved_at: datetime | None
    submitted_at: datetime | None
    rejected_at: datetime | None
    created_at: datetime
    updated_at: datetime
    task: TaskSnapshot
    media: MediaConfiguration
    rubric: RubricSnapshot
    responses: list[EvaluationResponseRead]
    rejection: RejectionRead | None = None
    review_feedback: list[ReviewFeedbackRead] = Field(default_factory=list)


class VersionedAction(StrictModel):
    version: int = Field(ge=0)


class EvaluationReject(VersionedAction):
    rejection_reason: str = Field(min_length=1, max_length=160)
    additional_comment: str | None = Field(default=None, max_length=10_000)


class NavigationRead(BaseModel):
    previous_assignment_id: uuid.UUID | None
    next_assignment_id: uuid.UUID | None
    current_position: int
    total_assignments: int


class AdminEvaluationSummary(BaseModel):
    id: uuid.UUID
    task_external_id: str
    task_id: uuid.UUID
    annotator_id: uuid.UUID
    annotator_display_name: str
    annotator_username: str
    status: EvaluationStatus
    completed_at: datetime | None
    batch_id: uuid.UUID | None
    batch_name: str | None
    task_type: str
    rubric_version: int
    review_status: str | None


class AdminEvaluationDetail(EvaluationRead):
    project_name: str
    batch_name: str | None
    annotator_display_name: str
    annotator_username: str
    audit_events: list[dict[str, Any]]


def validate_media_payload(payload: dict[str, Any]) -> None:
    media = payload.get("media")
    if media is not None:
        MediaConfiguration.model_validate(media)
