# Dataset export and delivery

Phase 6 Milestone 1 turns reviewed RubricFlow outcomes into controlled,
training-ready JSON Lines artifacts. Exports are project- and tenant-scoped,
privacy-minimal, checksummed, and immutable after completion. They are not raw
database dumps.

## Eligibility policy

Canonical result eligibility and outcome filtering are implemented in
`export_service.eligible_evaluations_query`. The creation route separately
enforces the project-lifecycle precondition: the project must be active,
paused, completed, or archived, so draft projects cannot export. Every exported
line must belong to the requested organization and project.

The task must be `completed`. In-progress, returned, pending, awaiting-review,
and cancelled tasks are excluded. For projects with review enabled, the
evaluation must have a completed final review:

- an approved review is eligible only while the evaluation remains `submitted`
  and its annotation assignment is `approved`;
- a rejected review is eligible only when the project explicitly configures
  rejected evaluations to count as valid and the evaluation is `rejected`;
- returned and cancelled review cycles are historical and never become the
  canonical exported review.

For projects without review, a completed task's submitted evaluation is
eligible. A rejected evaluation is eligible only under the same explicit
project policy. Cancelled or active annotation assignments are never exported.
If no canonical records match, creation returns `422` and does not retain an
empty export job.

## JSONL schema version 1.0

JSONL is the only Milestone 1 format. Each UTF-8 line is one canonical
task/evaluation result and contains these stable top-level fields:

```json
{
  "schema_version": "1.0",
  "organization": { "id": "uuid", "name": "Acme" },
  "project": { "id": "uuid", "name": "Quality", "project_type": "text_evaluation" },
  "task": {},
  "rubric": {},
  "evaluation": {},
  "review": {},
  "provenance": {}
}
```

`task` preserves the evaluation-time immutable task snapshot: external ID,
task type, structured source payload, metadata, and normalized media, plus the
optional batch identity/name and priority. It does not re-read mutable task
content as the canonical evaluated input. Media stays in its existing
representation: text plus browser-loadable HTTPS references and metadata.
Export generation never downloads or proxies media.

`rubric` preserves the rubric ID/version and complete immutable evaluation
snapshot, including instructions, ordered criteria, required flags, score
bounds, options, and configuration. `evaluation` contains typed canonical
criterion responses, final rationale, rejection information when applicable,
submitted timestamp, snapshot schema version, and a pseudonymous Annotator
reference. `review` is null without review or contains the canonical final
cycle, decision, pseudonymous Reviewer reference, permitted comments, and
completion timestamp.

`provenance` records export time and ID, schema version, source project/task,
evaluation and rubric snapshot identities, assignment identity, and canonical
outcome. Timestamps use ISO 8601, enums use documented strings, JSON keys are
serialized deterministically, and NaN/Infinity are rejected.

## Identity and privacy

Worker email, username, and display name are not included. Annotators and
Reviewers use stable organization-scoped SHA-256-derived references. The Admin
history API may display the requester's display name because it is already an
authorized workforce surface, but that identity is not written into the
dataset artifact. Passwords, tokens, refresh records, secrets, and raw audit
content are never selected.

## Jobs, storage, and integrity

`dataset_exports` stores the job metadata and immutable artifact bytes in
PostgreSQL. This avoids arbitrary filesystem paths, traversal, overwrite, and
partial-file exposure in the current single-service architecture. Every job
has exactly one of `pending`, `processing`, `completed`, or `failed` status.
Milestone 1 executes synchronously behind that lifecycle; a row lock and
single-use transition prevent a job from executing twice.

Completion atomically stores the exact filters, schema version, record count,
artifact size, safe generated filename, bytes, and SHA-256 checksum. Completed
records reject later updates both through the ORM and through a PostgreSQL
trigger, including SQLAlchemy Core, bulk, and direct-SQL update paths. A newer
dataset always creates a new export.
Handled generation failures become terminal `failed` jobs with a generic safe
reason and no artifact; validation failures create no job.

Database-backed artifacts are intentionally the simplest robust Milestone 1
design. A future object-store implementation can replace the blob with an
opaque internal object key while retaining the API, job lifecycle, checksum,
authorization, and immutable schema contract. Raw storage locations must never
enter API responses.

## Filters and APIs

Creation accepts only controlled fields: `batch_id`, `task_type`,
`final_outcome`, `submitted_from`, and `submitted_to`. Dates must be
timezone-aware and ordered. Review outcome filters must match the project's
review and rejection policy; arbitrary query expressions are not accepted.

- `POST /admin/projects/{project_id}/exports`
- `GET /admin/projects/{project_id}/exports`
- `GET /admin/projects/{project_id}/exports/{export_id}`
- `GET /admin/projects/{project_id}/exports/{export_id}/download`

History is deterministically ordered by creation time then export ID and uses
the standard bounded pagination response. Downloads require a completed
artifact and return `application/x-ndjson`, attachment disposition, checksum
digest, and `nosniff`. Every lookup first authorizes the project and then binds
the export to the same organization/project, so guessed cross-tenant or
cross-project IDs return non-disclosing `404` responses.

Export request, completion, failure, and download events are audited without
artifact contents, credentials, or secrets.

## Admin UI

The project `Exports` section creates filtered JSONL exports and shows paginated
history with requested and completed timestamps, requester, status, format,
schema version, record count, checksum summary, failure reason, refresh, and
completed download action. It never shows
the internal artifact bytes or a storage path and contains no analytics.

## Development and testing

Apply the Alembic migration before using the endpoints. Backend tests cover
eligibility, canonical review cycles, snapshots/responses, privacy, checksum,
immutability, filters, pagination, safe download, authorization, tenant/project
scope, audit events, failures, single execution, policy-valid no-review
rejections, deterministic criterion ordering, and database-level immutability.
Frontend tests cover form, history, loading/error/failure states, refresh,
download visibility, and no artifact-path leakage. The Playwright journey
creates and downloads a real reviewed export, parses its JSONL, verifies schema,
content, size, and checksum, and proves an unauthorized organization context
receives 404.

## Current limitations

- JSONL only; lossy CSV flattening is not implemented.
- Synchronous execution and database-backed artifacts suit the current project
  scale; distributed workers and object storage remain future-compatible work.
- Media binaries are not downloaded, uploaded, proxied, or signed.
- Analytics, dashboards, quality reporting, calibration, consensus
  adjudication, notifications, and monitoring are not part of this milestone.
