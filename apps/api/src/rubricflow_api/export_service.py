from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import Select, and_, or_, select
from sqlalchemy.orm import Session

from rubricflow_api.domain_models import (
    AssignmentStatus,
    Organization,
    Project,
    ProjectStatus,
    Task,
    TaskAssignment,
    TaskBatch,
    TaskStatus,
)
from rubricflow_api.evaluation_models import (
    EvaluationRejection,
    EvaluationResponse,
    EvaluationSession,
    EvaluationStatus,
)
from rubricflow_api.export_models import DatasetExport, ExportStatus
from rubricflow_api.export_schemas import ExportFilters
from rubricflow_api.models import utc_now
from rubricflow_api.review_models import ReviewAssignment, ReviewAssignmentStatus, ReviewComment

EXPORT_SCHEMA_VERSION = "1.0"
EXPORTABLE_PROJECT_STATUSES = (
    ProjectStatus.ACTIVE,
    ProjectStatus.PAUSED,
    ProjectStatus.COMPLETED,
    ProjectStatus.ARCHIVED,
)


def worker_ref(organization_id: uuid.UUID, user_id: uuid.UUID) -> str:
    digest = hashlib.sha256(f"{organization_id}:{user_id}".encode()).hexdigest()
    return f"worker_{digest[:24]}"


def eligible_evaluations_query(project: Project, filters: ExportFilters) -> Select[Any]:
    statement = (
        select(EvaluationSession, TaskAssignment, Task, Organization, TaskBatch)
        .join(TaskAssignment, TaskAssignment.id == EvaluationSession.assignment_id)
        .join(Task, Task.id == EvaluationSession.task_id)
        .join(Organization, Organization.id == EvaluationSession.organization_id)
        .outerjoin(TaskBatch, TaskBatch.id == Task.batch_id)
        .where(
            EvaluationSession.project_id == project.id,
            EvaluationSession.organization_id == project.organization_id,
            Task.status == TaskStatus.COMPLETED,
            EvaluationSession.submitted_at.is_not(None),
        )
    )
    if project.review_required:
        final_review = (
            select(ReviewAssignment.id)
            .where(
                ReviewAssignment.evaluation_id == EvaluationSession.id,
                ReviewAssignment.status == ReviewAssignmentStatus.COMPLETED.value,
                ReviewAssignment.decision.in_(("approved", "rejected")),
                or_(
                    and_(
                        ReviewAssignment.decision == "approved",
                        EvaluationSession.status == EvaluationStatus.SUBMITTED,
                        TaskAssignment.status == AssignmentStatus.APPROVED,
                    ),
                    and_(
                        ReviewAssignment.decision == "rejected",
                        EvaluationSession.status == EvaluationStatus.REJECTED,
                        project.rejected_evaluations_count_as_valid,
                    ),
                ),
            )
            .exists()
        )
        statement = statement.where(final_review)
    else:
        valid_status = EvaluationSession.status == EvaluationStatus.SUBMITTED
        if project.rejected_evaluations_count_as_valid:
            valid_status = valid_status | (EvaluationSession.status == EvaluationStatus.REJECTED)
        statement = statement.where(
            valid_status,
            TaskAssignment.status.in_((AssignmentStatus.SUBMITTED, AssignmentStatus.APPROVED)),
        )
    if filters.batch_id:
        statement = statement.where(Task.batch_id == filters.batch_id)
    if filters.task_type:
        statement = statement.where(Task.task_type == filters.task_type.value)
    if filters.submitted_from:
        statement = statement.where(EvaluationSession.submitted_at >= filters.submitted_from)
    if filters.submitted_to:
        statement = statement.where(EvaluationSession.submitted_at <= filters.submitted_to)
    if filters.final_outcome:
        if project.review_required:
            statement = statement.where(
                select(ReviewAssignment.id)
                .where(
                    ReviewAssignment.evaluation_id == EvaluationSession.id,
                    ReviewAssignment.status == ReviewAssignmentStatus.COMPLETED.value,
                    ReviewAssignment.decision == filters.final_outcome,
                )
                .exists()
            )
        else:
            statement = statement.where(
                EvaluationSession.status == EvaluationStatus(filters.final_outcome)
            )
    return statement.order_by(
        Task.external_id, EvaluationSession.submitted_at, EvaluationSession.id
    )


def _response_value(response: EvaluationResponse) -> Any:
    if response.numeric_value is not None:
        return response.numeric_value
    if response.boolean_value is not None:
        return response.boolean_value
    if response.selected_options is not None:
        value: dict[str, Any] = {"selected_options": response.selected_options}
        if response.text_value is not None:
            value["comment"] = response.text_value
        return value
    return response.text_value


