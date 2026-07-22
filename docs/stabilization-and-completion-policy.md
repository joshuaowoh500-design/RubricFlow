# Phase 4.5 stabilization and completion policy

Phase 4.5 prepares RubricFlow for the reviewer workflow without implementing reviewer actions.
It adds an explicit rubric publishing lifecycle, project-level annotation completion policy, and
the `awaiting_review` task state.

## Rubric lifecycle

Rubrics move through these states:

- `draft`: editable and unavailable to annotators.
- `published`: immutable and eligible for new evaluation sessions.
- `archived`: immutable and unavailable to new evaluation sessions.

New rubrics always start as drafts. Publishing validates that the version is positive, the
instruction snapshot is valid, at least one criterion exists, display orders are unique, every
criterion configuration is valid for its type, and no more than one text criterion is marked as
the final rationale. A rejected publication records `rubric_publish_failed`; successful
transitions record `rubric_published` or `rubric_archived`.

Published rubrics are never edited in place. `POST /admin/rubrics/{rubric_id}/versions` copies a
rubric's instructions and criteria into a new draft with the next project version number. It does
not change the source version and records `rubric_version_created`.

Rubric mutations lock the source rubric row so publishing cannot race a draft edit or criterion
change. Version creation additionally locks the project row, serializing next-version allocation
and preventing concurrent requests from selecting the same version number. Archiving also locks
the project row so concurrent archive requests cannot each remove what they observed as the other
published version.

An administrator cannot archive the only published rubric for a project while active
`assigned`, `in_progress`, or `returned` assignments remain. Another published version must be
available first. Existing evaluation sessions retain their stored rubric, task, and media
snapshots even if a live rubric is later archived.

At migration time, the Phase Four `is_active` flag is translated as follows:

- active rubrics become `published`;
- inactive rubrics become `archived`.

The downgrade reverses this mapping, treating only `published` rubrics as active.

Lifecycle administration uses these endpoints:

- `PATCH /admin/projects/{project_id}/rubrics/{rubric_id}` edits draft metadata and instructions;
- `POST /admin/rubrics/{rubric_id}/publish` validates and publishes a draft;
- `POST /admin/rubrics/{rubric_id}/archive` archives a published rubric;
- `POST /admin/rubrics/{rubric_id}/versions` creates the next draft version.

## Project completion settings

Each project has these settings:

- `required_annotations_per_task`, an integer of at least 1;
- `review_required`, defaulting to `true`;
- `completion_policy`, defaulting to `all_assigned`;
- `rejected_evaluations_count_as_valid`, defaulting to `false`.

The supported policies are:

- `all_assigned`: every non-cancelled assignment must be terminal and at least one valid
  annotation must exist.
- `minimum_required`: the number of valid annotations must reach
  `required_annotations_per_task`.
- `first_valid_submission`: one valid annotation is sufficient.

Administrators replace the complete four-field setting group with
`PATCH /admin/projects/{project_id}/settings`. The API validates the annotation minimum, records
the previous and current settings in an audit event, and recalculates tasks in that project.

A valid annotation is an evaluation whose assignment is `submitted` or `approved` and whose
evaluation is `submitted`. A `rejected` evaluation counts only when
`rejected_evaluations_count_as_valid` is explicitly enabled. The extra setting makes the
exception visible and auditable rather than silently changing rejection semantics.

For threshold policies (`minimum_required` and `first_valid_submission`), satisfying the policy
advances the task even if surplus assignments still exist. Those assignments are not silently
deleted or rewritten; assignment and task lifecycle remain separate. Phase Five can decide
whether reviewer actions should cancel or retain surplus work.

## Assignment status handling

- `assigned`: active work that has not started.
- `in_progress`: active annotation work currently underway.
- `returned`: active work reopened for annotation; it does not count as a terminal annotation.
- `submitted`: terminal assignment outcome. Its evaluation counts only when submitted, or when a
  rejected evaluation is explicitly configured to count.
- `approved`: terminal assignment outcome. A submitted evaluation attached to it remains valid.
- `cancelled`: excluded from `all_assigned` and from valid annotation counts.
- `expired`: terminal for `all_assigned`, but it contributes no valid annotation by itself.

Because `all_assigned` also requires a valid annotation, a task with only rejected, cancelled, or
expired work does not become reviewable under the default configuration.

## Central task status calculation

All assignment and evaluation transitions use one task lifecycle calculation:

1. Explicitly `completed` and `cancelled` tasks remain terminal. In particular, project-setting
   changes do not reopen historical completed work.
2. If the completion policy is satisfied, the task becomes `awaiting_review` when
   `review_required` is true, otherwise `completed`.
3. If the policy is not satisfied and any assignment is `in_progress`, the task is
   `in_progress`.
4. If the policy is not satisfied and any assignment is `assigned` or `returned`, the task is
   `assigned`.
5. Otherwise the task is `pending`.

The calculation locks the task row before reading assignments and evaluations. Concurrent
submissions, rejections, cancellations, expirations, and settings changes therefore serialize the
derived task-status write instead of overwriting one another with a stale result.

Project-setting changes recalculate applicable non-terminal tasks. The migration itself does not
recalculate task state, and tasks already marked `completed` remain completed during upgrade or
later setting changes.

Every editable evaluation mutation rechecks assignment expiration while holding the assignment
row lock before writing. Once an in-progress assignment expires, its existing session remains
available for read-only history but cannot be resumed, autosaved, reset, submitted, or rejected.

The Phase Five return transition is designed now: when a reviewer returns work, the assignment
will move to `returned`. Valid annotation counting joins through assignment status, so the prior
submitted evaluation no longer satisfies the policy and the task recalculates to `assigned` (or
`in_progress` when annotation resumes). Phase 4.5 does not expose reviewer return, approval, or
adjudication endpoints.

## Evaluation rubric selection

Starting a new evaluation selects the highest-version `published` rubric in the task's project.
Drafts and archives are ignored. If no published rubric exists, the API returns `409 Conflict`
with `Project has no published rubric`. The selected rubric version and complete rubric snapshot
are stored on the evaluation session.

## Phase Five boundary

This phase intentionally does not add reviewer approval, reviewer return, adjudication,
analytics, export, signed media resolution, monitoring, or a visual rubric builder. The
`awaiting_review` state and return-aware calculation are the handoff points for that work.
