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
