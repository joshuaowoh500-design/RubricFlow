from __future__ import annotations

import math
import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi.responses import Response
from sqlalchemy import func, select

from rubricflow_api.audit import record_audit_event
from rubricflow_api.dependencies import AdminUser, DbSession
from rubricflow_api.export_models import DatasetExport, ExportFormat, ExportStatus
from rubricflow_api.export_schemas import ExportCreate, ExportPage, ExportRead
from rubricflow_api.export_service import (
    EXPORT_SCHEMA_VERSION,
    EXPORTABLE_PROJECT_STATUSES,
    execute_export_job,
)
from rubricflow_api.models import User
from rubricflow_api.workspaces import managed_project

router = APIRouter(prefix="/admin", tags=["dataset exports"])


def _audit(
    db: DbSession,
    request: Request,
    actor_id: uuid.UUID,
    event: str,
    export: DatasetExport,
) -> None:
    record_audit_event(
        db,
        event,
        True,
        user_id=actor_id,
        ip_address=request.client.host if request.client else None,
        details={
            "export_id": str(export.id),
            "project_id": str(export.project_id),
            "format": export.format,
            "record_count": export.exported_records,
            "checksum": export.checksum,
            "filters": export.filters_json,
        },
    )


def _read(export: DatasetExport, requester_name: str) -> ExportRead:
    return ExportRead(
        id=export.id,
        organization_id=export.organization_id,
        project_id=export.project_id,
        requested_by_user_id=export.requested_by_user_id,
        requester_display_name=requester_name,
        status=ExportStatus(export.status),
        format=ExportFormat(export.format),
        schema_version=export.schema_version,
        filters=export.filters_json,
        total_records=export.total_records,
        exported_records=export.exported_records,
        artifact_size_bytes=export.artifact_size_bytes,
        checksum_algorithm=export.checksum_algorithm,
        checksum=export.checksum,
        created_at=export.created_at,
        started_at=export.started_at,
        completed_at=export.completed_at,
        failed_at=export.failed_at,
        failure_reason=export.failure_reason,
        artifact_available=(
            export.status == ExportStatus.COMPLETED.value
            and export.artifact_size_bytes is not None
            and export.checksum is not None
        ),
    )


def _scoped_export(
    db: DbSession,
    project_id: uuid.UUID,
    export_id: uuid.UUID,
    admin_id: uuid.UUID,
) -> DatasetExport:
    project = managed_project(db, project_id, admin_id)
    export = db.scalar(
        select(DatasetExport).where(
            DatasetExport.id == export_id,
            DatasetExport.project_id == project.id,
            DatasetExport.organization_id == project.organization_id,
        )
    )
    if export is None:
        raise HTTPException(status_code=404, detail="Export not found")
    return export


@router.post(
    "/projects/{project_id}/exports",
    response_model=ExportRead,
    status_code=status.HTTP_201_CREATED,
)
def create_export(
    project_id: uuid.UUID,
    payload: ExportCreate,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> ExportRead:
    project = managed_project(db, project_id, admin.id, for_update=True)
    if project.status not in EXPORTABLE_PROJECT_STATUSES:
        raise HTTPException(
            status_code=409,
            detail="Only active, paused, completed, or archived projects can be exported",
        )
    if project.review_required and payload.filters.final_outcome == "submitted":
        raise HTTPException(
            status_code=422,
            detail="Reviewed projects do not have unreviewed canonical outcomes",
        )
    if not project.review_required and payload.filters.final_outcome in ("approved", "rejected"):
        raise HTTPException(
            status_code=422,
            detail="Review decisions are unavailable when project review is disabled",
        )
    if (
        payload.filters.final_outcome == "rejected"
        and not project.rejected_evaluations_count_as_valid
    ):
        raise HTTPException(
            status_code=422,
            detail="Rejected evaluations are not eligible under this project policy",
        )
    filters = payload.filters.model_dump(mode="json", exclude_none=True)
    export = DatasetExport(
        organization_id=project.organization_id,
        project_id=project.id,
        requested_by_user_id=admin.id,
        format=payload.format.value,
        schema_version=EXPORT_SCHEMA_VERSION,
        filters_json=filters,
    )
    db.add(export)
    db.flush()
    export_id = export.id
    try:
        execute_export_job(db, export.id, project, payload.filters)
    except HTTPException as exc:
        db.rollback()
        if exc.status_code >= 500:
            failed_export = db.get(DatasetExport, export_id)
            if failed_export is not None:
                _audit(db, request, admin.id, "dataset_export_requested", failed_export)
                _audit(db, request, admin.id, "dataset_export_failed", failed_export)
                db.commit()
        raise exc
    _audit(db, request, admin.id, "dataset_export_requested", export)
    _audit(db, request, admin.id, "dataset_export_completed", export)
    db.commit()
    db.refresh(export)
    return _read(export, admin.display_name)


@router.get("/projects/{project_id}/exports", response_model=ExportPage)
def list_exports(
    project_id: uuid.UUID,
    db: DbSession,
    admin: AdminUser,
    export_status: Annotated[ExportStatus | None, Query(alias="status")] = None,
    export_format: Annotated[ExportFormat | None, Query(alias="format")] = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
) -> ExportPage:
    project = managed_project(db, project_id, admin.id)
    filters = [
        DatasetExport.project_id == project.id,
        DatasetExport.organization_id == project.organization_id,
    ]
    if export_status:
        filters.append(DatasetExport.status == export_status.value)
    if export_format:
        filters.append(DatasetExport.format == export_format.value)
    total = db.scalar(select(func.count()).select_from(DatasetExport).where(*filters)) or 0
    rows = db.execute(
        select(DatasetExport, User.display_name)
        .join(User, User.id == DatasetExport.requested_by_user_id)
        .where(*filters)
        .order_by(DatasetExport.created_at.desc(), DatasetExport.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return ExportPage(
        items=[_read(export, requester_name) for export, requester_name in rows],
        page=page,
        page_size=page_size,
        total=total,
        pages=math.ceil(total / page_size) if total else 0,
    )


@router.get("/projects/{project_id}/exports/{export_id}", response_model=ExportRead)
def get_export(
    project_id: uuid.UUID, export_id: uuid.UUID, db: DbSession, admin: AdminUser
) -> ExportRead:
    export = _scoped_export(db, project_id, export_id, admin.id)
    requester_name = db.scalar(
        select(User.display_name).where(User.id == export.requested_by_user_id)
    )
    return _read(export, requester_name or "Removed user")


@router.get("/projects/{project_id}/exports/{export_id}/download")
def download_export(
    project_id: uuid.UUID,
    export_id: uuid.UUID,
    request: Request,
    db: DbSession,
    admin: AdminUser,
) -> Response:
    export = _scoped_export(db, project_id, export_id, admin.id)
    if export.status != ExportStatus.COMPLETED.value or export.artifact_content is None:
        raise HTTPException(status_code=409, detail="Export artifact is not available")
    _audit(db, request, admin.id, "dataset_export_downloaded", export)
    db.commit()
    return Response(
        content=export.artifact_content,
        media_type="application/x-ndjson; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{export.artifact_filename}"',
            "X-Checksum-SHA256": export.checksum or "",
            "X-Content-Type-Options": "nosniff",
        },
    )
