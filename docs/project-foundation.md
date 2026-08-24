# Project and assignment foundation

## Organization boundary and permissions

An organization is RubricFlow's tenant boundary. Every project, rubric, and task carries an organization relationship, directly or through its project. API handlers resolve the authenticated user's active organization membership before returning or mutating a resource. Cross-organization identifiers return `404` so they do not disclose whether another tenant's resource exists.

System roles and organization membership roles are deliberately separate:

- A system `admin` may create an organization and becomes its `owner`.
- Active organization `owner` and `admin` members may manage that organization's members, projects, rubrics, batches, tasks, and assignments.
- Only an active organization `owner` may add or remove another owner, and the API will not deactivate the final active owner membership.
- An organization `annotator` must also have the system `annotator` role and may only list their own assignments or retrieve a task through their own assignment.
- Removing an Annotator deactivates the membership, cancels their active assignments in the organization, recalculates the affected task statuses, and preserves the history and audit trail.

The frontend route guard improves navigation, but the backend membership check is authoritative.

## Project lifecycle

New projects begin in `draft`. Supported transitions are:

- `draft` → `active` or `archived`
- `active` → `paused`, `completed`, or `archived`
- `paused` → `active`, `completed`, or `archived`
- `completed` → `archived`
- `archived` is terminal

Sending the current status is idempotent. Unsupported reversals return `409`.
Activating a draft also requires the project readiness checklist to pass.
Reactivating a paused project rechecks its operational rubric and Reviewer
availability. See [Organization and project onboarding](project-onboarding.md).

## Rubric structure

A project may have multiple uniquely numbered rubric versions. Each rubric contains ordered criteria. Criterion positions are unique within a rubric and reorder requests must contain each current criterion exactly once. Deletion compacts stored positions. Supported criterion shapes are numeric score, single select, multi-select, boolean, text, and rejection reason. Score ranges are type-bound and constrained; option lists are unique and non-empty; supporting-comment, exclusive-option, maximum-selection, and final-rationale configuration is validated on save and publication. Admins can manage the full model through the [complete rubric builder](rubric-builder.md).

## Task data model

Task batches optionally group task inventory. Each task has a project-unique external ID, controlled status, non-negative priority, one of seven supported task types, a structured JSON source payload, and JSON metadata. The Admin UI creates text, image, audio, video, multimodal, translation, and preference-comparison tasks without exposing JSON. Uploaded media binaries are never stored in PostgreSQL. Browser-loadable HTTPS media URLs are accepted; direct object-store references remain deferred until a signed-URL resolver exists.

Composite database constraints guarantee that a rubric or task's `organization_id` matches its referenced project and that a non-null task `batch_id` belongs to the same project as the task. These invariants apply to API operations, migrations, and direct database writes.

Individual and bulk creation use the same validation rules. Bulk requests are capped at 1,000 records and are committed atomically. The batch-with-tasks endpoint also includes the batch row in that transaction, preventing an invalid import from leaving an empty batch.
Batch and task creation is available only while a project is `draft` or
`active`; paused, completed, and archived projects reject new work.

## Assignment lifecycle

Assignments support `assigned`, `in_progress`, `submitted`, `returned`, `approved`, `cancelled`, and `expired`. Phase Three exposes assignment, cancellation/reassignment, queue retrieval, and the transition from `assigned` or `returned` to `in_progress`. A partial unique database index prevents the same Annotator from holding duplicate active (`assigned`, `in_progress`, or `returned`) assignments for one task.

New assignments require a published project rubric and a project status of
`draft` or `active`. This prevents an Annotator from receiving work that cannot
open an evaluation and prevents paused or terminal projects from accumulating
new work.

Before queue, detail, start, or navigation operations, the API compares active assignment expiration timestamps in UTC. Navigation expires all overdue active assignments for the Annotator before calculating Previous and Next. Overdue assignments transition to `expired`, cannot be started, produce an audit event, and return their task to `pending` when no other active assignment or terminal evaluation remains.

Phase Four evaluation submission moves the assignment to `submitted`. The evaluation status distinguishes normal `submitted` outcomes from `rejected` outcomes while preserving a single terminal assignment lifecycle state. Downstream reviewer transitions are not exposed yet.

## Pagination and filtering

Paginated endpoints return:

```json
{
  "items": [],
  "page": 1,
  "page_size": 25,
  "total": 0,
  "pages": 0
}
```

Page size is limited to 100. Project task filters include status, batch ID, active assigned Annotator ID, exact priority, and partial external ID. Project assignment filters include status and Annotator ID. The Annotator queue can filter by assignment status and project ID.

## Audit coverage

Audit events record organization creation, member changes, project creation and lifecycle changes, rubric and criterion changes, batch/task creation, assignment, cancellation/reassignment, and assignment start. Event details contain identifiers and counts, never credentials, tokens, or raw secrets.

## Intentionally out of scope

- media upload, object storage, and signed URL resolution
- reviewer approval, return, adjudication, and reopening
- analytics

Controlled JSONL export of eligible canonical outcomes is documented in
[Dataset export and delivery](dataset-export.md). Broader dataset analytics,
reporting, and transformation remain out of scope.
