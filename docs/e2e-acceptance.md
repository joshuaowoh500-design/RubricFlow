# Browser end-to-end acceptance testing

Mandatory Milestone 10 adds a real Chromium acceptance journey with Playwright. The suite exercises the deployed web UI and API together; it does not mock application requests.

## Covered workflow

The serial acceptance journey deliberately shares the state created by its first setup step. It covers:

- Admin navigation, project context, task totals and refresh behavior.
- Admin task validation and the published-rubric lifecycle boundary.
- Annotator queue pagination and refresh, required-response validation, autosave, and submission.
- Reviewer assignment, return-for-correction, Annotator recovery and resubmission, then approval.
- Role-denied direct URLs, inactivity warning/continuation/logout, narrow-viewport navigation, landmarks, and keyboard focus.

The setup uses the public API only to create deterministic prerequisite records. User-visible operations and assertions run in Chromium. Twelve assigned tasks force a second Annotator queue page.

## Isolation and fixture policy

The suite must run only against a database literally named `rubricflow_e2e`. `scripts/reset-e2e-db.sh` refuses every other database name, reapplies all migrations, and bootstraps the dedicated test owner. The test accounts and passwords are synthetic, fixed, and valid only for the disposable E2E database.

Never point the reset script at a developer, staging, or production database. Do not reuse production credentials or data in this suite.

## Local execution

Start PostgreSQL with an empty `rubricflow_e2e` database and export the same runtime settings used by the application:

```sh
export DATABASE_URL='postgresql+psycopg://rubricflow:local_development_only@localhost:5432/rubricflow_e2e'
export JWT_SIGNING_SECRET='local-e2e-secret-with-at-least-32-bytes'
export CORS_ORIGINS='http://127.0.0.1:3000'
export ADMIN_BOOTSTRAP_EMAIL='e2e-owner@example.test'
export ADMIN_BOOTSTRAP_USERNAME='e2e-owner'
export ADMIN_BOOTSTRAP_PASSWORD='E2EOwnerPassword1!'
export NEXT_PUBLIC_API_URL='http://127.0.0.1:8000'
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

Playwright retries once in CI and does not retry locally. A repeated failure must be treated as a regression; do not mask it with higher retry counts or arbitrary sleeps.
