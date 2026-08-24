import importlib.util
from pathlib import Path


def load_migration():
    path = (
        Path(__file__).parents[1]
        / "alembic"
        / "versions"
        / "20260721_0002_projects_rubrics_assignments.py"
    )
    spec = importlib.util.spec_from_file_location("phase_three_migration", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_evaluation_migration():
    path = Path(__file__).parents[1] / "alembic" / "versions" / "20260722_0003_evaluation_engine.py"
    spec = importlib.util.spec_from_file_location("phase_four_migration", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_stabilization_migration():
    path = (
        Path(__file__).parents[1]
        / "alembic"
        / "versions"
        / "20260722_0004_phase_4_5_stabilization.py"
    )
    spec = importlib.util.spec_from_file_location("phase_four_point_five_migration", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_reviewer_migration():
    path = Path(__file__).parents[1] / "alembic" / "versions" / "20260722_0005_reviewer_workflow.py"
    spec = importlib.util.spec_from_file_location("phase_five_migration", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_workforce_migration():
    path = (
        Path(__file__).parents[1] / "alembic" / "versions" / "20260724_0006_workforce_management.py"
    )
    spec = importlib.util.spec_from_file_location("phase_five_point_five_migration", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_phase_three_migration_upgrade_and_downgrade_paths(monkeypatch) -> None:
    migration = load_migration()
    created: list[str] = []
    dropped: list[str] = []
    monkeypatch.setattr(migration.op, "get_bind", lambda: object())
    monkeypatch.setattr(
        migration.op, "create_table", lambda name, *columns, **kwargs: created.append(name)
    )
    monkeypatch.setattr(migration.op, "create_index", lambda *args, **kwargs: None)
    monkeypatch.setattr(migration.op, "drop_table", lambda name: dropped.append(name))
    for enum_type in (
        migration.membership_role,
        migration.project_status,
        migration.project_type,
        migration.criterion_type,
        migration.batch_status,
        migration.task_status,
        migration.assignment_status,
    ):
        monkeypatch.setattr(enum_type, "create", lambda *args, **kwargs: None)
        monkeypatch.setattr(enum_type, "drop", lambda *args, **kwargs: None)

    migration.upgrade()
    migration.downgrade()

    assert created == [
        "organizations",
        "organization_memberships",
        "projects",
        "rubrics",
        "rubric_criteria",
        "task_batches",
        "tasks",
        "task_assignments",
    ]
    assert dropped == list(reversed(created))


def test_phase_four_migration_upgrade_and_downgrade_paths(monkeypatch) -> None:
    migration = load_evaluation_migration()
    created: list[str] = []
    dropped: list[str] = []
    added_columns: list[tuple[str, str]] = []
    dropped_columns: list[tuple[str, str]] = []
    created_indexes: list[str] = []
    dropped_indexes: list[str] = []
    monkeypatch.setattr(migration.op, "get_bind", lambda: object())
    monkeypatch.setattr(
        migration.op,
        "create_table",
        lambda name, *columns, **kwargs: created.append(name),
    )
    monkeypatch.setattr(
        migration.op,
        "create_index",
        lambda name, *args, **kwargs: created_indexes.append(name),
    )
    monkeypatch.setattr(
        migration.op,
        "drop_index",
        lambda name, *args, **kwargs: dropped_indexes.append(name),
    )
    monkeypatch.setattr(migration.op, "alter_column", lambda *args, **kwargs: None)
    monkeypatch.setattr(migration.op, "create_unique_constraint", lambda *args, **kwargs: None)
    monkeypatch.setattr(migration.op, "drop_constraint", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        migration.op,
        "add_column",
        lambda table, column: added_columns.append((table, column.name)),
    )
    monkeypatch.setattr(
        migration.op,
        "drop_column",
        lambda table, column: dropped_columns.append((table, column)),
    )
    monkeypatch.setattr(migration.op, "drop_table", lambda name: dropped.append(name))
    monkeypatch.setattr(migration.evaluation_status, "create", lambda *args, **kwargs: None)
    monkeypatch.setattr(migration.evaluation_status, "drop", lambda *args, **kwargs: None)

    migration.upgrade()
    migration.downgrade()

    assert migration.down_revision == "20260721_0002"
    assert added_columns == [
        ("rubrics", "instructions"),
        ("rubric_criteria", "configuration"),
    ]
    assert created == [
        "evaluation_sessions",
        "evaluation_responses",
        "evaluation_rejections",
    ]
    assert dropped == list(reversed(created))
    assert dropped_columns == [
        ("rubric_criteria", "configuration"),
        ("rubrics", "instructions"),
    ]
    assert "ix_audit_logs_evaluation_id" in created_indexes
    assert dropped_indexes == ["ix_audit_logs_evaluation_id"]


def test_phase_four_point_five_migration_upgrade_and_downgrade_paths(monkeypatch) -> None:
    migration = load_stabilization_migration()
    added_columns: list[tuple[str, str]] = []
    dropped_columns: list[tuple[str, str]] = []
    executed: list[str] = []
    monkeypatch.setattr(migration.op, "get_bind", lambda: object())
    monkeypatch.setattr(
        migration.op,
        "add_column",
        lambda table, column: added_columns.append((table, column.name)),
    )
    monkeypatch.setattr(
        migration.op,
        "drop_column",
        lambda table, column: dropped_columns.append((table, column)),
    )
    monkeypatch.setattr(migration.op, "create_check_constraint", lambda *args, **kwargs: None)
    monkeypatch.setattr(migration.op, "drop_constraint", lambda *args, **kwargs: None)
    monkeypatch.setattr(migration.op, "create_index", lambda *args, **kwargs: None)
    monkeypatch.setattr(migration.op, "drop_index", lambda *args, **kwargs: None)
    monkeypatch.setattr(migration.op, "execute", lambda statement: executed.append(statement))
    for enum_type in (
        migration.rubric_status,
        migration.completion_policy,
        migration.phase_four_task_status,
    ):
        monkeypatch.setattr(enum_type, "create", lambda *args, **kwargs: None)
        monkeypatch.setattr(enum_type, "drop", lambda *args, **kwargs: None)

    migration.upgrade()
    migration.downgrade()

    assert migration.down_revision == "20260722_0003"
    assert added_columns == [
        ("projects", "required_annotations_per_task"),
        ("projects", "review_required"),
        ("projects", "completion_policy"),
        ("projects", "rejected_evaluations_count_as_valid"),
        ("rubrics", "status"),
        ("rubrics", "is_active"),
    ]
    assert dropped_columns == [
        ("rubrics", "is_active"),
        ("rubrics", "status"),
        ("projects", "rejected_evaluations_count_as_valid"),
        ("projects", "completion_policy"),
        ("projects", "review_required"),
        ("projects", "required_annotations_per_task"),
    ]
    assert any("'published'::rubric_status" in statement for statement in executed)
    assert any("task_status_phase_4_5" in statement for statement in executed)


def test_phase_five_migration_upgrade_and_downgrade_paths(monkeypatch) -> None:
    migration = load_reviewer_migration()
    created: list[str] = []
    dropped: list[str] = []
    constraints: list[str] = []
    rebuilt: list[str] = []
    added_columns: list[tuple[str, str]] = []
    altered_columns: list[tuple[str, str]] = []
    dropped_columns: list[tuple[str, str]] = []
    monkeypatch.setattr(
        migration.op,
        "create_table",
        lambda name, *columns, **kwargs: created.append(name),
    )
    monkeypatch.setattr(migration.op, "create_index", lambda *args, **kwargs: None)
    monkeypatch.setattr(migration.op, "execute", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        migration.op,
        "add_column",
        lambda table, column: added_columns.append((table, column.name)),
    )
    monkeypatch.setattr(
        migration.op,
        "alter_column",
        lambda table, column, **kwargs: altered_columns.append((table, column)),
    )
    monkeypatch.setattr(
        migration.op,
        "drop_column",
        lambda table, column: dropped_columns.append((table, column)),
    )
    monkeypatch.setattr(
        migration.op,
        "create_unique_constraint",
        lambda name, *args, **kwargs: constraints.append(name),
    )
    monkeypatch.setattr(migration.op, "drop_constraint", lambda *args, **kwargs: None)
    monkeypatch.setattr(migration.op, "drop_table", lambda name: dropped.append(name))
    monkeypatch.setattr(
        migration,
        "_rebuild_enum",
        lambda name, *args, **kwargs: rebuilt.append(name),
    )

    migration.upgrade()
    migration.downgrade()

    assert migration.down_revision == "20260722_0004"
    assert created == ["review_assignments", "review_comments", "review_history"]
    assert dropped == list(reversed(created))
    assert constraints == ["uq_evaluation_review_context"]
    assert rebuilt == ["user_role", "membership_role", "task_status"]
    assert added_columns == [("refresh_tokens", "last_activity_at")]
    assert altered_columns == [("refresh_tokens", "last_activity_at")]
    assert dropped_columns == [("refresh_tokens", "last_activity_at")]


def test_phase_five_point_five_workforce_migration_paths(monkeypatch) -> None:
    migration = load_workforce_migration()
    created: list[str] = []
    dropped: list[str] = []
    added_columns: list[tuple[str, str]] = []
    dropped_columns: list[tuple[str, str]] = []
    altered_columns: list[tuple[str, str]] = []
    monkeypatch.setattr(migration.op, "get_bind", lambda: object())
    monkeypatch.setattr(
        migration.op,
        "add_column",
        lambda table, column: added_columns.append((table, column.name)),
    )
    monkeypatch.setattr(
        migration.op,
        "drop_column",
        lambda table, column: dropped_columns.append((table, column)),
    )
    monkeypatch.setattr(
        migration.op,
        "alter_column",
        lambda table, column, **kwargs: altered_columns.append((table, column)),
    )
    monkeypatch.setattr(migration.op, "execute", lambda *args, **kwargs: None)
    monkeypatch.setattr(migration.op, "create_index", lambda *args, **kwargs: None)
    monkeypatch.setattr(migration.op, "drop_index", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        migration.op,
        "create_table",
        lambda name, *columns, **kwargs: created.append(name),
    )
    monkeypatch.setattr(migration.op, "drop_table", lambda name: dropped.append(name))
    monkeypatch.setattr(migration.project_membership_role, "create", lambda *args, **kwargs: None)
    monkeypatch.setattr(migration.project_membership_role, "drop", lambda *args, **kwargs: None)

    migration.upgrade()
    migration.downgrade()

    assert migration.down_revision == "20260722_0005"
    assert added_columns == [("users", "display_name"), ("users", "deleted_at")]
    assert altered_columns == [("users", "display_name")]
    assert created == ["project_memberships"]
    assert dropped == ["project_memberships"]
    assert dropped_columns == [("users", "deleted_at"), ("users", "display_name")]
