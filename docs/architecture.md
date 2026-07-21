# Architecture

RubricFlow is a monorepo with a Next.js web application, a FastAPI service, shared TypeScript packages, and PostgreSQL. Phase Two established the identity boundary: users, rotating refresh-token sessions, authentication audit logs, and strict Admin/Annotator role isolation. Phase Three adds organization membership, projects, versioned rubrics, ordered criteria, task batches, flexible task payloads, and assignment queues. Annotation submission, review, and dataset workflows remain reserved for later phases.
