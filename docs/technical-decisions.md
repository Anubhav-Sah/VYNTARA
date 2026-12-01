# Technical Decisions Log — Vyntara (v1.0)

## TD-001: Release & Milestone Versioning Strategy (`v1.0`)
- **Decision**: Use a single source-of-truth `VERSION` file (`1.0.0-m0` -> `1.0.0-m1` -> ... -> `1.0.0`), paired with `CHANGELOG.md`, Git tags per milestone, `/api/v1` URL namespacing, and Alembic database revisions.
- **Why**: Gives clear rollback/audit checkpoints at every milestone while explicitly tracking progress toward the `v1.0` production release.

## TD-002: Modular Monolith over Microservices
- **Decision**: Single FastAPI backend with isolated `modules/` and `infrastructure/` packages.
- **Why**: Reduces operational overhead and network complexity in v1.0 while keeping module boundaries clean enough to extract heavy workers (e.g., model inference, Celery ingestion) when scaling demands it.

## TD-003: `psycopg` v3 over `psycopg2-binary`
- **Decision**: Use `psycopg[binary]>=3.2.3` with SQLAlchemy 2.
- **Why**: Native Python 3.13 wheel support on Windows and Linux, modern sync/async driver support, and cleaner connection pooling.

## TD-004: Non-Blocking `/api/v1/health` with Optional `strict=true`
- **Decision**: `GET /api/v1/health` returns HTTP `200` with `status: "degraded"` by default, and HTTP `503` when `?strict=true` is passed.
- **Why**: Allows the frontend and developers to inspect exact dependency diagnostics (`database`, `redis`) during local setup even before containers are started, while still supporting strict container/load-balancer readiness checks with `?strict=true`.

## TD-005: Separate Transactional Metadata (PostgreSQL) and Analytical Engine (Parquet + DuckDB)
- **Decision**: Keep relational metadata & embeddings in PostgreSQL/`pgvector`, and analytical datasets in Parquet queried via DuckDB (implemented in Milestones 2 & 5).
- **Why**: Prevents heavy analytical scans from degrading transactional multi-tenant OLTP queries and allows dataset versioning cleanly.

