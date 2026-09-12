# RubricFlow

Enterprise AI evaluation, annotation, review, and dataset management platform for training and validating large language models.

The repository includes the monorepo foundation, secure authentication, organization/project/rubric/task assignment workflows, the universal evaluation engine, the Phase Five reviewer workflow, and controlled Phase 6 JSONL dataset delivery. Analytics remains intentionally out of scope.

## Repository layout

```text
apps/web              Next.js frontend
apps/api              FastAPI backend and Alembic migrations
packages/ui           Shared React UI package
packages/config       Shared TypeScript configuration
packages/types        Shared TypeScript types
docs                   Architecture and project documentation
infrastructure         Deployment infrastructure placeholders
scripts                Repository automation
tests                  Cross-application test placeholders
.github/workflows      Continuous integration
```

## Prerequisites

- Node.js 22.13 or newer and pnpm 11.9.0
- Python 3.12 or newer
- Docker with Docker Compose (recommended for the full stack)

## Quick start with Docker

1. Copy the example environment file: `cp .env.example .env`.
2. Start all services: `docker compose up --build`.
3. Open the web app at <http://localhost:3000>.
4. Check the API at <http://localhost:8000/health>.

Create the initial Admin after the services are healthy:

```bash
docker compose exec api python -m rubricflow_api.bootstrap_admin
```

Set unique `ADMIN_BOOTSTRAP_*` values in `.env` first. The command is idempotent and will not create a duplicate Admin.

The values in `.env.example` are development-only defaults and are not production secrets.

## Run locally without Docker

Start PostgreSQL and update `DATABASE_URL` for its host, then run:

```bash
cp .env.example .env
pnpm install
pnpm dev
```

In a second terminal:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e 'apps/api[dev]'
uvicorn rubricflow_api.main:app --app-dir apps/api/src --reload
```

Apply database migrations with:

```bash
cd apps/api
alembic upgrade head
```

Then bootstrap the initial Admin:

```bash
python -m rubricflow_api.bootstrap_admin
```

Open <http://localhost:3000/login>. Public registration is disabled. After the initial Admin bootstrap, create and manage Annotator, Reviewer, and additional Organization Admin accounts from <http://localhost:3000/admin/workforce>.

After signing in, an Admin can create an organization at <http://localhost:3000/admin/organizations>. Organization and project creation lead into a guided project readiness checklist covering completion settings, project workforce, a published rubric, task inventory, assignment coverage, Reviewer availability, and activation. The project's **Rubrics** section provides the [complete rubric builder](docs/rubric-builder.md) for instructions, playback and rejection guidance, every criterion type, supporting comments, rationale settings, and lifecycle actions. Its **Tasks** section provides [structured task and media ingestion](docs/task-media-ingestion.md) for individual tasks and atomic batches without JSON or command-line work. Its **Assignments** section provides [assignment administration](docs/assignment-administration.md) for individual and atomic bulk assignment, workload context, filtering, detail/history, cancellation, and reassignment. Its **Review recovery** section provides [review recovery](docs/review-recovery.md) for unassigned, cancelled, or ineligible review work. Its **Exports** section produces [immutable, checksummed JSONL datasets](docs/dataset-export.md) from eligible canonical outcomes without exposing worker PII. See [Organization and project onboarding](docs/project-onboarding.md). Annotators see only their own queue at <http://localhost:3000/annotator>; opening an assignment starts or resumes its snapshot-backed evaluation. Active Reviewer members receive submitted work at <http://localhost:3000/reviewer>, where they can approve, reject, or return it for correction. Submitted and rejected results also appear in the project's **Evaluations** section for read-only inspection.

For a reusable example, configure a project using [`docs/examples/autodubbing-rubric.json`](docs/examples/autodubbing-rubric.json). The renderer does not contain autodubbing-specific field logic; every control comes from the stored rubric snapshot.

## Tests and checks

```bash
pnpm test
pnpm typecheck
pnpm lint
ruff check apps/api
ruff format --check apps/api
pytest apps/api/tests
```

To exercise migration reversal against PostgreSQL, run:

```bash
cd apps/api
alembic upgrade head
alembic downgrade 20260721_0002
alembic upgrade head
```

CI runs all frontend checks, backend lint and tests, real PostgreSQL migration downgrade/upgrade, Docker Compose startup, and API smoke flows for organizations, projects, rubrics, tasks, assignments, autosave, submission, and rejection.

## Authentication and production security

Authentication uses short-lived signed access tokens and rotating opaque refresh tokens. Both are sent in HttpOnly cookies by the browser client; refresh tokens are stored in PostgreSQL only as SHA-256 hashes. See [Authentication architecture](docs/authentication.md) for roles, token lifecycle, bootstrap details, environment variables, and production requirements.

Authenticated Annotators receive an eight-minute inactivity warning and are logged out after ten idle minutes. The timeout is enforced by both the browser and the refresh-token family on the API; Admins, organization owners, and Reviewers retain the existing session lifecycle.

See [Project and assignment foundation](docs/project-foundation.md) for organization boundaries, lifecycle rules, data structures, API pagination, and deliberately deferred capabilities.

See [Evaluation engine](docs/evaluation-engine.md) for snapshots, response storage, media payloads, concurrency, validation, UI architecture, security boundaries, and the Phase Five extension points.

See [Phase 4.5 stabilization and completion policy](docs/stabilization-and-completion-policy.md) for rubric publishing, annotation thresholds, valid outcomes, and the `awaiting_review` transition.

See [Reviewer workflow](docs/reviewer-workflow.md) and the [API reference](docs/api.md) for review assignment, RBAC, queues, decisions, immutable comments/history, and task transitions.

See [Admin workforce management](docs/workforce-management.md) for the Phase 5.5 Milestone 1 account lifecycle, organization and project memberships, identity display, and authorization boundaries.

See [Dataset export and delivery](docs/dataset-export.md) for canonical eligibility, JSONL schema version 1.0, privacy, artifact integrity, APIs, and current storage limitations.
