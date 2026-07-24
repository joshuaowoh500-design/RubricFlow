#!/bin/sh
set -eu

docker compose exec --no-TTY api alembic downgrade base
docker compose exec --no-TTY api alembic upgrade 20260722_0003

docker compose exec --no-TTY db sh -c \
  'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' <<'SQL'
INSERT INTO users (id, email, username, password_hash, role, is_active, is_verified)
VALUES
  ('00000000-0000-0000-0000-000000000001', 'migration-admin@example.invalid',
   'migration-admin', 'not-used', 'admin', true, true),
  ('00000000-0000-0000-0000-000000000002', 'migration-annotator@example.invalid',
   'migration-annotator', 'not-used', 'annotator', true, true);

INSERT INTO organizations (id, name, slug, created_by_id)
VALUES (
  '00000000-0000-0000-0000-000000000010',
  'Migration verification',
  'migration-verification',
  '00000000-0000-0000-0000-000000000001'
);

INSERT INTO projects (
  id, organization_id, name, slug, project_type, status, created_by_id
)
VALUES (
  '00000000-0000-0000-0000-000000000020',
  '00000000-0000-0000-0000-000000000010',
  'Migration project',
  'migration-project',
  'text_evaluation',
  'active',
  '00000000-0000-0000-0000-000000000001'
);

INSERT INTO rubrics (
  id, organization_id, project_id, name, version, is_active, created_by_id, instructions
)
VALUES
  ('00000000-0000-0000-0000-000000000031',
   '00000000-0000-0000-0000-000000000010',
   '00000000-0000-0000-0000-000000000020',
   'Active migration rubric', 1, true,
   '00000000-0000-0000-0000-000000000001', '{}'::jsonb),
  ('00000000-0000-0000-0000-000000000032',
   '00000000-0000-0000-0000-000000000010',
   '00000000-0000-0000-0000-000000000020',
   'Inactive migration rubric', 2, false,
   '00000000-0000-0000-0000-000000000001', '{}'::jsonb);

INSERT INTO tasks (
  id, organization_id, project_id, external_id, task_type, source_payload,
  metadata, status, priority, created_by_id
)
VALUES (
  '00000000-0000-0000-0000-000000000040',
  '00000000-0000-0000-0000-000000000010',
  '00000000-0000-0000-0000-000000000020',
  'historical-completed',
  'text',
  '{"text":"historical"}'::jsonb,
  '{}'::jsonb,
  'completed',
  0,
  '00000000-0000-0000-0000-000000000001'
);

INSERT INTO task_assignments (
  id, task_id, annotator_id, assigned_by_id, status, assigned_at, submitted_at
)
VALUES (
  '00000000-0000-0000-0000-000000000050',
  '00000000-0000-0000-0000-000000000040',
  '00000000-0000-0000-0000-000000000002',
  '00000000-0000-0000-0000-000000000001',
  'submitted',
  now(),
  now()
);

INSERT INTO evaluation_sessions (
  id, organization_id, project_id, task_id, assignment_id, annotator_id,
  rubric_id, rubric_version, snapshot_schema_version, task_snapshot,
  media_snapshot, rubric_snapshot, status, lock_version, started_at, submitted_at
)
VALUES (
  '00000000-0000-0000-0000-000000000060',
  '00000000-0000-0000-0000-000000000010',
  '00000000-0000-0000-0000-000000000020',
  '00000000-0000-0000-0000-000000000040',
  '00000000-0000-0000-0000-000000000050',
  '00000000-0000-0000-0000-000000000002',
  '00000000-0000-0000-0000-000000000031',
  1,
  1,
  '{"marker":"task-before-4.5"}'::jsonb,
  '{"marker":"media-before-4.5"}'::jsonb,
  '{"marker":"rubric-before-4.5"}'::jsonb,
  'submitted',
  1,
  now(),
  now()
);
SQL

docker compose exec --no-TTY api alembic upgrade head

docker compose exec --no-TTY db sh -c \
  'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' <<'SQL'
DO $$
BEGIN
  IF (SELECT status::text FROM rubrics WHERE id = '00000000-0000-0000-0000-000000000031')
      IS DISTINCT FROM 'published' THEN
    RAISE EXCEPTION 'active rubric was not migrated to published';
  END IF;
  IF (SELECT status::text FROM rubrics WHERE id = '00000000-0000-0000-0000-000000000032')
      IS DISTINCT FROM 'archived' THEN
    RAISE EXCEPTION 'inactive rubric was not migrated to archived';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM projects
    WHERE id = '00000000-0000-0000-0000-000000000020'
      AND required_annotations_per_task = 1
      AND review_required
      AND completion_policy::text = 'all_assigned'
      AND NOT rejected_evaluations_count_as_valid
  ) THEN
    RAISE EXCEPTION 'project defaults were not populated correctly';
  END IF;
  IF (SELECT status::text FROM tasks WHERE id = '00000000-0000-0000-0000-000000000040')
      IS DISTINCT FROM 'completed' THEN
    RAISE EXCEPTION 'historical completed task changed during upgrade';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM evaluation_sessions
    WHERE id = '00000000-0000-0000-0000-000000000060'
      AND task_snapshot ->> 'marker' = 'task-before-4.5'
      AND media_snapshot ->> 'marker' = 'media-before-4.5'
      AND rubric_snapshot ->> 'marker' = 'rubric-before-4.5'
  ) THEN
    RAISE EXCEPTION 'evaluation snapshots changed during upgrade';
  END IF;
