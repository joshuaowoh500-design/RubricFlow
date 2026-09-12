# Architecture

RubricFlow is a monorepo with a Next.js web application, a FastAPI service, shared TypeScript packages, and PostgreSQL. Phase Two established the identity boundary: users, rotating refresh-token sessions, authentication audit logs, and role isolation. Phase Three added organization membership, projects, versioned rubrics, ordered criteria, task batches, flexible task payloads, and assignment queues. Phase Four added snapshot-driven evaluation sessions, typed criterion responses, normalized media presentation, optimistic autosave, rejection, terminal submission locking, queue navigation, and an Admin read-only result view. Phase 4.5 added immutable published rubrics, annotation completion policies, and the `awaiting_review` task boundary. Phase Five adds isolated Reviewer identities, manual and workload-balanced automatic review assignment, filtered reviewer queues, immutable comments/history, approval, rejection, correction returns, and completion-policy integration. Phase 6 Milestone 1 adds controlled JSONL dataset delivery; analytics remains reserved for later milestones.

Dataset export eligibility is a backend service over canonical task,
assignment, evaluation, and final-review state. It excludes active, cancelled,
returned, and superseded work and respects project rejection policy. A
tenant-bound job row freezes schema version, filters, artifact bytes, counts,
safe filename, and SHA-256 checksum in one transaction. Completed artifacts are
immutable and downloaded only through project authorization; worker identities
are organization-scoped pseudonyms. The synchronous job boundary can move to a
worker/object-store implementation later without changing the public contract.
See [Dataset export and delivery](dataset-export.md).

Phase 5.5 Milestone 1 adds the Admin workforce control plane. User-facing
identity data is stored on the account, account removal preserves historical
audit references, and project memberships are tenant-bound through composite
foreign keys to both the project and organization membership. Organization
scope checks use non-disclosing responses, ownership transitions protect the
final active Owner, and project membership removal cannot strand active work.
See [Admin workforce management](workforce-management.md).

Phase 5.5 Milestone 2 adds derived project readiness rather than a second
mutable onboarding state. The API counts eligible project workforce, published
rubrics, task inventory, assignment coverage, and Reviewer availability from
the constrained domain tables. Draft activation locks the project before
evaluating those prerequisites. Work-creation guards share one service across
individual and bulk APIs, so paused, completed, and archived projects cannot
accept new batches, tasks, assignments, or reassignments. See
[Organization and project onboarding](project-onboarding.md).

Phase 5.5 Milestone 3 completes the Admin rubric builder on top of the existing
versioned rubric tables. Browser and API validation share the same type-aware
contract for score bounds, select options, option comment requirements,
exclusive options, maximum selections, and final rationale. Draft saves,
criterion mutations, and publication use the existing rubric row lock.
Published and archived versions stay immutable, and cloning deep-copies JSON
instructions and criterion configuration into a new draft. See
[Complete rubric builder](rubric-builder.md).

Phase 5.5 Milestone 4 adds a structured task-ingestion boundary over the
existing flexible JSON storage. Typed request validation constrains media
shape, project/task compatibility, HTTPS sources, translation pairs,
preference comparisons, and multimodal diversity before persistence. Batch
plus task creation uses one transaction, so validation or uniqueness failures
cannot leave partial inventory. Pending-task edits and deletion lock the task
and reject any assignment history; cancellation locks and closes active
assignments. See [Task and media ingestion](task-media-ingestion.md).

Review assignments duplicate the evaluation's organization, project, task, and annotator context and enforce it with a composite foreign key. A database check prevents self-review, lifecycle checks keep status/decision/timestamps coherent, and each cycle owns an immutable submitted-evaluation snapshot. One partial unique index permits only one active review assignment per evaluation, while another prevents contradictory terminal approval/rejection outcomes. Returned cycles remain available for correction history. Review decisions lock project, review, evaluation, annotation assignment, and task state in a consistent transaction; a version counter rejects stale actions. See [Reviewer workflow](reviewer-workflow.md) for the lifecycle and [API reference](api.md) for the Phase Five endpoints.

Annotator sessions have an additional refresh-family inactivity boundary. Meaningful browser events call a dedicated continuation endpoint, while background API requests, token refresh, and autosave do not change the family activity timestamp. The browser warns at eight minutes and expires at ten, with cross-tab state synchronized through `BroadcastChannel`. The server independently rejects and revokes an idle Annotator refresh family at ten minutes. Eligibility comes from the authenticated database account role; Admin accounts—including organization owners—and Reviewer accounts retain the existing session lifecycle. See [Authentication architecture](authentication.md).
