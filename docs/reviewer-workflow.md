# Reviewer workflow

Phase Five places an auditable review boundary between annotation submission and final task completion. Reviewers have a dedicated account role plus active `reviewer` organization and project memberships where they work. They cannot use Annotator or Admin endpoints, cannot modify rubrics, and cannot review an evaluation they annotated. Resource lookups always include the review owner and active organization membership so another reviewer or another tenant receives a non-disclosing `404`.

## Assignment and workload

When an evaluation is submitted for a project with `review_required=true`, the service automatically selects the eligible reviewer with the fewest active review assignments. Candidate ordering is deterministic when workloads tie. Automatic selection locks the organization row so concurrent submissions within one tenant do not select against the same stale workload snapshot.

If no reviewer is available, the task remains `awaiting_review`. An Owner or organization Admin may assign it later with the manual endpoint or retry automatic assignment. A partial unique index allows only one `assigned` or `in_progress` review per evaluation. Completed and cancelled review rows remain as history, so a corrected resubmission creates a new review cycle without erasing the previous return. An approval or rejection is terminal for that evaluation and cannot be assigned another review cycle.

The project Admin's [review recovery queue](review-recovery.md) identifies
unassigned, cancelled, and ineligible review work. It supports automatic retry,
manual assignment, and versioned reassignment while preserving prior cycles.

Each review assignment stores the evaluation's submission time and a complete immutable copy of the submitted evaluation presented to that reviewer. Returned queue entries retain their original ordering context, and earlier review details remain historically accurate after the live evaluation is corrected. Disabling review for a project is serialized with assignment and decision mutations, then cancels its active reviews before recalculating tasks. Deactivating a Reviewer account also cancels all of that reviewer's active work, allowing safe reassignment without restoring stale authority after reactivation.

Reviewer assignment, account deactivation, and membership removal lock the
Reviewer account and organization membership in a consistent order. This
serializes eligibility checks with deactivation so concurrent requests cannot
strand active work on an inactive Reviewer. The global worker-status endpoint
is limited to Annotator and Reviewer accounts whose active organizations are
all managed by the acting Owner or organization Admin.

## Lifecycle

```mermaid
stateDiagram-v2
    [*] --> assigned: manual or automatic assignment
    assigned --> in_progress: reviewer starts
    assigned --> completed: decision
    in_progress --> completed: decision
    assigned --> cancelled: reviewer membership removed
    in_progress --> cancelled: reviewer membership removed
    completed --> [*]
```

A completed review records exactly one decision:

- `approved`: the annotation assignment becomes `approved`; the evaluation remains locked and submitted.
- `rejected`: the evaluation becomes locked and rejected. Whether it satisfies the task policy is controlled by `rejected_evaluations_count_as_valid`.
- `returned`: the evaluation reopens as `in_progress`, the annotation assignment becomes `returned`, stored responses remain intact, and the task becomes `returned`. Resubmission creates a new review assignment.

Return comments are exposed read-only in the Annotator evaluation workspace so the correction request is actionable.

Rejection and return both require a reason. Each mutation locks the project and review rows and checks the review version. Decisions also lock the evaluation, annotation assignment, and task before updating them. A duplicate or stale action receives `409 Conflict` and cannot add a second decision. A return is rejected when another review has already completed the task, so terminal task work cannot be reopened.

## Task completion policies

For review-required projects, only reviewed outcomes count:

- an approved submitted evaluation is valid;
- a reviewer-rejected evaluation is valid only when rejected evaluations are explicitly configured to count;
- an unreviewed submission keeps the task at `awaiting_review`;
- a returned annotation takes precedence and moves the task to `returned` until annotation resumes;
- `all_assigned` requires all non-cancelled annotation assignments to be terminal, no unresolved reviews, and at least one valid reviewed outcome;
- `minimum_required` and `first_valid_submission` complete when their reviewed threshold is met.

Explicitly cancelled or completed tasks remain terminal.

## Comments and history

Review comments are append-only rows. A comment is either overall or linked to a criterion ID from the evaluation's immutable rubric snapshot. Unknown criterion IDs are rejected. There are no update or delete endpoints, and comments cannot be added after the review completes.

History rows are also append-only. Assignment, start, approval, rejection, return, and automatic cancellation record the reviewer, timestamp, previous review state, new state, and a decision-time snapshot of all review comments. The review assignment's evaluation snapshot separately preserves the exact submitted answers under review. Matching audit events are stored in the platform audit log.

## Known Phase Five boundaries

Phase Five does not implement reviewer calibration, consensus adjudication, analytics, notification delivery, or private-object signed URL generation. Phase 6 Milestone 1 can export canonical final review outcomes as documented in [Dataset export and delivery](dataset-export.md). Evaluation media continues to require browser-loadable HTTPS URLs.

The Phase Five downgrade removes review-only tables. Reviewer accounts and memberships are preserved by mapping them to inactive Annotator records before the PostgreSQL enum types are rebuilt; this avoids destructive user deletion or accidental access after rollback. A `returned` task is mapped to `assigned`, the nearest Phase 4.5 state.