END $$;

UPDATE tasks
SET status = 'awaiting_review'
WHERE id = '00000000-0000-0000-0000-000000000040';

INSERT INTO users (
  id, display_name, email, username, password_hash, role, is_active, is_verified
)
VALUES (
  '00000000-0000-0000-0000-000000000003',
  'Migration Reviewer',
  'migration-reviewer@example.invalid',
  'migration-reviewer',
  'not-used',
  'reviewer',
  true,
  true
);

INSERT INTO organization_memberships (
  id, organization_id, user_id, membership_role, is_active
)
VALUES (
  '00000000-0000-0000-0000-000000000070',
  '00000000-0000-0000-0000-000000000010',
  '00000000-0000-0000-0000-000000000003',
  'reviewer',
  true
);

INSERT INTO review_assignments (
  id, organization_id, project_id, task_id, evaluation_id, annotator_id,
  reviewer_id, assigned_by_id, assignment_method, status, lock_version,
  evaluation_snapshot, submission_time, started_at
)
VALUES (
  '00000000-0000-0000-0000-000000000080',
  '00000000-0000-0000-0000-000000000010',
  '00000000-0000-0000-0000-000000000020',
  '00000000-0000-0000-0000-000000000040',
  '00000000-0000-0000-0000-000000000060',
  '00000000-0000-0000-0000-000000000002',
  '00000000-0000-0000-0000-000000000003',
  '00000000-0000-0000-0000-000000000001',
  'manual',
  'in_progress',
  1,
  '{"marker":"review-submission-snapshot"}'::jsonb,
  now(),
  now()
);

INSERT INTO review_comments (
  id, review_assignment_id, author_id, comment
)
VALUES (
  '00000000-0000-0000-0000-000000000081',
  '00000000-0000-0000-0000-000000000080',
  '00000000-0000-0000-0000-000000000003',
  'Preserve this until the Phase Five downgrade.'
);

INSERT INTO review_history (
  id, review_assignment_id, reviewer_id, action, previous_status, new_status,
  comments_snapshot
)
VALUES (
  '00000000-0000-0000-0000-000000000082',
  '00000000-0000-0000-0000-000000000080',
  '00000000-0000-0000-0000-000000000003',
  'started',
  'assigned',
  'in_progress',
  '{"comments":[]}'::jsonb
);
SQL

docker compose exec --no-TTY api alembic downgrade 20260722_0003

docker compose exec --no-TTY db sh -c \
  'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' <<'SQL'
DO $$
BEGIN
  IF (SELECT status::text FROM tasks WHERE id = '00000000-0000-0000-0000-000000000040')
      IS DISTINCT FROM 'completed' THEN
    RAISE EXCEPTION 'awaiting_review was not mapped safely during downgrade';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM rubrics
    WHERE id = '00000000-0000-0000-0000-000000000031' AND is_active
  ) OR NOT EXISTS (
    SELECT 1 FROM rubrics
    WHERE id = '00000000-0000-0000-0000-000000000032' AND NOT is_active
  ) THEN
    RAISE EXCEPTION 'rubric lifecycle was not reversed during downgrade';
  END IF;
  IF EXISTS (
    SELECT 1
    FROM pg_type enum_type
    JOIN pg_enum enum_value ON enum_value.enumtypid = enum_type.oid
    WHERE enum_type.typname = 'task_status' AND enum_value.enumlabel = 'awaiting_review'
  ) THEN
    RAISE EXCEPTION 'awaiting_review enum value remained after downgrade';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_type WHERE typname IN ('rubric_status', 'completion_policy')) THEN
    RAISE EXCEPTION 'Phase 4.5 enum types remained after downgrade';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM users
    WHERE id = '00000000-0000-0000-0000-000000000003'
      AND role::text = 'annotator'
      AND NOT is_active
  ) THEN
    RAISE EXCEPTION 'reviewer identity was not preserved safely during downgrade';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM organization_memberships
    WHERE id = '00000000-0000-0000-0000-000000000070'
      AND membership_role::text = 'annotator'
      AND NOT is_active
  ) THEN
    RAISE EXCEPTION 'reviewer membership was not preserved safely during downgrade';
  END IF;
  IF EXISTS (
    SELECT 1 FROM pg_type enum_type
    JOIN pg_enum enum_value ON enum_value.enumtypid = enum_type.oid
    WHERE enum_type.typname IN ('user_role', 'membership_role')
      AND enum_value.enumlabel = 'reviewer'
  ) THEN
    RAISE EXCEPTION 'reviewer enum value remained after downgrade';
  END IF;
  IF to_regclass('public.review_assignments') IS NOT NULL
      OR to_regclass('public.review_comments') IS NOT NULL
      OR to_regclass('public.review_history') IS NOT NULL THEN
    RAISE EXCEPTION 'Phase Five review tables remained after downgrade';
  END IF;
END $$;
SQL

docker compose exec --no-TTY api alembic upgrade head
