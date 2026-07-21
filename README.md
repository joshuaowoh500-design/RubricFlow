# RubricFlow

Enterprise AI evaluation, annotation, review, and dataset management platform for training and validating large language models.

This repository currently contains only the initial monorepo foundation; authentication, annotation, review, and dataset workflows are intentionally out of scope.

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

## Tests and checks

```bash
pnpm test
pnpm typecheck
pnpm lint
pytest apps/api/tests
```

CI runs frontend tests and type checking, backend tests, and Docker Compose configuration validation.
