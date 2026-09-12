# Browser end-to-end acceptance testing

Mandatory Milestone 10 adds a real Chromium acceptance journey with Playwright. The suite exercises the deployed web UI and API together; it does not mock application requests.

The suite contains 17 serial tests for Owner/Admin, Organization Admin, two Annotators, and two Reviewers.

## Covered workflow

The serial acceptance journey deliberately shares the state created by its first setup step. It covers:

- Owner organization/project creation, readiness blocking, Admin navigation, project context, task totals, and refresh behavior.
- Admin-list search and pagination with URL, reload, and browser-history persistence.
- Workforce account creation, search/filtering, organization/project membership, editing, deactivation, and removal.
- Organization Admin sign-in, authorized organization/project context, and non-disclosing cross-organization denial.
- Structured-media validation, atomic multimodal batch creation, task editing/cancellation/removal, and atomic failure reporting.
- Published-rubric immutability and cloned-version metadata, instructions, playback/rejection guidance, select options, criterion ordering, and publication.
- Individual and atomic bulk assignment creation, workload context, search/filter refresh, reassignment, and cancellation.
- Annotator queue pagination and refresh, required-response validation, autosave, and submission.
- Reviewer assignment, return-for-correction, Annotator recovery and resubmission, then approval.
- Admin Review Recovery after Reviewer deactivation, structured reason display, manual recovery, and replacement Reviewer queue visibility.
- Role-denied direct URLs, cross-user/tenant isolation, deactivated-session denial, inactivity warning/continuation/automatic expiration, and Admin exclusion from the idle policy.
- Narrow-viewport navigation, semantic landmarks, keyboard focus, labeled controls, and logout.
- A post-journey API audit of tasks, assignment history and active uniqueness, terminal review state, review-recovery history, and duplicate-active-review prevention.
- Phase 6 canonical JSONL export creation, completed history, record count, protected download, and cross-tenant denial.

The setup uses the public API only to create deterministic prerequisite records. User-visible operations and assertions run in Chromium. Twelve assigned tasks force a second Annotator queue page, and eleven extra organizations force a second Admin page.

## Environment architecture and roles

GitHub Actions provisions a disposable PostgreSQL 17 service, applies the real Alembic migrations, bootstraps the synthetic Owner, starts the FastAPI and Next.js development servers, and waits for both health endpoints before launching Chromium. The fixture then creates an isolated second organization and deterministic accounts for Owner, Organization Admin, Annotator A, Annotator B, Reviewer A, and Reviewer B. Browser authentication uses the same cookie/session and authorization paths as the product.

The serial journey is intentional: it carries one evaluation from annotation through return, correction, approval, and a separate review-recovery scenario. The database is reset once before the suite, and the final integrity audit validates the accumulated history rather than recreating a disconnected state for each screen.

## Isolation and fixture policy

The suite must run only against a database literally named `rubricflow_e2e`. `scripts/reset-e2e-db.sh` refuses every other database name, reapplies all migrations, and bootstraps the dedicated test owner. The test accounts and passwords are synthetic, fixed, and valid only for the disposable E2E database.

Never point the reset script at a developer, staging, or production database. Do not reuse production credentials or data in this suite.

## Local execution

Start PostgreSQL with an empty `rubricflow_e2e` database and export the same runtime settings used by the application:

```sh
export DATABASE_URL='postgresql+psycopg://rubricflow:local_development_only@localhost:5432/rubricflow_e2e'
export JWT_SIGNING_SECRET='local-e2e-secret-with-at-least-32-bytes'
export CORS_ORIGINS='http://localhost:3000'
export ADMIN_BOOTSTRAP_EMAIL='e2e-owner@example.com'
export ADMIN_BOOTSTRAP_USERNAME='e2e-owner'
export ADMIN_BOOTSTRAP_PASSWORD='E2EOwnerPassword1!'
export NEXT_PUBLIC_API_URL='http://localhost:8000'
pip install -e 'apps/api[dev]'
pnpm install
pnpm --filter @rubricflow/web exec playwright install chromium
sh scripts/reset-e2e-db.sh
```

