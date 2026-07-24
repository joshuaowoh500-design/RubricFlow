# Admin workforce management

Phase 5.5 Milestone 1 makes workforce administration available through the web
application at `/admin/workforce`. An Admin can create and manage Annotator,
Reviewer, and additional Organization Admin accounts without database access or
manual API calls.

## Identity and account lifecycle

Every user has a display name, username, email address, account role, and account
status. Internal UUIDs remain API identifiers but are not used as the primary
label in workforce screens.

Account states are:

- **active**: the user may authenticate and perform work allowed by RBAC;
- **inactive**: authentication is blocked, refresh families are revoked, and
  active Annotator or Reviewer work is cancelled consistently;
- **removed**: a soft-deleted audit identity. Removal requires prior
  deactivation and no active work. Historical foreign keys and audit records
  remain intact.

Account-role changes are transactional. Active work must be resolved first, and
all active organization and project membership roles are changed to the
compatible role. Ownership must be transferred before an Owner can become a
Reviewer or Annotator.

## Organization authorization

The workforce directory is restricted to users whose active organizations are
all managed by the acting Owner or Organization Admin. Requests involving an
unmanaged organization or a user with memberships outside the actor's scope
return a non-disclosing `404`.

Only an active Owner may grant or remove ownership. The final active Owner
cannot be removed, deactivated, or changed to another role. Owner checks lock
the organization and count only active, non-removed accounts.

## Project memberships

Project memberships record an explicit `admin`, `annotator`, or `reviewer`
project role and are constrained to a user who already belongs to the same
organization. Composite foreign keys prevent a membership from crossing project
or organization boundaries.

The Admin assignment UI uses active project Annotator memberships. Removing a
project Annotator or Reviewer membership is rejected while active assignments
or reviews remain. Removing an organization membership also deactivates that
user's project memberships. A previously removed organization membership stays
available to the same fully scoped Admin for reactivation through the UI; it
does not restore authentication or work access until explicitly re-added.

## Web workflow

The workforce screen supports:

- organization and project context selection;
- account creation for all three administrative workforce types;
- search by display name, username, or email;
- role and account-status filters;
- inline identity editing;
- activation, deactivation, and soft removal;
- adding an existing managed user to another organization;
- organization role changes, including Owner-only ownership changes;
- project membership addition and removal;
- explicit confirmations, success messages, validation errors, refresh, and
  pagination.

## API surface

- `GET /admin/users`
- `POST /admin/users`
- `PATCH /admin/users/{user_id}`
- `PATCH /admin/users/{user_id}/role`
- `PATCH /admin/users/{user_id}/status`
- `DELETE /admin/users/{user_id}`
- `POST /admin/organizations/{organization_id}/members`
- `PATCH /admin/organizations/{organization_id}/members/{user_id}`
- `DELETE /admin/organizations/{organization_id}/members/{user_id}`
- `GET /admin/projects/{project_id}/members`
- `POST /admin/projects/{project_id}/members`
- `PATCH /admin/projects/{project_id}/members/{user_id}`
- `DELETE /admin/projects/{project_id}/members/{user_id}`

All mutations are audited. Unknown request fields are rejected.
