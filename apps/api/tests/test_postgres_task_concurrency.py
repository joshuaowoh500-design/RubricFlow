from __future__ import annotations

import os
import threading
import time
import uuid
from collections.abc import Generator

import pytest
from fastapi import HTTPException, Request
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session, sessionmaker

from rubricflow_api.admin import set_user_status
from rubricflow_api.database import Base
from rubricflow_api.domain_models import (
    MembershipRole,
    Organization,
    OrganizationMembership,
    Project,
    ProjectMembership,
    ProjectMembershipRole,
    ProjectStatus,
    ProjectType,
    Rubric,
    RubricStatus,
    Task,
    TaskAssignment,
    TaskStatus,
)
from rubricflow_api.domain_schemas import (
    AssignmentCreate,
    BatchWithTasksCreate,
    BulkTaskCreate,
    MembershipCreate,
    ProjectStatusUpdate,
    TaskCreate,
)
from rubricflow_api.models import User, UserRole
from rubricflow_api.schemas import UserStatusUpdate
from rubricflow_api.workspaces import (
    add_member,
    bulk_create_tasks,
    cancel_assignment,
    cancel_task,
    create_assignment,
    create_batch_with_tasks,
    create_task,
    reassign_task,
    remove_project_member,
    update_project_status,
)

postgres_url = os.getenv("RUBRICFLOW_TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not postgres_url, reason="requires live PostgreSQL")


@pytest.fixture
def postgres_sessions() -> Generator[sessionmaker[Session], None, None]:
    assert postgres_url is not None
    engine = create_engine(postgres_url, pool_size=8)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    yield factory
    Base.metadata.drop_all(engine)
    engine.dispose()


def request() -> Request:
    return Request({"type": "http", "method": "POST", "path": "/", "headers": []})


def seed(factory: sessionmaker[Session]) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    with factory() as db:
        admin = User(
            display_name="Concurrency Admin",
            email="concurrency-admin@example.com",
            username="concurrency-admin",
            password_hash="test-only",
            role=UserRole.ADMIN,
            is_active=True,
            is_verified=True,
        )
        candidate = User(
            display_name="Concurrent Annotator",
            email="concurrent-annotator@example.com",
            username="concurrent-annotator",
            password_hash="test-only",
            role=UserRole.ANNOTATOR,
            is_active=True,
            is_verified=True,
        )
        db.add_all([admin, candidate])
        db.flush()
        organization = Organization(
            name="Concurrency Org", slug="concurrency-org", created_by_id=admin.id
        )
        db.add(organization)
        db.flush()
        db.add(
            OrganizationMembership(
                organization_id=organization.id,
                user_id=admin.id,
                membership_role=MembershipRole.OWNER,
            )
        )
        project = Project(
            organization_id=organization.id,
            name="Concurrency Project",
            slug="concurrency-project",
            project_type=ProjectType.TEXT_EVALUATION,
            status=ProjectStatus.ACTIVE,
            created_by_id=admin.id,
        )
        db.add(project)
        db.commit()
        return admin.id, candidate.id, project.id


def text_task(external_id: str) -> TaskCreate:
    return TaskCreate(
        external_id=external_id,
        task_type="text",
        source_payload={"prompt": "Meaningful concurrency content"},
    )


def seed_assignment_workspace(
    factory: sessionmaker[Session], *, second_annotator: bool = False
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID, uuid.UUID, uuid.UUID | None]:
    admin_id, annotator_id, project_id = seed(factory)
    with factory() as db:
        project = db.get(Project, project_id)
        assert project is not None
        db.add_all(
            [
                OrganizationMembership(
                    organization_id=project.organization_id,
                    user_id=annotator_id,
                    membership_role=MembershipRole.ANNOTATOR,
                ),
                ProjectMembership(
                    organization_id=project.organization_id,
                    project_id=project.id,
                    user_id=annotator_id,
                    project_role=ProjectMembershipRole.ANNOTATOR,
                ),
                Rubric(
                    organization_id=project.organization_id,
                    project_id=project.id,
                    name="Concurrency rubric",
                    version=1,
                    status=RubricStatus.PUBLISHED,
                    created_by_id=admin_id,
                ),
            ]
        )
        task = Task(
            organization_id=project.organization_id,
            project_id=project.id,
            external_id="assignment-race-task",
            task_type="text",
            source_payload={"prompt": "Assignment concurrency"},
            task_metadata={},
            status=TaskStatus.PENDING,
            created_by_id=admin_id,
        )
        db.add(task)
        second_id = None
        if second_annotator:
            second = User(
                display_name="Second Annotator",
                email="second-concurrency@example.com",
                username="second-concurrency",
                password_hash="test-only",
                role=UserRole.ANNOTATOR,
                is_active=True,
                is_verified=True,
            )
            db.add(second)
            db.flush()
            second_id = second.id
            db.add_all(
                [
                    OrganizationMembership(
                        organization_id=project.organization_id,
                        user_id=second.id,
                        membership_role=MembershipRole.ANNOTATOR,
                    ),
                    ProjectMembership(
                        organization_id=project.organization_id,
                        project_id=project.id,
                        user_id=second.id,
                        project_role=ProjectMembershipRole.ANNOTATOR,
                    ),
                ]
            )
        db.commit()
        return admin_id, annotator_id, project_id, task.id, second_id


def test_concurrent_duplicate_assignment_returns_one_conflict(
    postgres_sessions: sessionmaker[Session],
) -> None:
    admin_id, annotator_id, _, task_id, _ = seed_assignment_workspace(postgres_sessions)
    barrier = threading.Barrier(2)
    statuses: list[int] = []

    def assign() -> None:
        with postgres_sessions() as db:
            admin = db.get(User, admin_id)
            assert admin is not None
            barrier.wait(timeout=5)
            try:
                create_assignment(
                    task_id,
                    AssignmentCreate(annotator_id=annotator_id),
                    request(),
                    db,
                    admin,
                )
                statuses.append(201)
            except HTTPException as exc:
                statuses.append(exc.status_code)

    threads = [threading.Thread(target=assign) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=8)
    assert sorted(statuses) == [201, 409]
    with postgres_sessions() as db:
        assert db.scalar(select(func.count(TaskAssignment.id))) == 1


def test_assignment_serializes_with_project_pause(
    postgres_sessions: sessionmaker[Session],
) -> None:
    admin_id, annotator_id, project_id, task_id, _ = seed_assignment_workspace(postgres_sessions)
    project_locked = threading.Event()
    engine = postgres_sessions.kw["bind"]

    @event.listens_for(engine, "after_cursor_execute")
    def pause_after_project_lock(conn, cursor, statement, parameters, context, executemany):
        del conn, cursor, parameters, context, executemany
        if (
            threading.current_thread().name == "assignment-creator"
            and "FROM projects" in statement
            and "FOR UPDATE" in statement
        ):
            project_locked.set()
            time.sleep(0.3)

    def assign() -> None:
        with postgres_sessions() as db:
            admin = db.get(User, admin_id)
            assert admin is not None
            create_assignment(
                task_id, AssignmentCreate(annotator_id=annotator_id), request(), db, admin
            )

    thread = threading.Thread(target=assign, name="assignment-creator")
    thread.start()
    assert project_locked.wait(timeout=5)
    with postgres_sessions() as db:
        admin = db.get(User, admin_id)
        assert admin is not None
        update_project_status(
            project_id, ProjectStatusUpdate(status=ProjectStatus.PAUSED), request(), db, admin
        )
    thread.join(timeout=8)
    event.remove(engine, "after_cursor_execute", pause_after_project_lock)
    with postgres_sessions() as db:
        assert (
            db.scalar(select(Project.status).where(Project.id == project_id))
            is ProjectStatus.PAUSED
        )
        assert db.scalar(select(func.count(TaskAssignment.id))) == 1


def test_assignment_racing_task_cancellation_is_consistent(
    postgres_sessions: sessionmaker[Session],
) -> None:
    admin_id, annotator_id, project_id, task_id, _ = seed_assignment_workspace(postgres_sessions)
    barrier = threading.Barrier(2)
    errors: list[int] = []

    def assign() -> None:
        with postgres_sessions() as db:
            admin = db.get(User, admin_id)
            assert admin is not None
            barrier.wait(timeout=5)
            try:
                create_assignment(
                    task_id, AssignmentCreate(annotator_id=annotator_id), request(), db, admin
                )
            except HTTPException as exc:
                errors.append(exc.status_code)

    def cancel() -> None:
        with postgres_sessions() as db:
            admin = db.get(User, admin_id)
            assert admin is not None
            barrier.wait(timeout=5)
            cancel_task(project_id, task_id, request(), db, admin)

    threads = [threading.Thread(target=assign), threading.Thread(target=cancel)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=8)
    with postgres_sessions() as db:
        assert db.scalar(select(Task.status).where(Task.id == task_id)) is TaskStatus.CANCELLED
        active = db.scalar(
            select(func.count(TaskAssignment.id)).where(
                TaskAssignment.status.in_(("assigned", "in_progress", "returned"))
            )
        )
        assert active == 0
    assert errors in ([], [409])


def test_assignment_serializes_with_annotator_deactivation(
    postgres_sessions: sessionmaker[Session],
) -> None:
    admin_id, annotator_id, _, task_id, _ = seed_assignment_workspace(postgres_sessions)
    annotator_locked = threading.Event()
    engine = postgres_sessions.kw["bind"]

    @event.listens_for(engine, "after_cursor_execute")
    def pause_after_annotator_lock(conn, cursor, statement, parameters, context, executemany):
        del conn, cursor, parameters, context, executemany
        if (
            threading.current_thread().name == "assignment-creator"
            and "FROM users" in statement
            and "FOR UPDATE" in statement
        ):
            annotator_locked.set()
            time.sleep(0.3)

    def assign() -> None:
        with postgres_sessions() as db:
            admin = db.get(User, admin_id)
            assert admin is not None
            create_assignment(
                task_id, AssignmentCreate(annotator_id=annotator_id), request(), db, admin
            )

    thread = threading.Thread(target=assign, name="assignment-creator")
    thread.start()
    assert annotator_locked.wait(timeout=5)
    with postgres_sessions() as db:
        admin = db.get(User, admin_id)
        assert admin is not None
        set_user_status(annotator_id, UserStatusUpdate(is_active=False), request(), db, admin)
    thread.join(timeout=8)
    event.remove(engine, "after_cursor_execute", pause_after_annotator_lock)

    assert not thread.is_alive()
    with postgres_sessions() as db:
        assert db.scalar(select(User.is_active).where(User.id == annotator_id)) is False
        active = db.scalar(
            select(func.count(TaskAssignment.id)).where(
                TaskAssignment.status.in_(("assigned", "in_progress", "returned"))
            )
        )
        assert active == 0


def test_assignment_serializes_with_project_membership_removal(
    postgres_sessions: sessionmaker[Session],
) -> None:
    admin_id, annotator_id, project_id, task_id, _ = seed_assignment_workspace(postgres_sessions)
    membership_locked = threading.Event()
    removal_statuses: list[int] = []
    engine = postgres_sessions.kw["bind"]

    @event.listens_for(engine, "after_cursor_execute")
    def pause_after_membership_lock(conn, cursor, statement, parameters, context, executemany):
        del conn, cursor, parameters, context, executemany
        if (
            threading.current_thread().name == "assignment-creator"
            and "FROM project_memberships" in statement
            and "FOR UPDATE" in statement
        ):
            membership_locked.set()
            time.sleep(0.3)

    def assign() -> None:
        with postgres_sessions() as db:
            admin = db.get(User, admin_id)
            assert admin is not None
            create_assignment(
                task_id, AssignmentCreate(annotator_id=annotator_id), request(), db, admin
            )

    thread = threading.Thread(target=assign, name="assignment-creator")
    thread.start()
    assert membership_locked.wait(timeout=5)
    with postgres_sessions() as db:
        admin = db.get(User, admin_id)
        assert admin is not None
        try:
            remove_project_member(project_id, annotator_id, request(), db, admin)
        except HTTPException as exc:
            removal_statuses.append(exc.status_code)
    thread.join(timeout=8)
    event.remove(engine, "after_cursor_execute", pause_after_membership_lock)

    assert not thread.is_alive()
    assert removal_statuses == [409]
    with postgres_sessions() as db:
        assert (
            db.scalar(
                select(ProjectMembership.is_active).where(
                    ProjectMembership.project_id == project_id,
                    ProjectMembership.user_id == annotator_id,
                )
            )
            is True
        )
        assert db.scalar(select(func.count(TaskAssignment.id))) == 1


def test_concurrent_reassignment_creates_one_active_successor(
    postgres_sessions: sessionmaker[Session],
) -> None:
    admin_id, annotator_id, _, task_id, second_id = seed_assignment_workspace(
        postgres_sessions, second_annotator=True
    )
    assert second_id is not None
    with postgres_sessions() as db:
        admin = db.get(User, admin_id)
        assert admin is not None
        previous = create_assignment(
            task_id, AssignmentCreate(annotator_id=annotator_id), request(), db, admin
        )
        previous_id = previous.id

    barrier = threading.Barrier(2)
    statuses: list[int] = []

    def reassign() -> None:
        with postgres_sessions() as db:
            admin = db.get(User, admin_id)
            assert admin is not None
            barrier.wait(timeout=5)
            try:
                reassign_task(
                    previous_id,
                    AssignmentCreate(annotator_id=second_id),
                    request(),
                    db,
                    admin,
                )
                statuses.append(200)
            except HTTPException as exc:
                statuses.append(exc.status_code)

    threads = [threading.Thread(target=reassign) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=8)

    assert sorted(statuses) == [200, 409]
    with postgres_sessions() as db:
        assert (
            db.scalar(
                select(func.count(TaskAssignment.id)).where(
                    TaskAssignment.status.in_(("assigned", "in_progress", "returned"))
                )
            )
            == 1
        )
        assert db.scalar(select(func.count(TaskAssignment.id))) == 2


def test_cancellation_and_reassignment_race_has_one_winner(
    postgres_sessions: sessionmaker[Session],
) -> None:
    admin_id, annotator_id, _, task_id, second_id = seed_assignment_workspace(
        postgres_sessions, second_annotator=True
    )
    assert second_id is not None
    with postgres_sessions() as db:
        admin = db.get(User, admin_id)
        assert admin is not None
        previous = create_assignment(
            task_id, AssignmentCreate(annotator_id=annotator_id), request(), db, admin
        )
        previous_id = previous.id

    barrier = threading.Barrier(2)
    statuses: list[int] = []

    def cancel() -> None:
        with postgres_sessions() as db:
            admin = db.get(User, admin_id)
            assert admin is not None
            barrier.wait(timeout=5)
            try:
                cancel_assignment(previous_id, request(), db, admin)
                statuses.append(200)
            except HTTPException as exc:
                statuses.append(exc.status_code)

    def reassign() -> None:
        with postgres_sessions() as db:
            admin = db.get(User, admin_id)
            assert admin is not None
            barrier.wait(timeout=5)
            try:
                reassign_task(
                    previous_id,
                    AssignmentCreate(annotator_id=second_id),
                    request(),
                    db,
                    admin,
                )
                statuses.append(200)
            except HTTPException as exc:
                statuses.append(exc.status_code)

    threads = [threading.Thread(target=cancel), threading.Thread(target=reassign)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=8)

    assert sorted(statuses) == [200, 409]
    with postgres_sessions() as db:
        assert db.scalar(
            select(func.count(TaskAssignment.id)).where(
                TaskAssignment.status.in_(("assigned", "in_progress", "returned"))
            )
        ) in (0, 1)


@pytest.mark.parametrize(
    ("creator", "transition"),
    [
        ("individual", ProjectStatus.PAUSED),
        ("individual", ProjectStatus.COMPLETED),
        ("individual", ProjectStatus.ARCHIVED),
        ("bulk", ProjectStatus.PAUSED),
        ("atomic", ProjectStatus.ARCHIVED),
    ],
)
def test_task_creation_serializes_with_lifecycle_transition(
    postgres_sessions: sessionmaker[Session], creator: str, transition: ProjectStatus
) -> None:
    admin_id, _, project_id = seed(postgres_sessions)
    project_locked = threading.Event()
    errors: list[BaseException] = []
    engine = postgres_sessions.kw["bind"]

    @event.listens_for(engine, "after_cursor_execute")
    def pause_after_project_lock(conn, cursor, statement, parameters, context, executemany):
        del conn, cursor, parameters, context, executemany
        if (
            threading.current_thread().name == "task-creator"
            and "FROM projects" in statement
            and "FOR UPDATE" in statement
        ):
            project_locked.set()
            time.sleep(0.35)

    def create_work() -> None:
        try:
            with postgres_sessions() as db:
                admin = db.get(User, admin_id)
                assert admin is not None
                if creator == "individual":
                    create_task(project_id, text_task("race-individual"), request(), db, admin)
                elif creator == "bulk":
                    bulk_create_tasks(
                        project_id,
                        BulkTaskCreate(tasks=[text_task("race-bulk")]),
                        request(),
                        db,
                        admin,
                    )
                else:
                    create_batch_with_tasks(
                        project_id,
                        BatchWithTasksCreate(name="Race batch", tasks=[text_task("race-atomic")]),
                        request(),
                        db,
                        admin,
                    )
        except BaseException as exc:
            errors.append(exc)

    creator_thread = threading.Thread(target=create_work, name="task-creator")
    creator_thread.start()
    assert project_locked.wait(timeout=5)
    started = time.monotonic()
    with postgres_sessions() as db:
        admin = db.get(User, admin_id)
        assert admin is not None
        update_project_status(
            project_id,
            ProjectStatusUpdate(status=transition),
            request(),
            db,
            admin,
        )
    elapsed = time.monotonic() - started
    creator_thread.join(timeout=5)
    event.remove(engine, "after_cursor_execute", pause_after_project_lock)

    assert not creator_thread.is_alive()
    assert errors == []
    assert elapsed >= 0.2
    with postgres_sessions() as db:
        assert db.scalar(select(Project.status).where(Project.id == project_id)) is transition
        assert db.scalar(select(func.count(Task.id)).where(Task.project_id == project_id)) == 1


def test_concurrent_duplicate_membership_returns_conflict(
    postgres_sessions: sessionmaker[Session],
) -> None:
    admin_id, candidate_id, project_id = seed(postgres_sessions)
    with postgres_sessions() as db:
        organization_id = db.scalar(select(Project.organization_id).where(Project.id == project_id))
    barrier = threading.Barrier(2)
    statuses: list[int] = []

    def add() -> None:
        with postgres_sessions() as db:
            admin = db.get(User, admin_id)
            assert admin is not None and organization_id is not None
            barrier.wait(timeout=5)
            try:
                add_member(
                    organization_id,
                    MembershipCreate(
                        user_id=candidate_id, membership_role=MembershipRole.ANNOTATOR
                    ),
                    request(),
                    db,
                    admin,
                )
                statuses.append(201)
            except HTTPException as exc:
                statuses.append(exc.status_code)

    threads = [threading.Thread(target=add) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=5)

    assert sorted(statuses) == [201, 409]
    with postgres_sessions() as db:
        assert (
            db.scalar(
                select(func.count(OrganizationMembership.id)).where(
                    OrganizationMembership.organization_id == organization_id,
                    OrganizationMembership.user_id == candidate_id,
                )
            )
            == 1
        )
