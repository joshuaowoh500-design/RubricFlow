# Evaluation engine

## Lifecycle and immutable context

Opening an owned assignment calls `POST /annotator/assignments/{assignment_id}/evaluation`. The API resumes the existing session or atomically creates one, marks the assignment and task in progress, and records `evaluation_started`. A unique assignment constraint prevents duplicate sessions during concurrent starts.

The new session stores schema-versioned snapshots of the task payload and metadata, normalized media configuration, rubric identity and version, instructions, rejection reasons, and every ordered criterion. Evaluation reads and validation use these snapshots rather than mutable live rubric rows. Later rubric or task edits therefore cannot reinterpret work already in progress.

Session states are `draft`, `in_progress`, `submitted`, and `rejected`. Autosave and reset accept only draft or in-progress sessions. Submitted and rejected are the two locked terminal states and make all Annotator mutation endpoints return a conflict. There is no separate `locked` lifecycle value because it would duplicate those terminal states. Phase Five returns an evaluation to `in_progress`, preserves its responses, exposes immutable reviewer feedback, and requires a new submission without replacing historical review records.

Task status is recalculated from every assignment and valid evaluation after lifecycle changes. Phase 4.5 makes that calculation project-policy-aware and introduces `awaiting_review`; see [Stabilization and completion policy](stabilization-and-completion-policy.md) for the authoritative transition rules. An explicitly cancelled task is never reopened by recalculation.

## Response storage and validation

`evaluation_responses` stores one row per session and criterion. It preserves a criterion snapshot and uses typed numeric, boolean, text, and selected-option columns. A database check constraint rejects values that do not match the stored response type, while the service validates criterion IDs, numeric boundaries, configured options, selection counts, comment rules, and text limits against the session snapshot.

Normal submission validates all required criteria, configured final rationale, `Other` supporting comments, and mutually exclusive no-issue options. Errors are keyed by criterion ID and no terminal state is written when validation fails. Duplicate submission of an already submitted session is idempotent.

Rejection uses reasons snapshotted from rubric instructions. A reason can require an additional comment. Rejection bypasses normal score completion, creates exactly one rejection row, sets the session to `rejected`, completes the assignment, and records `evaluation_rejected`.

## Autosave and concurrency

The browser separates the server snapshot, current local values, dirty criterion IDs, field errors, and save/submission state. Changed responses are debounced and sent in a bounded bulk request; a manual Save action is always available. The UI displays `Saving`, `Saved`, `Save failed`, or `Save conflict`. Local values remain in memory after failures.

Every mutation includes the last observed session version. The API conditionally increments `lock_version` only when both the version and editable status match. Stale tabs receive `409` and cannot overwrite newer data. Temporary server failures receive one bounded retry; a conflict requires refresh. Task content and answers are not placed in persistent browser storage. Only the non-sensitive instruction-collapse preference is stored locally.

Audit events cover evaluation start, autosave, individual response changes, failed submission validation, submission, and rejection. Admin detail lookup filters these rows by evaluation ID in SQL, supported by a PostgreSQL JSON-expression index. Reopen is reserved as a future event.

## Normalized media payload

Tasks may include a validated `source_payload.media` object:

```json
{
  "layout": "side_by_side",
  "items": [
    {
      "id": "source",
      "label": "Original video",
      "media_type": "video",
      "url": "https://media.example.invalid/source.mp4",
      "language": "ja",
      "role": "source"
    },
    {
      "id": "candidate",
      "label": "Candidate video",
      "media_type": "video",
      "url": "https://media.example.invalid/candidate.mp4",
      "language": "en",
      "role": "candidate"
    }
  ]
}
```

Supported layouts are `single`, `side_by_side`, `stacked`, `prompt_and_response`, and `preference_pair`. Supported item types are text, image, audio, and video. Text is stored inline with a bounded length. Binary media is never stored in PostgreSQL; image, audio, and video items must contain browser-loadable HTTPS URLs without embedded credentials. Direct `s3://`, `gs://`, `storage://`, and plain HTTP references are rejected until a backend signed-URL resolver exists. Media errors are shown without logging private URLs, and media never autoplays.

Legacy task payloads without `media` are normalized into a single text item when the session starts.

## Dynamic renderer mapping

The renderer sorts the criterion snapshot by `display_order` and maps types as follows:

| Criterion type | Control |
| --- | --- |
| `numeric_score` | One-click rating buttons for compact ranges; number input for large ranges |
| `single_select` | Radio group, or dropdown when configured or the option list is long |
| `multi_select` | Checkboxes with exclusive-option and supporting-comment behavior |
| `boolean` | Yes and No buttons |
| `text` | Bounded textarea with character count |
| `rejection_reason` | Rejection dialog unless explicitly configured as a normal field |

Names, descriptions, required markers, helper text, ranges, options, and final-rationale behavior all come from configuration. The autodubbing file in `docs/examples` is a seed example, not renderer code.

## UI architecture

The desktop workspace uses a low-distraction split screen: task media in an independently scrollable left panel and instructions plus one continuous vertical form on the right. Reject and Submit remain visible near the bottom. On narrow screens the panels become one column with media above the form and no horizontal scrolling.

Instructions default to expanded and can be collapsed. Autosave state stays visible beside the task heading. A compact footer shows Previous, queue position, and Next; navigation warns when local changes are unsaved. Successful submission or rejection switches all controls to read-only and keeps navigation available.

Before Previous and Next are calculated, every overdue active assignment for the current Annotator is expired. Default navigation contains assigned, in-progress, returned, submitted, and approved assignments, while cancelled and expired assignments are excluded. An explicit status filter replaces that default, and the current assignment must belong to the filtered result.

All inputs have labels, errors are linked to fieldsets, focus moves to the first invalid field, dialogs have accessible names and Escape handling, and controls retain visible browser focus. Keyboard support includes numeric keys for a focused rating, normal Tab navigation, Control/Command+S to save, Control/Command+Enter to submit, and `R` to open rejection outside text fields.

## Authorization and tenant boundaries

Annotator evaluation queries join the session to its assignment, task, and active organization membership. Only the assigned Annotator can read or mutate the session. Organization managers can read results only through an active membership in the session organization. Cross-organization identifiers produce non-disclosing `404` responses.

Composite foreign keys bind a session to matching organization, project, task, assignment, Annotator, and rubric contexts. API clients cannot supply response types or validation boundaries. Text and selected-option payload sizes are bounded. Instruction content is rendered as plain text rather than injected HTML.

## Admin read-only queue and Phase Five

`GET /admin/projects/{project_id}/evaluations` provides pagination and filters for status, Annotator, task, batch, completion dates, and submitted/rejected outcome. `GET /admin/evaluations/{evaluation_id}` returns snapshots, responses, rejection data, timestamps, and an audit summary. The Admin project page lists these results and opens a read-only detail route at `/admin/evaluations/{evaluation_id}`.

Phase Five adds reviewer assignment, approval, rejection, correction returns, and reopening. Those actions create their own audit events and immutable history, retain the original snapshots and Annotator responses, and use explicit state transitions. See [Reviewer workflow](reviewer-workflow.md).
