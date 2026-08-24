# Organization and project onboarding

Phase 5.5 Milestone 2 adds a guided Admin setup path from organization creation
through project activation. Creating an organization opens its project list, and
creating a project opens the project workspace. The **Overview** section contains
the authoritative readiness checklist and links directly to the relevant
settings, workforce, rubric, task, and assignment screens.

## Readiness rules

`GET /admin/projects/{project_id}/readiness` calculates readiness from current
database state. No separate mutable checklist is stored. A draft project is
ready to activate only when:

- its validated completion settings require at least one annotation per task;
- it has at least one active project Annotator whose account and organization
  membership are also active;
- it has at least one published rubric;
- it has at least one non-cancelled task;
- every non-cancelled task has the configured number of active assignments, or
  has already advanced to review/completion;
- when review is enabled, its organization has at least one eligible Reviewer
  whose account and Reviewer membership are active.

The response includes counts, ordered checklist items, all missing
prerequisites, activation-specific blockers, and transitions allowed from the
current lifecycle state. Organization authorization uses the same
non-disclosing `404` behavior as other Admin project endpoints.

Draft activation is evaluated while the project row is locked. Concurrent
configuration and activation requests therefore cannot activate a project from
stale readiness state. Reactivating a paused project rechecks the operational
rubric and Reviewer prerequisites without requiring already-completed tasks to
receive new assignments.

## Sequencing safeguards

Assignments cannot be created until a published rubric exists. This moves the
error to the Admin action that creates unusable work instead of waiting for an
Annotator to start it.

Task batches, individual or bulk tasks, new assignments, and reassignment may
only be created while the project is `draft` or `active`. Paused, completed,
and archived projects reject these mutations with `409 Conflict`. Cancelling
existing work remains available so Administrators can safely resolve it.

Completion settings cannot be changed after a project is completed or archived.
The lifecycle transition matrix remains:

- `draft` → `active` or `archived`;
- `active` → `paused`, `completed`, or `archived`;
- `paused` → `active`, `completed`, or `archived`;
- `completed` → `archived`;
- `archived` is terminal.

## Phase boundary

This milestone reuses the existing rubric, task, assignment, workforce, and
project-settings interfaces. It does not add the visual rubric builder, file
import, bulk task mapping, templates, or any Milestone 3 and later capability.
No database migration is required because readiness is derived from existing
constrained records.
