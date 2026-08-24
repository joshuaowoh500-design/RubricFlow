# Task and media ingestion

Phase 5.5 Milestone 4 makes task inventory creation available in the project
**Tasks** section without REST clients, raw JSON, SQL, or CLI operations.

## Supported task types

Project type determines the default structured task form:

- text tasks contain one bounded text item;
- image, audio, and video tasks contain one browser-loadable HTTPS media URL;
- multimodal tasks contain at least two items with different media types;
- translation tasks contain source and translation text, roles, and languages;
- preference-comparison tasks contain candidate A and candidate B in a
  preference-pair layout.

Each form also supports a project-unique external ID, non-negative priority,
optional batch, source name/reference/language, media labels and accessibility
metadata, and key/value task metadata. The browser validates required fields,
URL safety, item uniqueness, task-specific shape, and duplicate metadata before
submitting. The API independently applies the same domain constraints.

## Individual and batch creation

Individual creation commits one task. Batch creation sends the batch definition
and one to 1,000 structured task entries to a single transactional endpoint.
All entries are validated before persistence. A uniqueness or database failure
rolls back the batch and every entry. The UI reports its pending count and then
either the full success count or `0 of N` with an explicit no-partial-save
message.

The inventory list displays project name, batch name, task type, external ID,
and status rather than internal identifiers.

## Lifecycle and authorization

Task creation is permitted only for draft and active projects. Paused,
completed, and archived projects show disabled creation controls and are also
rejected by the API.

A pending task with no assignment history can be fully edited or removed.
Non-terminal tasks can be cancelled; cancellation also cancels active
assignments in the same transaction. Completed and already-cancelled tasks are
immutable. Every operation uses organization/project manager authorization,
and cross-organization identifiers produce non-disclosing `404` responses.

Assignment creation continues to require a published rubric. Project readiness
derives task inventory from non-cancelled tasks and refreshes after create,
cancel, or remove operations.

## Storage and limitations

RubricFlow stores text and media metadata, not uploaded binary files. Image,
audio, and video sources must already be browser-loadable HTTPS URLs without
embedded credentials. HTTP and direct `s3://`, `gs://`, or `storage://`
references are rejected.

External cloud storage, uploads, signed URL resolution, import-file parsing,
analytics, exports, reporting, dashboards, notifications, and calibration are
outside Milestone 4. Assignment administration and review recovery are documented
separately; Milestone 7 has not started.
