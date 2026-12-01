# Database Design — Vyntara Enterprise Intelligence Platform (v1.0)

## Status
- **Milestone 0**: Database engine (`SQLAlchemy 2`), session management (`get_db`), and migration tooling (`Alembic`) are configured. `docker-compose.yml` provisions `pgvector/pgvector:pg16` with `vector` and `pgcrypto` extensions enabled via `infrastructure/docker/init-postgres.sql`.
- **Milestone 1+**: Domain tables and PostgreSQL Row-Level Security (RLS) policies will be added incrementally via Alembic migrations.

## Planned Core Entities (Milestone 1+)
1. `users`
2. `organizations`
3. `organization_members`
4. `data_sources`
5. `data_assets`
6. `ingestion_jobs`
7. `datasets`
8. `document_chunks` (pgvector embedding dimension matched explicitly to the chosen embedding model)
9. `conversations`
10. `messages`
11. `analyses`
12. `analysis_evidence`
13. `recommendations`
14. `audit_logs`

## Design Standards
- UUID primary keys across all tenant and domain tables.
- Explicit `organization_id` foreign keys on all tenant-owned records.
- `created_at` / `updated_at` UTC timestamps on core tables.
- PostgreSQL RLS policies enforced using verified session/transaction organization context (`SET LOCAL app.current_org_id = ...`).
- Analytical tabular data stored in versioned Parquet files and queried read-only via DuckDB (Milestone 2 & 5), separate from transactional PostgreSQL metadata.

