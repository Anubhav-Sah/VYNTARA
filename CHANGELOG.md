# Changelog

All notable changes to the **Vyntara Enterprise Intelligence Platform (v1.0)** are documented in this file.

The project follows Semantic Versioning (`MAJOR.MINOR.PATCH-milestone`) during initial build milestones toward the `1.0.0` production release:
- `1.0.0-m0` — Milestone 0: Project Foundation
- `1.0.0-m1` — Milestone 1: Authentication & Multi-Tenancy
- `1.0.0-m2` — Milestone 2: Centralized Data Hub
- `1.0.0-m3` — Milestone 3: Chat Foundation
- `1.0.0-m4` — Milestone 4: Document Intelligence (RAG)
- `1.0.0-m5` — Milestone 5: Structured Data Intelligence (DuckDB / SQL)
- `1.0.0-m6` — Milestone 6: Root-Cause Investigation Engine
- `1.0.0-m7` — Milestone 7: Recommendation Engine & Reports
- `1.0.0-m8` — Milestone 8: External Integrations & Sync
- `1.0.0` — Milestone 9: Production Readiness & v1.0 Release

---

## [1.0.0-m8] - 2026-12-02

### Added
- Extended `data_sources` with `sync_interval_minutes` and `last_sync_error` via Alembic revision `20261202_0007`.
- Built SSRF-guarded external connector framework (`app/infrastructure/connectors/`): `RestAPIConnector` (blocks private/loopback/metadata IPs & redirects, 20 MB cap, `records_path` extraction, `pd.json_normalize`) and read-only `SQLDatabaseConnector` (`sqlglot` single-`SELECT` AST guard, bounded row fetch).
- Added secret-free `connector_summary` redaction (`redact_connector_config`) and error scrubbing so API responses never expose raw `auth_token` or `connection_url` credentials.
- Added `POST /api/v1/data-sources/{data_source_id}/sync` (`Permission.SOURCES_CONNECT`), converting external sync payloads into versioned private Parquet datasets (`Dataset`) with `last_synced_at` and `last_sync_error` tracking.
- Added `app/workers/sync_tasks.py` (`vyntara.sync_external_source`, `vyntara.sync_due_external_sources`) with RLS-per-org tenant scanning and a 15-minute Celery Beat schedule.
- Updated Data Hub UI (`/data-hub`) with REST API and SQL Database connector creation, redacted target summaries, schedule interval display, error badges, and `Sync Now` action.
- Added `tests/test_external_connectors.py` covering SSRF blocking, read-only SQL enforcement, REST & SQL sync versioning, secret redaction, scheduled Beat cycles, RBAC, and cross-tenant isolation.

## [1.0.0-m7] - 2026-12-02

### Added
- Created `recommendations` and `reports` PostgreSQL tables with `FORCE ROW LEVEL SECURITY` via Alembic revision `20261202_0006`.
- Built evidence-based Recommendation Engine (`recommendations/service.py`) generating prioritized actions grounded in completed investigations (problem, action, rationale, supporting evidence, conservative estimable benefit or explicit omission, risks, KPI measurement, and status tracking).
- Built Markdown Report Generator (`reports/service.py`) compiling investigation findings, hypotheses, recommendations, and limitations into persisted downloadable reports.
- Added `/api/v1/analyses/{id}/recommendations`, `/api/v1/recommendations/*`, and `/api/v1/reports/*` endpoints.
- Built Next.js `/recommendations` and `/reports` pages and updated navigation.
- Added tests for evidence grounding, insufficient-data rejection, status transitions, report generation, RBAC, and cross-tenant RLS isolation.

## [1.0.0-m6] - 2026-12-02

### Added
- Created `analyses` and `analysis_evidence` PostgreSQL tables with `FORCE ROW LEVEL SECURITY` via Alembic revision `20261202_0005`.
- Built deterministic Root-Cause Investigation Engine (`investigations/analyzer.py`, `investigations/service.py`) performing metric/dataset identification, period-over-period trend comparison, statistical anomaly detection, multi-dimensional segmentation, RAG cross-referencing, and empirical hypothesis evaluation with supporting vs. contradicting evidence, evidence strength, correlation-vs-causation guards, and missing-data reporting.
- Added `/api/v1/organizations/{id}/investigate`, `/analyze`, `/analyses`, `/api/v1/analyses/{id}`, and `/api/v1/analyses/{id}/evidence`.
- Integrated Path C (`QueryIntent.INVESTIGATION`) into `classifier.py`, `orchestrator.py`, and Chat UI.
- Built Next.js `/investigations` workspace displaying historical analyses, deltas, hypotheses, evidence strength, contradictions, limitations, and segment breakdowns.
- Added integration tests for root-cause accuracy, insufficient-data handling, Chat Path C, RBAC, and cross-tenant RLS isolation.

## [1.0.0-m5] - 2026-12-02

### Added
- Built `schema_discovery.py` to resolve latest versioned Parquet datasets per organization for NL2SQL context.
- Implemented `sqlglot` AST SQL validator (`sql_validator.py`) enforcing single-statement read-only `SELECT`, table whitelisting, cross-schema rejection, forbidden DuckDB file/network/system function blocking, and `LIMIT` clamping.
- Built isolated in-memory DuckDB executor (`duckdb_executor.py`) registering tenant Arrow tables, locking external access (`enable_external_access = false`, `lock_configuration = true`), enforcing memory & query timeouts, normalizing non-finite numbers, and inferring chart specs.
- Implemented NL2SQL (`nl2sql.py`) with single-turn AST validation repair, `QueryIntent` classifier (`classifier.py`), and `gather_orchestrated_evidence` (`orchestrator.py`) routing Document, Structured, and Mixed queries.
- Added `POST /api/v1/organizations/{id}/query` endpoint and integrated verified SQL results + tables + SVG `AnalyticsChart` into `/chat` backend and Next.js UI.
- Added SQL security injection tests, DuckDB execution accuracy tests, mixed RAG+SQL chat tests, and cross-tenant isolation tests.

