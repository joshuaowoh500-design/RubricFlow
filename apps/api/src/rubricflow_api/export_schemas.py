from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from rubricflow_api.domain_models import TaskType
from rubricflow_api.export_models import ExportFormat, ExportStatus


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ExportFilters(StrictModel):
    batch_id: uuid.UUID | None = None
    task_type: TaskType | None = None
    final_outcome: Literal["approved", "rejected", "submitted"] | None = None
    submitted_from: datetime | None = None
    submitted_to: datetime | None = None

    @model_validator(mode="after")
    def validate_dates(self) -> ExportFilters:
        for value in (self.submitted_from, self.submitted_to):
            if value is not None and (value.tzinfo is None or value.utcoffset() is None):
                raise ValueError("Export date filters must include a timezone")
        if self.submitted_from and self.submitted_to and self.submitted_from > self.submitted_to:
            raise ValueError("submitted_from must be before or equal to submitted_to")
        return self


class ExportCreate(StrictModel):
    format: ExportFormat = ExportFormat.JSONL
    filters: ExportFilters = Field(default_factory=ExportFilters)


class ExportRead(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    project_id: uuid.UUID
    requested_by_user_id: uuid.UUID
    requester_display_name: str
    status: ExportStatus
    format: ExportFormat
    schema_version: str
    filters: dict[str, object]
    total_records: int
    exported_records: int
    artifact_size_bytes: int | None
    checksum_algorithm: str | None
    checksum: str | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    failed_at: datetime | None
    failure_reason: str | None
    artifact_available: bool


class ExportPage(BaseModel):
    items: list[ExportRead]
    page: int
    page_size: int
    total: int
    pages: int
