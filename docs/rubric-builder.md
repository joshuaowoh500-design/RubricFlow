# Complete rubric builder

Phase 5.5 Milestone 3 exposes the existing rubric domain through the Admin
project workspace. An Admin can create a rubric, select its draft version, and
configure the full rubric without calling the REST API directly.

## Rubric-level settings

The builder edits the rubric name, description, instruction heading, evaluation
instructions, playback guidance, rejection guidance, and ordered rejection
reasons. Each rejection reason has a stable value, display label, and an
optional required-comment rule. Empty or duplicate reason values and missing
labels are rejected before a request is sent.

## Criterion settings

The builder supports all persisted criterion types:

- numeric score, including optional integer minimum and maximum bounds;
- single select, including display style and option-specific supporting
  comments;
- multi-select, including maximum selections, option-specific supporting
  comments, and mutually exclusive options;
- boolean;
- text, including final-rationale designation and maximum length;
- rejection reason, including normal-field rendering when explicitly selected.

Every criterion also supports a title, description, helper text, and
required/optional setting. Criteria can be created, edited, deleted, and moved
up or down. Delete operations compact the persisted display order so a later
create cannot collide with a stale position.

## Validation contract

The browser validates the complete payload before save and shows errors next to
the affected field. The API remains authoritative and applies the same shape
rules on create, update, and publish:

- select criteria require unique, non-empty options;
- option comment and exclusivity rules must reference configured options;
- exclusivity and maximum-selection rules require multi-select;
- score bounds require a numeric criterion and the minimum cannot exceed the
  maximum;
- options require a select criterion;
- final rationale requires text and a rubric may publish with at most one final
  rationale;
- a rubric requires at least one criterion before publication.

Publication is blocked while rubric or criterion edits are unsaved. Published
and archived versions remain read-only. The existing clone/version flow performs
a deep copy into a new draft, and the archive rules remain unchanged.

## Authorization and concurrency

The builder uses the existing organization-scoped Admin APIs. Annotator and
Reviewer accounts receive `403`, while resources outside an Admin's active
organization scope return a non-disclosing `404`. Draft mutations and publish
operations lock the rubric row, preserving the existing concurrent publication
and version-number safeguards.

## Migration and phase boundary

No migration is required. Milestone 3 uses the existing rubric, criterion, and
JSON configuration columns and strengthens request-level validation only.

The builder uses accessible move controls rather than drag-and-drop. Rubric
templates, rubric import, task/media ingestion, and all Milestone 4 capabilities
remain deferred. Analytics, reporting, exports, calibration, notifications,
consensus adjudication, and dashboards remain outside Phase 5.5.
