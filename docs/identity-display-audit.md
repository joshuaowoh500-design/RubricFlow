# Milestone 9 identity and display audit

The Milestone 9 audit covered administrator, annotator, and reviewer surfaces before implementation. It found user-visible transport identifiers in evaluation batch context, evaluation annotator context, and criterion-specific review history, plus inconsistent raw enum and timestamp rendering.

## Display standard

- People use a display name first. Usernames support operational disambiguation; email is limited to authorized administrative selectors where duplicate names can affect assignment decisions.
- Tasks use their external ID, optionally paired with the human-readable task type.
- Projects, batches, rubrics, roles, statuses, assignment methods, and timestamps use consistent human-readable labels.
- Deleted or unavailable actors use an explicit fallback such as `Former user` instead of leaking an internal identifier.

## Intentional internal identifiers

UUIDs remain in API transport, route parameters, React keys, form values, authorization checks, and database relationships. These uses are implementation details and are not rendered as user-facing labels. No database migration is required for this milestone.

## API enrichment and query shape

Evaluation lists join their existing batch context and evaluation details load project, batch, annotator, and audit-actor display context. Review queues reuse the existing annotator join; review details resolve project, task, annotator, reviewer, comment-author, and history-actor context with bounded queries. The enrichment preserves existing organization and project authorization boundaries and does not introduce per-row identity lookups.
