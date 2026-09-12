from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from rubricflow_api.assignment_services import expire_locked_assignment, recalculate_task_status
from rubricflow_api.audit import record_audit_event
from rubricflow_api.domain_models import (
    AssignmentStatus,
    CriterionType,
    Organization,
    Project,
    Rubric,
    RubricCriterion,
    RubricStatus,
    Task,
    TaskAssignment,
)
from rubricflow_api.evaluation_models import (
    EvaluationRejection,
    EvaluationResponse,
    EvaluationSession,
    EvaluationStatus,
)
from rubricflow_api.evaluation_schemas import (
    CriterionConfiguration,
    CriterionResponseWrite,
    CriterionSnapshot,
    EvaluationRead,
    EvaluationResponseRead,
    InstructionSnapshot,
    MediaConfiguration,
    MediaItem,
    MediaLayout,
    MediaType,
    RejectionRead,
    ResponseValue,
    ReviewFeedbackRead,
    RubricSnapshot,
    TaskSnapshot,
)
from rubricflow_api.models import utc_now

EDITABLE_STATUSES = (EvaluationStatus.DRAFT, EvaluationStatus.IN_PROGRESS)
SNAPSHOT_SCHEMA_VERSION = 1


def lock_assignment(db: Session, assignment_id: uuid.UUID) -> TaskAssignment:
    assignment = db.scalar(
        select(TaskAssignment)
        .where(TaskAssignment.id == assignment_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if assignment is None:
        raise HTTPException(status_code=404, detail="Assignment not found")
    return assignment


def require_active_assignment(
    db: Session,
    assignment_id: uuid.UUID,
    *,
    actor_id: uuid.UUID,
    ip_address: str | None,
) -> TaskAssignment:
    assignment = lock_assignment(db, assignment_id)
    if expire_locked_assignment(
        db,
        assignment=assignment,
        annotator_id=actor_id,
        ip_address=ip_address,
    ):
        raise HTTPException(status_code=409, detail="Assignment is expired")
    if assignment.status not in (
        AssignmentStatus.ASSIGNED,
        AssignmentStatus.IN_PROGRESS,
        AssignmentStatus.RETURNED,
    ):
        raise HTTPException(status_code=409, detail="Assignment is not active")
    return assignment


def audit_evaluation(
    db: Session,
    event_type: str,
    actor_id: uuid.UUID,
    evaluation_id: uuid.UUID,
    *,
    ip_address: str | None,
    details: dict[str, Any] | None = None,
) -> None:
    record_audit_event(
        db,
        event_type,
        True,
        user_id=actor_id,
        ip_address=ip_address,
        details={"evaluation_id": str(evaluation_id), **(details or {})},
    )


def task_snapshot(task: Task) -> TaskSnapshot:
    return TaskSnapshot(
        id=task.id,
        external_id=task.external_id,
        task_type=task.task_type,
        batch_id=task.batch_id,
        source_payload=task.source_payload,
        metadata=task.task_metadata,
    )


def normalized_media(task: Task) -> MediaConfiguration:
    configured = task.source_payload.get("media")
    if configured is not None:
        return MediaConfiguration.model_validate(configured)
    text_content = next(
        (
            value.strip()
            for key in ("text", "prompt", "input", "response", "content")
            if isinstance((value := task.source_payload.get(key)), str) and value.strip()
        ),
        None,
    )
    if text_content is None:
        raise ValueError("Text task has no meaningful content")
    return MediaConfiguration(
        layout=MediaLayout.SINGLE,
        items=[
            MediaItem(
                id="task",
                label="Task content",
                media_type=MediaType.TEXT,
                text=text_content,
                role="source",
                copy_allowed=False,
            )
        ],
    )


def rubric_snapshot(db: Session, rubric: Rubric) -> RubricSnapshot:
    criteria = list(
        db.scalars(
            select(RubricCriterion)
            .where(RubricCriterion.rubric_id == rubric.id)
            .order_by(RubricCriterion.display_order)
        )
    )
    return RubricSnapshot(
        id=rubric.id,
        name=rubric.name,
        description=rubric.description,
        version=rubric.version,
        instructions=InstructionSnapshot.model_validate(rubric.instructions or {}),
        criteria=[
            CriterionSnapshot(
                id=criterion.id,
                name=criterion.name,
                description=criterion.description,
                display_order=criterion.display_order,
                criterion_type=criterion.criterion_type,
                is_required=criterion.is_required,
                minimum_score=criterion.minimum_score,
                maximum_score=criterion.maximum_score,
                allowed_options=criterion.allowed_options,
                configuration=CriterionConfiguration.model_validate(criterion.configuration or {}),
            )
            for criterion in criteria
        ],
    )


def create_or_resume_session(
    db: Session,
    *,
    assignment: TaskAssignment,
    task: Task,
    annotator_id: uuid.UUID,
    ip_address: str | None,
) -> EvaluationSession:
    assignment = lock_assignment(db, assignment.id)
    existing = db.scalar(
        select(EvaluationSession).where(
            EvaluationSession.assignment_id == assignment.id,
            EvaluationSession.annotator_id == annotator_id,
        )
    )
    if existing is not None:
        if existing.status in (EvaluationStatus.SUBMITTED, EvaluationStatus.REJECTED):
            return existing
        if expire_locked_assignment(
            db,
            assignment=assignment,
            annotator_id=annotator_id,
            ip_address=ip_address,
        ):
            raise HTTPException(status_code=409, detail="Assignment is expired")
        if assignment.status in (
            AssignmentStatus.ASSIGNED,
            AssignmentStatus.IN_PROGRESS,
            AssignmentStatus.RETURNED,
        ):
            return existing
        raise HTTPException(status_code=409, detail="Assignment cannot be evaluated")
    if expire_locked_assignment(
        db,
        assignment=assignment,
        annotator_id=annotator_id,
        ip_address=ip_address,
    ):
        raise HTTPException(status_code=409, detail="Assignment is expired")
    if assignment.status not in (
        AssignmentStatus.ASSIGNED,
        AssignmentStatus.IN_PROGRESS,
        AssignmentStatus.RETURNED,
    ):
        raise HTTPException(status_code=409, detail="Assignment cannot be evaluated")
    rubric = db.scalar(
        select(Rubric)
        .where(
            Rubric.project_id == task.project_id,
            Rubric.status == RubricStatus.PUBLISHED,
        )
        .order_by(Rubric.version.desc())
        .limit(1)
    )
    if rubric is None:
        raise HTTPException(status_code=409, detail="Project has no published rubric")
    task_data = task_snapshot(task)
    media_data = normalized_media(task)
    rubric_data = rubric_snapshot(db, rubric)
    if not rubric_data.criteria:
        raise HTTPException(status_code=409, detail="Published rubric has no criteria")
    now = utc_now()
    evaluation = EvaluationSession(
        organization_id=task.organization_id,
        project_id=task.project_id,
        task_id=task.id,
        assignment_id=assignment.id,
        annotator_id=annotator_id,
        rubric_id=rubric.id,
        rubric_version=rubric.version,
        snapshot_schema_version=SNAPSHOT_SCHEMA_VERSION,
        task_snapshot=task_data.model_dump(mode="json"),
        media_snapshot=media_data.model_dump(mode="json"),
        rubric_snapshot=rubric_data.model_dump(mode="json"),
        status=EvaluationStatus.IN_PROGRESS,
        lock_version=0,
        started_at=now,
    )
    db.add(evaluation)
    assignment.status = AssignmentStatus.IN_PROGRESS
    assignment.started_at = assignment.started_at or now
    try:
        db.flush()
        recalculate_task_status(db, task.id)
        audit_evaluation(
            db,
            "evaluation_started",
            annotator_id,
            evaluation.id,
            ip_address=ip_address,
            details={"assignment_id": str(assignment.id)},
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        concurrent = db.scalar(
            select(EvaluationSession).where(EvaluationSession.assignment_id == assignment.id)
        )
        if concurrent is None:
            raise
        return concurrent
    db.refresh(evaluation)
    return evaluation


def load_responses(db: Session, evaluation_id: uuid.UUID) -> list[EvaluationResponse]:
    return list(
        db.scalars(
            select(EvaluationResponse)
            .where(EvaluationResponse.evaluation_session_id == evaluation_id)
            .order_by(EvaluationResponse.created_at)
        )
    )


def load_rejection(db: Session, evaluation_id: uuid.UUID) -> EvaluationRejection | None:
    return db.scalar(
        select(EvaluationRejection).where(
            EvaluationRejection.evaluation_session_id == evaluation_id
        )
    )


def evaluation_read(db: Session, evaluation: EvaluationSession) -> EvaluationRead:
    from rubricflow_api.review_models import (
        ReviewAssignment,
        ReviewAssignmentStatus,
        ReviewComment,
        ReviewDecision,
    )

    feedback = list(
        db.scalars(
            select(ReviewComment)
            .join(
                ReviewAssignment,
                ReviewAssignment.id == ReviewComment.review_assignment_id,
            )
            .where(
                ReviewAssignment.evaluation_id == evaluation.id,
                ReviewAssignment.status == ReviewAssignmentStatus.COMPLETED.value,
                ReviewAssignment.decision == ReviewDecision.RETURNED.value,
            )
            .order_by(ReviewComment.created_at, ReviewComment.id)
        )
    )
    return EvaluationRead(
        id=evaluation.id,
        organization_id=evaluation.organization_id,
        project_id=evaluation.project_id,
        task_id=evaluation.task_id,
        assignment_id=evaluation.assignment_id,
        annotator_id=evaluation.annotator_id,
        rubric_id=evaluation.rubric_id,
        rubric_version=evaluation.rubric_version,
        snapshot_schema_version=evaluation.snapshot_schema_version,
        status=evaluation.status,
        version=evaluation.lock_version,
        started_at=evaluation.started_at,
        last_saved_at=evaluation.last_saved_at,
        submitted_at=evaluation.submitted_at,
        rejected_at=evaluation.rejected_at,
        created_at=evaluation.created_at,
        updated_at=evaluation.updated_at,
        task=TaskSnapshot.model_validate(evaluation.task_snapshot),
        media=MediaConfiguration.model_validate(evaluation.media_snapshot),
        rubric=RubricSnapshot.model_validate(evaluation.rubric_snapshot),
        responses=[
            EvaluationResponseRead.model_validate(response)
            for response in load_responses(db, evaluation.id)
        ],
        rejection=(
            RejectionRead.model_validate(rejection)
            if (rejection := load_rejection(db, evaluation.id))
            else None
        ),
        review_feedback=[
            ReviewFeedbackRead(
                id=comment.id,
                criterion_id=comment.criterion_id,
                comment=comment.comment,
                created_at=comment.created_at,
            )
            for comment in feedback
        ],
    )


def criterion_map(evaluation: EvaluationSession) -> dict[uuid.UUID, CriterionSnapshot]:
    rubric = RubricSnapshot.model_validate(evaluation.rubric_snapshot)
    return {criterion.id: criterion for criterion in rubric.criteria}


def is_empty_response(value: ResponseValue) -> bool:
    return (
        value.numeric_value is None
        and value.boolean_value is None
        and value.text_value is None
        and value.selected_options is None
    )


def validate_response(criterion: CriterionSnapshot, value: ResponseValue) -> dict[str, Any] | None:
    if is_empty_response(value):
        return None
    response_type = criterion.criterion_type
    values = value.model_dump()
    if response_type is CriterionType.NUMERIC_SCORE:
        if (
            value.numeric_value is None
            or value.boolean_value is not None
            or value.text_value is not None
            or value.selected_options is not None
        ):
            raise ValueError("Enter one numeric score")
        if criterion.minimum_score is not None and value.numeric_value < criterion.minimum_score:
            raise ValueError(f"Score must be at least {criterion.minimum_score}")
        if criterion.maximum_score is not None and value.numeric_value > criterion.maximum_score:
            raise ValueError(f"Score must be at most {criterion.maximum_score}")
    elif response_type is CriterionType.BOOLEAN:
        if (
            value.boolean_value is None
            or value.numeric_value is not None
            or value.text_value is not None
            or value.selected_options is not None
        ):
            raise ValueError("Choose Yes or No")
    elif response_type in (CriterionType.TEXT, CriterionType.REJECTION_REASON):
        if (
            value.text_value is None
            or value.numeric_value is not None
            or value.boolean_value is not None
            or value.selected_options is not None
        ):
            raise ValueError("Enter a text response")
        if len(value.text_value) > criterion.configuration.max_length:
            raise ValueError(
                f"Text response cannot exceed {criterion.configuration.max_length} characters"
            )
    elif response_type in (CriterionType.SINGLE_SELECT, CriterionType.MULTI_SELECT):
        selected = value.selected_options
        if selected is None or value.numeric_value is not None or value.boolean_value is not None:
            raise ValueError("Choose from the configured options")
        if response_type is CriterionType.SINGLE_SELECT and len(selected) != 1:
            raise ValueError("Choose exactly one option")
        if len(selected) != len(set(selected)):
            raise ValueError("Selected options must be unique")
        allowed = set(criterion.allowed_options or [])
        if any(option not in allowed for option in selected):
            raise ValueError("One or more selected options are not allowed")
        if (
            criterion.configuration.max_selected is not None
            and len(selected) > criterion.configuration.max_selected
        ):
            raise ValueError(f"Choose no more than {criterion.configuration.max_selected} options")
        if set(selected) & set(criterion.configuration.exclusive_options) and len(selected) > 1:
            raise ValueError("The selected exclusive option cannot be combined with other options")
        if set(selected) & set(criterion.configuration.comment_required_options):
            if not value.text_value or not value.text_value.strip():
                raise ValueError("A supporting comment is required for this option")
        if value.text_value and len(value.text_value) > criterion.configuration.max_length:
            raise ValueError(
                f"Supporting comment cannot exceed {criterion.configuration.max_length} characters"
            )
    else:
        raise ValueError("Unsupported criterion type")
    return {**values, "response_type": response_type}


def claim_version(
    db: Session,
    evaluation: EvaluationSession,
    expected_version: int,
    *,
    status_value: EvaluationStatus | None = None,
    last_saved_at: datetime | None = None,
) -> int:
    if expected_version != evaluation.lock_version:
        raise HTTPException(status_code=409, detail="Evaluation version conflict")
    next_version = expected_version + 1
    values: dict[str, Any] = {
        "lock_version": next_version,
        "updated_at": utc_now(),
    }
    if status_value is not None:
        values["status"] = status_value
    if last_saved_at is not None:
        values["last_saved_at"] = last_saved_at
    result = db.execute(
        update(EvaluationSession)
        .where(
            EvaluationSession.id == evaluation.id,
            EvaluationSession.lock_version == expected_version,
            EvaluationSession.status.in_(EDITABLE_STATUSES),
        )
        .values(**values)
    )
    if result.rowcount != 1:
        db.rollback()
        raise HTTPException(status_code=409, detail="Evaluation version conflict")
    return next_version


def save_responses(
    db: Session,
    *,
    evaluation: EvaluationSession,
    assignment: TaskAssignment,
    expected_version: int,
    writes: list[CriterionResponseWrite],
    actor_id: uuid.UUID,
    ip_address: str | None,
) -> EvaluationSession:
    if evaluation.status not in EDITABLE_STATUSES:
        raise HTTPException(status_code=409, detail="Evaluation is locked")
    if expected_version != evaluation.lock_version:
        raise HTTPException(status_code=409, detail="Evaluation version conflict")
    require_active_assignment(
        db,
        assignment.id,
        actor_id=actor_id,
        ip_address=ip_address,
    )
    criteria = criterion_map(evaluation)
    validated: list[tuple[CriterionResponseWrite, CriterionSnapshot, dict[str, Any] | None]] = []
    for write in writes:
        criterion = criteria.get(write.criterion_id)
        if criterion is None:
            raise HTTPException(
                status_code=422,
                detail="Criterion is not in this evaluation snapshot",
            )
        try:
            values = validate_response(criterion, write)
        except ValueError as exc:
            raise HTTPException(
                status_code=422,
                detail={"errors": {str(criterion.id): str(exc)}},
            ) from None
        validated.append((write, criterion, values))
    now = utc_now()
    next_version = claim_version(
        db,
        evaluation,
        expected_version,
        status_value=EvaluationStatus.IN_PROGRESS,
        last_saved_at=now,
    )
    changed_ids: list[str] = []
    for write, criterion, values in validated:
        existing = db.scalar(
            select(EvaluationResponse).where(
                EvaluationResponse.evaluation_session_id == evaluation.id,
                EvaluationResponse.criterion_id == write.criterion_id,
            )
        )
        if values is None:
            if existing is not None:
                db.delete(existing)
                changed_ids.append(str(write.criterion_id))
            continue
        if existing is None:
            existing = EvaluationResponse(
                evaluation_session_id=evaluation.id,
                criterion_id=write.criterion_id,
                criterion_snapshot=criterion.model_dump(mode="json"),
                response_type=criterion.criterion_type,
            )
            db.add(existing)
        existing.numeric_value = values["numeric_value"]
        existing.boolean_value = values["boolean_value"]
        existing.text_value = values["text_value"]
        existing.selected_options = values["selected_options"]
        changed_ids.append(str(write.criterion_id))
        audit_evaluation(
            db,
            "response_changed",
            actor_id,
            evaluation.id,
            ip_address=ip_address,
            details={"criterion_id": str(write.criterion_id)},
        )
    audit_evaluation(
        db,
        "evaluation_autosaved",
        actor_id,
        evaluation.id,
        ip_address=ip_address,
        details={"version": next_version, "criterion_ids": changed_ids},
    )
    db.commit()
    return db.get(EvaluationSession, evaluation.id)  # type: ignore[return-value]


def completion_errors(
    evaluation: EvaluationSession, responses: list[EvaluationResponse]
) -> dict[str, str]:
    criteria = criterion_map(evaluation)
    response_by_criterion = {response.criterion_id: response for response in responses}
    errors: dict[str, str] = {}
    for criterion in criteria.values():
        if (
            criterion.criterion_type is CriterionType.REJECTION_REASON
            and criterion.configuration.render_as != "normal"
        ):
            continue
        required = criterion.is_required or criterion.configuration.is_final_rationale
        response = response_by_criterion.get(criterion.id)
        if required and response is None:
            errors[str(criterion.id)] = "This field is required"
            continue
        if response is None:
            continue
        value = ResponseValue(
            numeric_value=response.numeric_value,
            boolean_value=response.boolean_value,
            text_value=response.text_value,
            selected_options=response.selected_options,
        )
        try:
            validate_response(criterion, value)
        except ValueError as exc:
            errors[str(criterion.id)] = str(exc)
            continue
        if required:
            if criterion.criterion_type is CriterionType.TEXT and not (
                response.text_value and response.text_value.strip()
            ):
                errors[str(criterion.id)] = "This field is required"
            if (
                criterion.criterion_type is CriterionType.MULTI_SELECT
                and not response.selected_options
            ):
                errors[str(criterion.id)] = "Choose at least one option"
    return errors


def submit_evaluation(
    db: Session,
    *,
    evaluation: EvaluationSession,
    expected_version: int,
    assignment: TaskAssignment,
    task: Task,
    actor_id: uuid.UUID,
    ip_address: str | None,
) -> EvaluationSession:
    db.scalar(
        select(Organization).where(Organization.id == evaluation.organization_id).with_for_update()
    )
    db.scalar(select(Project).where(Project.id == evaluation.project_id).with_for_update())
    if evaluation.status is EvaluationStatus.SUBMITTED:
        return evaluation
    if evaluation.status not in EDITABLE_STATUSES:
        raise HTTPException(status_code=409, detail="Evaluation is locked")
    if expected_version != evaluation.lock_version:
        raise HTTPException(status_code=409, detail="Evaluation version conflict")
    assignment = require_active_assignment(
        db,
        assignment.id,
        actor_id=actor_id,
        ip_address=ip_address,
    )
    responses = load_responses(db, evaluation.id)
    errors = completion_errors(evaluation, responses)
    if errors:
        audit_evaluation(
            db,
            "submission_validation_failed",
            actor_id,
            evaluation.id,
            ip_address=ip_address,
            details={"criterion_ids": list(errors)},
        )
        db.commit()
        raise HTTPException(
            status_code=422,
            detail={"message": "Evaluation is incomplete", "errors": errors},
        )
    now = utc_now()
    claim_version(
        db,
        evaluation,
        expected_version,
        status_value=EvaluationStatus.SUBMITTED,
    )
    db.execute(
        update(EvaluationSession)
        .where(EvaluationSession.id == evaluation.id)
        .values(submitted_at=now)
    )
    assignment.status = AssignmentStatus.SUBMITTED
    assignment.submitted_at = now
    db.flush()
    from rubricflow_api.review_service import ensure_automatic_review_assignment

    ensure_automatic_review_assignment(
        db,
        evaluation_id=evaluation.id,
        ip_address=ip_address,
    )
    recalculate_task_status(db, task.id)
    audit_evaluation(
        db,
        "evaluation_submitted",
        actor_id,
        evaluation.id,
        ip_address=ip_address,
        details={"assignment_id": str(assignment.id)},
    )
    db.commit()
    return db.get(EvaluationSession, evaluation.id)  # type: ignore[return-value]


def reject_evaluation(
    db: Session,
    *,
    evaluation: EvaluationSession,
    expected_version: int,
    reason_value: str,
    additional_comment: str | None,
    assignment: TaskAssignment,
    task: Task,
    actor_id: uuid.UUID,
    ip_address: str | None,
) -> EvaluationSession:
    db.scalar(
        select(Organization).where(Organization.id == evaluation.organization_id).with_for_update()
    )
    db.scalar(select(Project).where(Project.id == evaluation.project_id).with_for_update())
    if evaluation.status is EvaluationStatus.REJECTED:
        return evaluation
    if evaluation.status not in EDITABLE_STATUSES:
        raise HTTPException(status_code=409, detail="Evaluation is locked")
    if expected_version != evaluation.lock_version:
        raise HTTPException(status_code=409, detail="Evaluation version conflict")
    assignment = require_active_assignment(
        db,
        assignment.id,
        actor_id=actor_id,
        ip_address=ip_address,
    )
    rubric = RubricSnapshot.model_validate(evaluation.rubric_snapshot)
    reason = next(
        (
            configured
            for configured in rubric.instructions.rejection_reasons
            if configured.value == reason_value
        ),
        None,
    )
    if reason is None:
        raise HTTPException(status_code=422, detail="Invalid rejection reason")
    if reason.comment_required and not (additional_comment and additional_comment.strip()):
        raise HTTPException(status_code=422, detail="Additional comment is required")
    now = utc_now()
    claim_version(
        db,
        evaluation,
        expected_version,
        status_value=EvaluationStatus.REJECTED,
    )
    db.execute(
        update(EvaluationSession)
        .where(EvaluationSession.id == evaluation.id)
        .values(rejected_at=now, submitted_at=now)
    )
    db.add(
        EvaluationRejection(
            evaluation_session_id=evaluation.id,
            rejection_reason=reason.value,
            additional_comment=additional_comment.strip() if additional_comment else None,
            created_at=now,
        )
    )
    assignment.status = AssignmentStatus.SUBMITTED
    assignment.submitted_at = now
    db.flush()
    from rubricflow_api.review_service import ensure_automatic_review_assignment

    ensure_automatic_review_assignment(
        db,
        evaluation_id=evaluation.id,
        ip_address=ip_address,
    )
    recalculate_task_status(db, task.id)
    audit_evaluation(
        db,
        "evaluation_rejected",
        actor_id,
        evaluation.id,
        ip_address=ip_address,
        details={"assignment_id": str(assignment.id), "rejection_reason": reason.value},
    )
    db.commit()
    return db.get(EvaluationSession, evaluation.id)  # type: ignore[return-value]


def reset_evaluation(
    db: Session,
    *,
    evaluation: EvaluationSession,
    assignment: TaskAssignment,
    expected_version: int,
    actor_id: uuid.UUID,
    ip_address: str | None,
) -> EvaluationSession:
    if evaluation.status not in EDITABLE_STATUSES:
        raise HTTPException(status_code=409, detail="Evaluation is locked")
    require_active_assignment(
        db,
        assignment.id,
        actor_id=actor_id,
        ip_address=ip_address,
    )
    now = utc_now()
    claim_version(
        db,
        evaluation,
        expected_version,
        status_value=EvaluationStatus.DRAFT,
        last_saved_at=now,
    )
    db.execute(
        delete(EvaluationResponse).where(EvaluationResponse.evaluation_session_id == evaluation.id)
    )
    recalculate_task_status(db, evaluation.task_id)
    audit_evaluation(
        db,
        "evaluation_autosaved",
        actor_id,
        evaluation.id,
        ip_address=ip_address,
        details={"action": "reset", "version": expected_version + 1},
    )
    db.commit()
    return db.get(EvaluationSession, evaluation.id)  # type: ignore[return-value]
