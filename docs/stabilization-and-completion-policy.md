# Phase 4.5 stabilization and completion policy

Phase 4.5 introduced the rubric and completion-policy foundation later consumed by the Phase Five
reviewer workflow. This document retains the Phase 4.5 rules and notes where Phase Five now owns
the transition.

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

Without required review, a valid annotation is an evaluation whose assignment is `submitted` or
`approved` and whose evaluation is `submitted`. With required review, only an approved submitted
evaluation counts. A reviewer-rejected evaluation counts only when
`rejected_evaluations_count_as_valid` is explicitly enabled. The extra setting makes the
exception visible and auditable rather than silently changing rejection semantics.

For threshold policies (`minimum_required` and `first_valid_submission`), satisfying the policy
advances the task even if surplus assignments or reviews still exist. Those records are retained
and are not silently deleted or rewritten; assignment, review, and task lifecycles remain
separate.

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
2. Without required review, satisfying the completion policy completes the task. With required
   review, submitted outcomes remain `awaiting_review` until reviewed outcomes satisfy the policy.
3. If the policy is not satisfied and any assignment is `in_progress`, the task is
   `in_progress`.
4. If the policy is not satisfied and an assignment is `returned`, the task is `returned`; an
   ordinary `assigned` assignment makes the task `assigned`.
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

Phase Five implements the return transition: the assignment moves to `returned`, its evaluation
reopens without deleting responses, and the task recalculates to `returned` (or `in_progress`
when annotation resumes). See [Reviewer workflow](reviewer-workflow.md).

## Evaluation rubric selection

Starting a new evaluation selects the highest-version `published` rubric in the task's project.
Drafts and archives are ignored. If no published rubric exists, the API returns `409 Conflict`
with `Project has no published rubric`. The selected rubric version and complete rubric snapshot
are stored on the evaluation session.

## Phase boundary

Reviewer approval, rejection, correction returns, comments, history, and workload assignment are
implemented in Phase Five. Analytics, export, signed media resolution, monitoring, and a visual
rubric builder remain outside this phase.
