from __future__ import annotations

import os
import threading
import uuid
from collections.abc import Generator

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker

from rubricflow_api.database import Base
from rubricflow_api.domain_models import (
    AssignmentStatus,
    Organization,
    Project,
    ProjectStatus,
    ProjectType,
    Rubric,
    RubricStatus,
    Task,
    TaskAssignment,
    TaskStatus,
)
from rubricflow_api.evaluation_models import EvaluationSession, EvaluationStatus
from rubricflow_api.evaluation_service import normalized_media, task_snapshot
from rubricflow_api.export_models import DatasetExport, ExportStatus
from rubricflow_api.export_schemas import ExportFilters
from rubricflow_api.export_service import EXPORT_SCHEMA_VERSION, execute_export_job
from rubricflow_api.models import User, UserRole, utc_now

postgres_url = os.getenv("RUBRICFLOW_TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not postgres_url, reason="requires live PostgreSQL")


@pytest.fixture
def export_sessions() -> Generator[sessionmaker[Session], None, None]:
    assert postgres_url is not None
    engine = create_engine(postgres_url, pool_size=4)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    yield factory
    Base.metadata.drop_all(engine)
    engine.dispose()


def seed_export(factory: sessionmaker[Session]) -> tuple[uuid.UUID, uuid.UUID]:
    now = utc_now()
    with factory() as db:
        admin = User(
            display_name="Export Concurrency Admin",
            email="export-concurrency@example.com",
            username="export-concurrency",
            password_hash="test-only",
            role=UserRole.ADMIN,
            is_active=True,
            is_verified=True,
        )
        annotator = User(
            display_name="Export Concurrency Annotator",
            email="export-concurrency-worker@example.com",
            username="export-concurrency-worker",
            password_hash="test-only",
            role=UserRole.ANNOTATOR,
            is_active=True,
            is_verified=True,
        )
        db.add_all([admin, annotator])
        db.flush()
        organization = Organization(
            name="Export Concurrency Org",
            slug="export-concurrency-org",
            created_by_id=admin.id,
        )
        db.add(organization)
        db.flush()
        project = Project(
            organization_id=organization.id,
            name="Export Concurrency Project",
            slug="export-concurrency-project",
            project_type=ProjectType.TEXT_EVALUATION,
            status=ProjectStatus.ACTIVE,
            review_required=False,
            created_by_id=admin.id,
        )
        db.add(project)
        db.flush()
        rubric = Rubric(
            organization_id=organization.id,
            project_id=project.id,
            name="Export Rubric",
            version=1,
            status=RubricStatus.PUBLISHED,
            instructions={},
            created_by_id=admin.id,
        )
        task = Task(
            organization_id=organization.id,
            project_id=project.id,
            external_id="export-concurrency-task",
            task_type="text",
            source_payload={"prompt": "Export once"},
            task_metadata={},
            status=TaskStatus.COMPLETED,
            created_by_id=admin.id,
        )
        db.add_all([rubric, task])
        db.flush()
        assignment = TaskAssignment(
            task_id=task.id,
            annotator_id=annotator.id,
            assigned_by_id=admin.id,
            status=AssignmentStatus.SUBMITTED,
            submitted_at=now,
        )
        db.add(assignment)
        db.flush()
        evaluation = EvaluationSession(
            organization_id=organization.id,
            project_id=project.id,
            task_id=task.id,
            assignment_id=assignment.id,
            annotator_id=annotator.id,
            rubric_id=rubric.id,
            rubric_version=1,
            snapshot_schema_version=1,
            task_snapshot=task_snapshot(task).model_dump(mode="json"),
            media_snapshot=normalized_media(task).model_dump(mode="json"),
            rubric_snapshot={
                "id": str(rubric.id),
                "name": rubric.name,
                "version": 1,
                "instructions": {},
                "criteria": [],
            },
            status=EvaluationStatus.SUBMITTED,
            started_at=now,
            submitted_at=now,
        )
        export = DatasetExport(
            organization_id=organization.id,
            project_id=project.id,
            requested_by_user_id=admin.id,
            schema_version=EXPORT_SCHEMA_VERSION,
            filters_json={},
        )
        db.add_all([evaluation, export])
        db.commit()
        return project.id, export.id


def test_one_export_job_cannot_execute_twice_concurrently(export_sessions) -> None:
    project_id, export_id = seed_export(export_sessions)
    barrier = threading.Barrier(2)
    results: list[str] = []

    def execute() -> None:
        with export_sessions() as db:
            project = db.get(Project, project_id)
            barrier.wait()
            try:
                execute_export_job(db, export_id, project, ExportFilters())
                db.commit()
                results.append("completed")
            except HTTPException as exc:
                db.rollback()
                if exc.status_code == 500 and exc.__cause__ is not None:
                    cause = exc.__cause__
                    results.append(f"failure:{type(cause).__name__}:{cause}")
                else:
                    results.append(f"conflict:{exc.status_code}")

    threads = [threading.Thread(target=execute) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert all(not thread.is_alive() for thread in threads)
    assert sorted(results) == ["completed", "conflict:409"]
    with export_sessions() as db:
        stored = db.get(DatasetExport, export_id)
        assert stored.status == ExportStatus.COMPLETED.value
        assert stored.exported_records == 1
        assert stored.artifact_content is not None



def test_completed_export_rejects_core_update(export_sessions) -> None:
    project_id, export_id = seed_export(export_sessions)
    with export_sessions() as db:
        project = db.get(Project, project_id)
        execute_export_job(db, export_id, project, ExportFilters())
        db.commit()

    with export_sessions() as db:
        with pytest.raises(DBAPIError, match="immutable"):
            db.execute(
                update(DatasetExport)
                .where(DatasetExport.id == export_id)
                .values(filters_json={"tampered": True})
            )
            db.commit()
        db.rollback()
        stored = db.get(DatasetExport, export_id)
        assert stored.status == ExportStatus.COMPLETED.value
        assert stored.filters_json == {}
        assert stored.artifact_content is not None