def _record(
    *,
    export: DatasetExport,
    project: Project,
    evaluation: EvaluationSession,
    assignment: TaskAssignment,
    task: Task,
    organization: Organization,
    batch: TaskBatch | None,
    responses: list[EvaluationResponse],
    reviews: list[ReviewAssignment],
    comments: dict[uuid.UUID, list[ReviewComment]],
    rejection: EvaluationRejection | None,
    exported_at: datetime,
) -> dict[str, Any]:
    rubric = evaluation.rubric_snapshot
    task_snapshot = evaluation.task_snapshot
    criterion_order = {
        str(criterion["id"]): index
        for index, criterion in enumerate(rubric.get("criteria", []))
        if criterion.get("id") is not None
    }
    ordered_responses = sorted(
        responses,
        key=lambda response: (
            criterion_order.get(str(response.criterion_id), len(criterion_order)),
            response.created_at,
            response.id,
        ),
    )
    response_items = [
        {
            "criterion_id": str(response.criterion_id),
            "criterion": response.criterion_snapshot,
            "response_type": response.response_type.value,
            "value": _response_value(response),
        }
        for response in ordered_responses
    ]
    final_rationale = next(
        (
            item["value"]
            for item in response_items
            if item["criterion"].get("configuration", {}).get("is_final_rationale")
        ),
        None,
    )
    final_review = next(
        (
            review
            for review in reversed(reviews)
            if review.status == ReviewAssignmentStatus.COMPLETED.value
            and review.decision in ("approved", "rejected")
        ),
        None,
    )
    review_payload = None
    outcome = (
        "rejected"
        if evaluation.status == EvaluationStatus.REJECTED
        else "submitted"
    )
    if final_review is not None:
        outcome = final_review.decision or outcome
        review_payload = {
            "cycle": reviews.index(final_review) + 1,
            "decision": final_review.decision,
            "reviewer_ref": worker_ref(organization.id, final_review.reviewer_id),
            "completed_at": (
                final_review.completed_at.isoformat() if final_review.completed_at else None
            ),
            "comments": [
                {
                    "criterion_id": str(comment.criterion_id) if comment.criterion_id else None,
                    "comment": comment.comment,
                }
                for comment in comments.get(final_review.id, [])
            ],
        }
    return {
        "schema_version": EXPORT_SCHEMA_VERSION,
        "organization": {"id": str(organization.id), "name": organization.name},
        "project": {
            "id": str(project.id),
            "name": project.name,
            "project_type": project.project_type.value,
        },
        "task": {
            "external_id": task_snapshot["external_id"],
            "task_type": task_snapshot["task_type"],
            "source_payload": task_snapshot["source_payload"],
            "metadata": task_snapshot["metadata"],
            "media": evaluation.media_snapshot,
            "batch": ({"id": str(batch.id), "name": batch.name} if batch is not None else None),
            "priority": task.priority,
        },
        "rubric": {
            "id": str(evaluation.rubric_id),
            "version": evaluation.rubric_version,
            "snapshot": rubric,
        },
        "evaluation": {
            "snapshot_schema_version": evaluation.snapshot_schema_version,
            "annotator_ref": worker_ref(organization.id, evaluation.annotator_id),
            "status": evaluation.status.value,
            "submitted_at": (
                evaluation.submitted_at.isoformat() if evaluation.submitted_at else None
            ),
            "responses": response_items,
            "final_rationale": final_rationale,
            "rejection": (
                {
                    "outcome": "rejected",
                    "reason": rejection.rejection_reason if rejection else None,
                    "comment": rejection.additional_comment if rejection else None,
                }
                if evaluation.status == EvaluationStatus.REJECTED
                else None
            ),
        },
        "review": review_payload,
        "provenance": {
            "exported_at": exported_at.isoformat(),
            "export_id": str(export.id),
            "schema_version": EXPORT_SCHEMA_VERSION,
            "source_project_id": str(project.id),
            "source_task_id": str(task_snapshot["id"]),
            "source_task_external_id": task_snapshot["external_id"],
            "evaluation_snapshot_id": str(evaluation.id),
            "rubric_snapshot_id": str(evaluation.rubric_id),
            "assignment_id": str(assignment.id),
            "canonical_outcome": outcome,
        },
    }


