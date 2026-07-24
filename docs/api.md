# API reference

All endpoints use the existing HttpOnly cookie or Bearer-token authentication. Request bodies reject unknown fields. Reviewer endpoints require a `reviewer` account and an active Reviewer membership in the review's organization.

## Admin workforce management

`GET /admin/users` returns an organization-scoped paginated workforce directory.
It supports `organization_id`, `project_id`, `search`, `role`,
`organization_role`, `project_role`, `status`, `page`, and `page_size`. Results
include display name, username, email, account role/status, and organization and
project memberships. Users outside the acting Admin's complete managed scope are
not disclosed.

- `POST /admin/users` creates an Annotator, Reviewer, or Organization Admin and
  its initial organization membership.
- `PATCH /admin/users/{user_id}` edits display name, username, or email.
- `PATCH /admin/users/{user_id}/role` changes the account role and compatible
  membership roles when no active work remains.
- `PATCH /admin/users/{user_id}/status` activates or deactivates an account.
- `DELETE /admin/users/{user_id}` soft-removes a previously deactivated account.
- Organization membership supports `POST`, role `PATCH`, and `DELETE` under
  `/admin/organizations/{organization_id}/members`.
- Project membership supports `GET`, `POST`, role `PATCH`, and `DELETE` under
  `/admin/projects/{project_id}/members`.

Ownership changes require an active Owner, the final Owner is protected, project
membership removal is blocked by active work, and cross-organization access
returns a non-disclosing `404`. Dormant memberships remain discoverable only to
Admins whose managed scope fully contains the account, which permits safe UI
re-addition without disclosing another organization's users. See
[Admin workforce management](workforce-management.md).

## Project onboarding and readiness

- `GET /admin/projects/{project_id}/readiness` returns the ordered setup
  checklist, prerequisite counts, blocking reasons, activation-specific
  blockers, and allowed lifecycle transitions.
- `PATCH /admin/projects/{project_id}/status` enforces the transition matrix and
  rejects draft activation until the readiness prerequisites are complete.
- Assignment creation returns `409` until a published rubric exists.
- Batch, task, assignment, and reassignment creation return `409` while a
  project is paused, completed, or archived.

Readiness is derived from current records under organization authorization; it
does not trust or persist client-provided checklist state. Cross-organization
project identifiers return a non-disclosing `404`. See
[Organization and project onboarding](project-onboarding.md).

## Authentication session endpoints

- `POST /auth/login` creates access and rotating refresh cookies.
- `POST /auth/refresh` rotates the refresh token without counting background traffic as Annotator activity. It returns `401` and clears cookies when an Annotator refresh family has been inactive for ten minutes.
- `POST /auth/activity` records meaningful activity for the authenticated Annotator refresh family. It is intentionally called only from browser user-interaction handling. Admin and Reviewer families receive `403`; an expired Annotator family receives `401`, is revoked, and has its cookies cleared.
- `POST /auth/logout` revokes the presented refresh-token family and clears both authentication cookies.

## Reviewer accounts and organization membership

- `POST /admin/reviewers` creates a Reviewer account. Body fields match Annotator creation: `email`, `username`, and `password`.
- `PATCH /admin/users/{user_id}/status` is limited to Annotator and Reviewer accounts whose active organizations are all managed by the acting Owner or organization Admin. Reviewer deactivation cancels all active review assignments before the account is disabled.
- `POST /admin/organizations/{organization_id}/members` adds the account with `membership_role: "reviewer"`.
- `DELETE /admin/organizations/{organization_id}/members/{user_id}` deactivates membership and cancels that reviewer's active review assignments with history and audit records.

Reviewer assignment and both deactivation paths lock the Reviewer account and
organization membership in a consistent order. Concurrent assignment cannot
leave active work owned by a Reviewer whose account or membership was disabled.

## Review assignment administration

- `POST /admin/evaluations/{evaluation_id}/review-assignment` manually assigns an eligible reviewer. Body: `{ "reviewer_id": "uuid" }`.
- `POST /admin/evaluations/{evaluation_id}/review-assignment/auto` selects the least-loaded eligible reviewer.
- `GET /admin/evaluations/{evaluation_id}/review-assignments` lists every retained review cycle.
- `GET /admin/reviews/{review_id}` returns evaluation, comments, and immutable history for organization oversight. Admins cannot use Reviewer decision endpoints.

Annotation submission also attempts automatic assignment. If no eligible reviewer exists, the submission remains valid and can be assigned later.

## Reviewer queue

`GET /reviewer/reviews` returns a standard paginated response. Items include priority, project, rubric/version, annotator username, task external ID, submission time, assignment method, status, and decision.

Query parameters:

- `queue`: `pending` (default), `returned`, `completed`, or `all`;
- `status`: explicit review assignment status; when supplied it overrides the queue's status selection;
- `decision`: `approved`, `rejected`, or `returned`;
- `project_id`: organization-scoped project UUID;
- `search`: task external ID, project, rubric, or annotator username;
- `sort`: `priority` (default) or `submitted_at`;
- `order`: `desc` (default) or `asc`;
- `page` and `page_size` (maximum 100).

`GET /reviewer/reviews/{review_id}` returns the immutable submitted-evaluation snapshot owned by that review cycle, current comments, and complete review history. Later Annotator corrections do not rewrite an earlier cycle's responses.

## Review mutations

Every mutation includes the current review `version`.

- `POST /reviewer/reviews/{review_id}/start` with `{ "version": 0 }`.
- `POST /reviewer/reviews/{review_id}/comments` with `version` and a non-empty `comments` list.
- `POST /reviewer/reviews/{review_id}/approve` with `version` and optional `comments`.
- `POST /reviewer/reviews/{review_id}/reject` with `version`, required `reason`, and optional criterion comments.
- `POST /reviewer/reviews/{review_id}/return` with `version`, required `reason`, and optional criterion comments.

A comment has `{ "criterion_id": "uuid-or-null", "comment": "text" }`. A null criterion means an overall comment. Returns preserve existing evaluation responses but require the annotator to submit again.

Expected errors:

- `403` for the wrong account role;
- non-disclosing `404` when the review is not owned by the current Reviewer or its membership is inactive;
- `409` for a stale version, completed/cancelled review, duplicate or terminal assignment, disabled project review, terminal-task return, or evaluation not ready for review;
- `422` for self-review, blank comments/reasons, or a criterion outside the evaluation snapshot.
