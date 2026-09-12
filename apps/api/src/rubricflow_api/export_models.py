from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    DDL,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    String,
    Uuid,
    event,
    inspect,
)
from sqlalchemy.orm import Mapped, mapped_column

from rubricflow_api.database import Base
from rubricflow_api.domain_models import json_type
from rubricflow_api.models import utc_now


class ExportStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class ExportFormat(StrEnum):
    JSONL = "jsonl"


class DatasetExport(Base):
    __tablename__ = "dataset_exports"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(index=True, nullable=False)
    project_id: Mapped[uuid.UUID] = mapped_column(index=True, nullable=False)
    requested_by_user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id"), index=True, nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(24), default=ExportStatus.PENDING.value, index=True, nullable=False
    )
    format: Mapped[str] = mapped_column(
        String(16), default=ExportFormat.JSONL.value, nullable=False
    )
    schema_version: Mapped[str] = mapped_column(String(16), nullable=False)
    filters_json: Mapped[dict[str, Any]] = mapped_column(json_type, default=dict, nullable=False)
    total_records: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    exported_records: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    artifact_content: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    artifact_filename: Mapped[str | None] = mapped_column(String(255))
    artifact_size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    checksum_algorithm: Mapped[str | None] = mapped_column(String(16))
    checksum: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False, index=True
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failure_reason: Mapped[str | None] = mapped_column(String(500))

    __table_args__ = (
        ForeignKeyConstraint(
            ["project_id", "organization_id"],
            ["projects.id", "projects.organization_id"],
            name="fk_dataset_export_project_organization",
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "status IN ('pending', 'processing', 'completed', 'failed')",
            name="ck_dataset_export_status",
        ),
        CheckConstraint("format = 'jsonl'", name="ck_dataset_export_format"),
        CheckConstraint(
            "total_records >= 0 AND exported_records >= 0",
            name="ck_dataset_export_record_counts",
        ),
        CheckConstraint(
            "(status = 'completed' AND completed_at IS NOT NULL "
            "AND artifact_content IS NOT NULL AND artifact_filename IS NOT NULL "
            "AND checksum_algorithm IS NOT NULL AND checksum IS NOT NULL "
            "AND failure_reason IS NULL) OR "
            "(status = 'failed' AND failed_at IS NOT NULL AND failure_reason IS NOT NULL "
            "AND completed_at IS NULL AND artifact_content IS NULL) OR "
            "(status IN ('pending', 'processing') AND completed_at IS NULL "
            "AND failed_at IS NULL AND artifact_content IS NULL)",
            name="ck_dataset_export_lifecycle",
        ),
        Index("ix_dataset_export_project_created", "project_id", "created_at", "id"),
    )


@event.listens_for(DatasetExport, "before_update")
def prevent_completed_export_mutation(
    mapper: object, connection: object, target: DatasetExport
) -> None:
    del mapper, connection
    status_history = inspect(target).attrs.status.history
    prior_status = status_history.deleted[0] if status_history.deleted else target.status
    if prior_status == ExportStatus.COMPLETED.value:
        raise ValueError("Completed dataset exports are immutable")


_COMPLETED_EXPORT_IMMUTABILITY_FUNCTION = DDL(
    """
    CREATE OR REPLACE FUNCTION prevent_completed_dataset_export_mutation()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        IF OLD.status = 'completed' AND NEW IS DISTINCT FROM OLD THEN
            RAISE EXCEPTION 'Completed dataset exports are immutable';
        END IF;
        RETURN NEW;
    END;
    $$;
    """
).execute_if(dialect="postgresql")

_COMPLETED_EXPORT_IMMUTABILITY_TRIGGER = DDL(
    """
    CREATE TRIGGER trg_dataset_exports_completed_immutable
    BEFORE UPDATE ON dataset_exports
    FOR EACH ROW
    EXECUTE FUNCTION prevent_completed_dataset_export_mutation();
    """
).execute_if(dialect="postgresql")

_DROP_COMPLETED_EXPORT_IMMUTABILITY_FUNCTION = DDL(
    "DROP FUNCTION IF EXISTS prevent_completed_dataset_export_mutation()"
).execute_if(dialect="postgresql")

event.listen(
    DatasetExport.__table__,
    "after_create",
    _COMPLETED_EXPORT_IMMUTABILITY_FUNCTION,
)
event.listen(
    DatasetExport.__table__,
    "after_create",
    _COMPLETED_EXPORT_IMMUTABILITY_TRIGGER,
)
event.listen(
    DatasetExport.__table__,
    "after_drop",
    _DROP_COMPLETED_EXPORT_IMMUTABILITY_FUNCTION,
)