def generate_artifact(
    db: Session, export: DatasetExport, project: Project, filters: ExportFilters
) -> tuple[bytes, int]:
    artifact = bytearray()
    record_count = 0
    exported_at = utc_now()
    chunk: list[Any] = []
    for row in db.execute(eligible_evaluations_query(project, filters)).yield_per(250):
        chunk.append(row)
        if len(chunk) == 250:
            record_count += _append_chunk(db, artifact, chunk, export, project, exported_at)
            chunk = []
    if chunk:
        record_count += _append_chunk(db, artifact, chunk, export, project, exported_at)
    if record_count == 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="No eligible canonical results match these export filters",
        )
    return bytes(artifact), record_count


def _append_chunk(
    db: Session,
    artifact: bytearray,
    rows: list[Any],
    export: DatasetExport,
    project: Project,
    exported_at: datetime,
) -> int:
    evaluation_ids = [row[0].id for row in rows]
    responses_by_evaluation: dict[uuid.UUID, list[EvaluationResponse]] = {
        evaluation_id: [] for evaluation_id in evaluation_ids
    }
    for response in db.scalars(
        select(EvaluationResponse)
        .where(EvaluationResponse.evaluation_session_id.in_(evaluation_ids))
        .order_by(EvaluationResponse.evaluation_session_id, EvaluationResponse.created_at)
    ):
        responses_by_evaluation[response.evaluation_session_id].append(response)
    reviews_by_evaluation: dict[uuid.UUID, list[ReviewAssignment]] = {
        evaluation_id: [] for evaluation_id in evaluation_ids
    }
    review_rows = list(
        db.scalars(
            select(ReviewAssignment)
            .where(ReviewAssignment.evaluation_id.in_(evaluation_ids))
            .order_by(
                ReviewAssignment.evaluation_id,
                ReviewAssignment.created_at,
                ReviewAssignment.id,
            )
        )
    )
    for review in review_rows:
        reviews_by_evaluation[review.evaluation_id].append(review)
    comments_by_review: dict[uuid.UUID, list[ReviewComment]] = {}
    if review_rows:
        for comment in db.scalars(
            select(ReviewComment)
            .where(ReviewComment.review_assignment_id.in_([review.id for review in review_rows]))
            .order_by(ReviewComment.created_at, ReviewComment.id)
        ):
            comments_by_review.setdefault(comment.review_assignment_id, []).append(comment)
    rejections_by_evaluation = {
        rejection.evaluation_session_id: rejection
        for rejection in db.scalars(
            select(EvaluationRejection).where(
                EvaluationRejection.evaluation_session_id.in_(evaluation_ids)
            )
        )
    }
    for evaluation, assignment, task, organization, batch in rows:
        line = json.dumps(
            _record(
                export=export,
                project=project,
                evaluation=evaluation,
                assignment=assignment,
                task=task,
                organization=organization,
                batch=batch,
                responses=responses_by_evaluation[evaluation.id],
                reviews=reviews_by_evaluation[evaluation.id],
                comments=comments_by_review,
                rejection=rejections_by_evaluation.get(evaluation.id),
                exported_at=exported_at,
            ),
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        artifact.extend(line.encode("utf-8"))
        artifact.extend(b"\n")
    return len(rows)


def execute_export_job(
    db: Session, export_id: uuid.UUID, project: Project, filters: ExportFilters
) -> DatasetExport:
    export = db.scalar(
        select(DatasetExport)
        .where(DatasetExport.id == export_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if export is None:
        raise HTTPException(status_code=404, detail="Export not found")
    if export.status != ExportStatus.PENDING.value:
        raise HTTPException(status_code=409, detail="Export has already been executed")
    export.status = ExportStatus.PROCESSING.value
    export.started_at = utc_now()
    db.flush()
    try:
        artifact, record_count = generate_artifact(db, export, project, filters)
    except HTTPException:
        raise
    except Exception as exc:
        export.status = ExportStatus.FAILED.value
        export.failed_at = utc_now()
        export.failure_reason = "Export generation failed"
        export.artifact_content = None
        db.commit()
        raise HTTPException(status_code=500, detail="Export generation failed") from exc
    export.status = ExportStatus.COMPLETED.value
    export.total_records = record_count
    export.exported_records = record_count
    export.artifact_content = artifact
    export.artifact_filename = f"rubricflow-{project.slug}-{export.id}.jsonl"
    export.artifact_size_bytes = len(artifact)
    export.checksum_algorithm = "sha256"
    export.checksum = hashlib.sha256(artifact).hexdigest()
    export.completed_at = utc_now()
    db.flush()
    return export
