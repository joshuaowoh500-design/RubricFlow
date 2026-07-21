# Architecture

RubricFlow is a monorepo with a Next.js web application, a FastAPI service, shared TypeScript packages, and PostgreSQL. Phase Two adds the identity boundary: users, rotating refresh-token sessions, authentication audit logs, and strict Admin/Annotator role isolation. Annotation, review, and dataset-domain workflows remain reserved for later phases.
