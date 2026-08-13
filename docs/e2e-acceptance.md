# Browser end-to-end acceptance testing

Mandatory Milestone 10 adds a real Chromium acceptance journey with Playwright. The suite exercises the deployed web UI and API together; it does not mock application requests.

The suite contains 11 serial tests for Owner/Admin, Organization Admin, Annotator, and Reviewer roles.

## Covered workflow

The serial acceptance journey deliberately shares the state created by its first setup step. It covers:

- Admin navigation, project context, task totals and refresh behavior.
- Organization Admin sign-in, authorized organization/project context, and non-disclosing cross-organization denial.
- Admin task validation and the published-rubric lifecycle boundary.
- Individual and atomic bulk assignment creation, workload context, search/filter refresh, reassignment, and cancellation.
- Annotator queue pagination and refresh, required-response validation, autosave, and submission.
- Reviewer assignment, return-for-correction, Annotator recovery and resubmission, then approval.
- Admin Review Recovery after Reviewer deactivation, structured reason display, manual recovery, and replacement Reviewer queue visibility.
- Role-denied direct URLs, cross-user isolation, inactivity warning/continuation/automatic expiration, Admin exclusion from the idle policy, narrow-viewport navigation, landmarks, keyboard focus, and logout.

The setup uses the public API only to create deterministic prerequisite records. User-visible operations and assertions run in Chromium. Twelve assigned tasks force a second Annotator queue page.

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

## Defects found and corrected

Browser acceptance exposed and corrected test/integration defects before completion:

- Root-level Playwright invocation could not resolve the web package binary; the command is now package-scoped.
- Test-only account domains failed the production email validator; fixtures now use valid synthetic `example.com` addresses.
- A mixed `127.0.0.1`/`localhost` origin prevented stable Next.js hydration; service and CORS origins now use `localhost` consistently.
- Ambiguous global selectors matched navigation text, form labels, or the injected Next.js development toolbar; assertions now use exact, named application landmarks and controls.
- Stateful queue navigation could refresh before the preceding page request completed; the suite now waits for the visible page transition.
- Fixture creation initially added unassigned administration tasks before project activation and correctly failed readiness; readiness/activation now precedes those later workflow fixtures.
- Clock-controlled redirect assertions conflated the router scheduler with session invalidation; the test now proves the logout response succeeds and the next protected request redirects to login.

No broad product redesign or database change was required.

## Known exclusions

- The suite uses public API setup for deterministic prerequisite records; user-facing lifecycle actions and all acceptance assertions run through Chromium.
- Binary upload/object-storage pipelines, signed URL resolution, analytics/reporting, exports, calibration, consensus adjudication, and other Phase 6 capabilities remain outside Phase 5.5.
- Playwright targets Chromium in CI. Cross-browser and mobile-device matrices can be added later without weakening this acceptance gate.