In separate terminals start the API and web application:

```sh
uvicorn rubricflow_api.main:app --app-dir apps/api/src --host 127.0.0.1 --port 8000
pnpm --filter @rubricflow/web dev
```

Then run:

```sh
pnpm e2e
```

Override `E2E_API_URL` and `E2E_WEB_URL` when the services use different local addresses.

## CI behavior and failure artifacts

The dedicated `e2e` GitHub Actions job provisions PostgreSQL 17, migrates and seeds the disposable database, starts both services, installs Playwright Chromium, and runs `pnpm e2e`. It is separate from the frontend, backend, and Compose jobs so browser regressions are visible as their own required signal.

On failure, CI retains the Playwright HTML report, traces, screenshots, videos, and API/web logs for 14 days in the `milestone-10-playwright-artifacts` artifact. Download the artifact, open `apps/web/playwright-report/index.html`, or inspect a trace with:

```sh
pnpm --filter @rubricflow/web exec playwright show-trace apps/web/test-results/<failed-test>/trace.zip
```

Playwright does not retry this stateful acceptance journey. A failure must be treated as a regression; do not mask it with retries or arbitrary sleeps.

## Troubleshooting

- If reset refuses to run, confirm the database URL ends in `/rubricflow_e2e`; the guard intentionally rejects every other database name.
- If service readiness fails, inspect the retained API and web logs before rerunning. A healthy API responds on `/health`, while the web server must serve `/login` from the same hostname configured in CORS.
- If a selector fails, inspect the trace's accessibility snapshot and prefer the control's role or label. Do not replace it with a timing delay or page-layout selector.
- If a serial test fails, treat all later tests as not executed. Reset the database and rerun the complete journey after correcting the first failure.
- For clock-controlled timeout failures, verify the logout network response and the following protected navigation; the production 8-minute warning and 10-minute expiration constants are not shortened.

## Defects found and corrected

Browser acceptance exposed and corrected test/integration defects before completion:

- Root-level Playwright invocation could not resolve the web package binary; the command is now package-scoped.
- Test-only account domains failed the production email validator; fixtures now use valid synthetic `example.com` addresses.
- A mixed `127.0.0.1`/`localhost` origin prevented stable Next.js hydration; service and CORS origins now use `localhost` consistently.
- Ambiguous global selectors matched navigation text, form labels, or the injected Next.js development toolbar; assertions now use exact, named application landmarks and controls.
- Stateful queue navigation could refresh before the preceding page request completed; the suite now waits for the visible page transition.
- Fixture creation initially added unassigned administration tasks before project activation and correctly failed readiness; readiness/activation now precedes those later workflow fixtures.
- Clock-controlled redirect assertions conflated the router scheduler with session invalidation; the test now proves the logout response succeeds and the next protected request redirects to login.
- Final acceptance review found important workflow assertions absent from the initial suite; browser-created onboarding, workforce lifecycle, rubric configuration, atomic task administration, Admin URL pagination, deactivated-route denial, and persisted-state invariants are now explicit regression tests.
- Admin organization search updated the server-side result but did not immediately commit the normalized search to the browser URL. The form now synchronizes both states in the same submission, with Chromium coverage for URL persistence.

No broad product redesign or database change was required.

## Known exclusions

- The suite uses public API setup for deterministic prerequisite records; user-facing lifecycle actions and all acceptance assertions run through Chromium.
- Binary upload/object-storage pipelines, signed URL resolution, analytics/reporting, exports, calibration, consensus adjudication, and other Phase 6 capabilities remain outside Phase 5.5.
- Playwright targets Chromium in CI. Cross-browser and mobile-device matrices can be added later without weakening this acceptance gate.
