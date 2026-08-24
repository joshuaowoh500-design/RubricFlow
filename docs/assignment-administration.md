# Assignment administration

Phase 5.5 Mandatory Milestone 5 makes the existing assignment lifecycle fully
operable from the Admin project workspace.

Admins select human-readable tasks, batches, and eligible Annotators. Individual
assignment supports an optional timezone-aware expiration. Bulk assignment accepts
selected tasks or every assignable task in a selected batch and one or more
Annotators; the existing backend bulk endpoint remains atomic, so any conflict
rolls back the complete request.

The assignment list provides pagination, task/Annotator search, status,
Annotator, task, batch, and expiration filters. Rows show task, batch, Annotator,
status, timestamps, evaluation state, and review state. Detail expands the same
context with audit-backed lifecycle history.

Active assignments may be explicitly cancelled after confirmation. Reassignment
cancels the existing active assignment and creates a new assignment in one
transaction, preserving the prior record and audit history. The domain has no
separate unassignment lifecycle; cancellation is the authoritative operation.

## Eligibility and transaction boundaries

Assignment creation requires an active Annotator account, active Annotator
organization membership, and active Annotator project membership. It rejects
terminal tasks, prohibited project states, missing published rubrics, incompatible
roles, and duplicate active task/Annotator pairs.

Individual, bulk, cancellation, and reassignment operations follow deterministic
user, organization-membership, project-membership, project, task, and assignment
row locking where those rows apply. PostgreSQL regression coverage verifies
duplicate assignment, Annotator deactivation, project-membership removal, project
lifecycle, task cancellation, and reassignment races. Database partial uniqueness
continues to guarantee at most one active assignment for a task/Annotator pair.

Workload counts are operational context derived from existing assignments. They
are not analytics, reporting, or a Phase 6 dashboard.

## Scope boundary

Milestone 5 adds no database migration or separate unassignment state. Analytics,
notifications, calibration, export, and Phase 6 capabilities remain excluded.
