# Pagination and refresh audit

Mandatory Milestone 7 audited every major list contract and its web consumer before
changing behavior.

| Area | Backend before Milestone 7 | Web before Milestone 7 | Finding |
| --- | --- | --- | --- |
| Organizations | `Page`, 25 default, bounded to 100 | Read only `items` from page 1 | Later organizations silently truncated; no search, refresh, or URL state |
| Projects | `Page`, status filter | Read only `items` from page 1 | Later projects silently truncated; no search, controls, refresh, or URL state |
| Organization members | `Page`, active only | Workforce directory used `/admin/users` | No member search/status contract and contextual consumers over-fetched |
| Project members | `Page`, active only | Project screen read only page 1 | Later members silently truncated; no filters/refresh |
| Workforce directory | `Page`, bounded filters and tenant-safe count | Visible pagination existed | Page/filter state was local only; context helper fetched every page into memory |
| Rubrics/criteria | Small lifecycle configuration lists | Fully rendered | Intentionally retained as bounded project configuration, not operational queues |
| Task batches | Unbounded list | Fully rendered | Unbounded operational grouping list |
| Tasks | `Page`, status/batch/Annotator/priority/external ID | Project screen read only page 1 | Missing task-type filter; later tasks silently truncated; mutations edited local slice |
| Assignments | `Page`, comprehensive filters | Pagination existed | State was local only; mutation refresh could leave an empty out-of-range page; task selector fetched every page |
| Evaluations | `Page`, status/Annotator/task/batch/date/outcome | Project screen read only page 1 | No review-status or task-text search; UUID-first Annotator display; no controls/refresh/URL state |
| Annotator queue | `Page`, bounded and owner-scoped | Read only page 1 | Later assignments silently truncated; no refresh or changing-data correction |
| Reviewer queue | `Page`, search/queue/sort | Visible pagination existed | State was local only; no explicit refresh or page clamp after decisions/reassignment |
| Review recovery | `Page`, reason/search | Visible pagination existed | State was local only; successful recovery could leave an invalid final page |
| Assignment workloads/recovery Reviewer choices | Unbounded derived context | Select-option context | Retained as bounded eligibility/context data, not a primary record list |

The standardized operational contract is one-based `page`, bounded `page_size`
(maximum 100), tenant-scoped counts before response construction, deterministic
primary and UUID secondary ordering, and `Page` metadata (`items`, `page`,
`page_size`, `total`, `pages`). Web consumers preserve meaningful state in URL
query parameters, expose explicit refresh, and clamp after a shrinking result set.