## [1.0.0-m4] - 2026-12-02

### Added
- Created `document_chunks` PostgreSQL table with `pgvector` (`VECTOR(384)` matched to `BAAI/bge-small-en-v1.5`), HNSW cosine index, and `FORCE ROW LEVEL SECURITY` via Alembic revision `20261202_0004`.
- Built replaceable `EmbeddingProvider` interface (`SentenceTransformerEmbeddingProvider` with BGE query instruction support and strict dimension validation).
- Added overlapping `chunk_document_text` utility preserving PDF `[Page N]` metadata and integrated automatic chunking + vector indexing into `run_ingestion_job`.
- Implemented tenant-scoped pgvector semantic search with metadata filtering (`data_source_id`, `data_asset_id`, `file_types`), hybrid cosine + lexical reranking, and minimum similarity thresholding.
- Wired grounded RAG passages, numbered source citations (`metadata_json.citations`), and insufficient-evidence honesty rules into Chat (`/messages` and `/messages/stream`).
- Updated Next.js Chat UI (`ChatWorkspace.tsx`) to display Evidence & Citations cards with filenames, page numbers, scores, and excerpts.
- Added RAG evaluation and cross-tenant RLS isolation tests in `backend/tests/test_rag.py`.

## [1.0.0-m3] - 2026-12-02

### Added
- Created `conversations` and `messages` PostgreSQL tables with `FORCE ROW LEVEL SECURITY` via Alembic revision `20261202_0003`.
- Built replaceable LLM adapter interface (`LLMProvider`) with `OllamaLLMProvider` (`/api/chat`) and `VLLMLLMProvider` (OpenAI-compatible `/chat/completions`).
- Implemented bounded `ConversationContextBuilder` injecting organization Data Hub inventory summary and recent history without duplicating datasets per chat.
- Added `/api/v1/organizations/{id}/conversations`, `/api/v1/conversations/*` (CRUD, sharing toggle, history, sync send, and SSE streaming), and `/api/v1/llm/status`.
- Built Next.js `/chat` interface with conversation sidebar, create/rename/share/delete controls, live SSE token streaming, and model server health badge.
- Added integration and unit tests covering conversation CRUD, SSE streaming, LLM offline error handling, sharing, RLS isolation, and Ollama/vLLM adapters.

## [1.0.0-m2] - 2026-12-02

### Added
- Created `data_sources`, `data_assets`, `ingestion_jobs`, and `datasets` PostgreSQL tables with `FORCE ROW LEVEL SECURITY` via Alembic revision `20261202_0002`.
- Built private object storage adapter (`StorageBackend`, `LocalStorageBackend`) with path-traversal protection and SHA-256 checksums.
- Added Celery + Redis background ingestion worker (`app/workers/ingestion_tasks.py`) with configurable `INGESTION_DISPATCH_MODE` (`celery` | `inline`).
- Implemented CSV and Excel (`openpyxl`) parsing → schema detection + data quality reporting → versioned Parquet export (`pyarrow`).
- Implemented PDF (`pymupdf`), DOCX (`python-docx`), and TXT text extraction, normalization, and quality checks.
- Added `/api/v1/organizations/{id}/data-sources`, `/api/v1/organizations/{id}/ingestion-jobs`, `/api/v1/data-sources/*`, and `/api/v1/datasets/*` endpoints.
- Built Next.js `/data-hub` page for source creation, file uploads, ingestion job monitoring, dataset schema inspection, and tabular Parquet previews.
- Added integration tests for CSV/Excel/PDF/DOCX ingestion, idempotency, corrupt file resilience, RBAC, and cross-tenant RLS isolation.

## [1.0.0-m1] - 2026-12-02

### Added
- Implemented `users`, `organizations`, `organization_members`, and `refresh_tokens` PostgreSQL schema via Alembic revision `20261202_0001`.
- Enabled `FORCE ROW LEVEL SECURITY` on `organization_members` with dedicated `vyntara_app` (`NOBYPASSRLS`) role and transaction-local `app.current_org_id` / `app.current_user_id` session context.
- Added Argon2id password hashing, JWT access/refresh tokens, refresh token rotation with reuse detection, and logout revocation (`/api/v1/auth/*`, `/api/v1/users/me`).
- Implemented organization management and RBAC (`owner`, `admin`, `analyst`, `member`, `viewer`) across `/api/v1/organizations/*` and `/api/v1/organizations/{id}/members/*`.
- Added Next.js `/login`, `/register`, `/overview`, and `/team` pages with organization switcher and automatic token refresh.
- Added integration tests for auth, RBAC permissions, cross-tenant API blocking, and PostgreSQL RLS enforcement.

## [1.0.0-m0] - 2026-12-02

### Added
- Initialized Git repository on `main` with `VERSION` tracking and SemVer milestone conventions.
- Configured `docker-compose.yml` with PostgreSQL (`pgvector/pgvector:pg16`), Redis (`redis:7-alpine`), and service profiles for backend and frontend.
- Built FastAPI modular monolith skeleton (`backend/app/`) with configuration management, structured logging, database session lifecycle, exception handlers, and `/api/v1/health` + `/api/v1/version` endpoints.
- Configured Alembic database migration framework (`backend/app/migrations/`).
- Scaffolded Next.js (TypeScript, React, Tailwind CSS) frontend application (`frontend/`) with platform status & architecture foundation page.
- Added foundational documentation in `docs/`.

