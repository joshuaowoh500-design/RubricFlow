# Review recovery

Phase 5.5 Mandatory Milestone 6 adds an Admin **Review recovery** section to each
project. It lists reviewable submitted evaluations that have no usable active
Reviewer, including never-assigned evaluations, cancelled assignments, and active
assignments whose Reviewer account or required membership is no longer eligible.

Each queue row shows human-readable project, task, Annotator, current or previous
Reviewer, review/evaluation/task state, recovery reason, timestamps, and review
cycle. Admins can refresh the state, open evaluation or immutable review detail,
retry workload-balanced automatic assignment, select an eligible Reviewer for
manual assignment, or transactionally reassign stale active work.

## Eligibility and lifecycle

Both automatic and manual assignment require an active Reviewer account, active
Reviewer organization membership, and active Reviewer project membership. The
Annotator who submitted the evaluation is excluded. Workload counts and automatic
selection use existing active review assignments and deterministic least-loaded
ordering.

Reassignment cancels the prior active review and records its history before
creating the successor. Completed approval or rejection remains terminal;
historical decisions, comments, evaluation snapshots, and earlier review cycles
are never rewritten. Version checks reject stale reassignment and decision
actions. The existing partial unique index prevents two active reviews for the
same evaluation.

Structured recovery reasons are:

- no eligible Reviewer;
- automatic assignment failed;
- Reviewer inactive;
- Reviewer organization or project membership removed;
- Reviewer otherwise ineligible;
- review assignment cancelled;
- stale active review assignment;
- evaluation awaiting review without an active Reviewer.

## Concurrency and authorization

Recovery uses deterministic organization, project, Reviewer eligibility,
evaluation, and review locks. PostgreSQL tests cover concurrent manual recovery,
automatic versus manual recovery, reassignment versus Reviewer decision,
Reviewer deactivation, project-membership removal, and evaluation resubmission.
Database uniqueness remains the final active-review guard.

Owner and Organization Admin access is organization-scoped. Reviewer and
Annotator accounts are denied, and cross-organization identifiers return a
non-disclosing `404`.

## Scope boundary

Milestone 6 adds no database migration. It does not add force approval, force
completion, analytics, dashboards, notifications, or Phase 6 functionality.
Milestone 7 has not started.
