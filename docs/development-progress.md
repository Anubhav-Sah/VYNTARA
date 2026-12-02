# Development Progress — Vyntara (v1.0)

## Milestone Tracker

| Milestone | Scope | Target Version | Status |
|---|---|---|---|
| Milestone 0 | Project Foundation | `1.0.0-m0` | Completed |
| Milestone 1 | Authentication & Multi-Tenancy | `1.0.0-m1` | Completed |
| Milestone 2 | Centralized Data Hub | `1.0.0-m2` | Completed |
| Milestone 3 | Chat Foundation | `1.0.0-m3` | Completed |
| Milestone 4 | Document Intelligence (RAG) | `1.0.0-m4` | Completed |
| Milestone 5 | Structured Data Intelligence | `1.0.0-m5` | Completed |
| Milestone 6 | Root-Cause Investigation | `1.0.0-m6` | Completed |
| Milestone 7 | Recommendation Engine & Reports | `1.0.0-m7` | Completed |
| Milestone 8 | External Integrations | `1.0.0-m8` | Completed |
| Milestone 9 | Production Readiness & Release | `1.0.0` | Next |

## Completed Tasks (Milestone 0 — `1.0.0-m0`)
- Initialized Git repository on `main`, `VERSION`, `CHANGELOG.md`, `docker-compose.yml`, FastAPI skeleton, Alembic, Next.js foundation, and docs.
- Verified live `/api/v1/health` (`200 OK`, PostgreSQL + Redis connected) and PostgreSQL extensions (`vector 0.8.7`, `pgcrypto 1.3`).

## Completed Tasks (Milestone 1 — `1.0.0-m1`)
- Created ORM models and Alembic migration `20261202_0001` (`users`, `organizations`, `organization_members`, `refresh_tokens`, `vyntara_app` role, `FORCE ROW LEVEL SECURITY`).
- Implemented Argon2id password hashing, JWT access/refresh tokens, refresh rotation + reuse revocation, and logout invalidation.
- Implemented organization management and RBAC across `owner`, `admin`, `analyst`, `member`, and `viewer` roles with last-owner protection.
- Implemented Next.js `/login`, `/register`, `/overview`, and `/team` pages with organization switching and session refresh.
- Verified 10/10 backend pytest tests (auth, RBAC, cross-tenant API isolation, PostgreSQL RLS enforcement) and frontend typecheck/lint/build.

## Completed Tasks (Milestone 2 — `1.0.0-m2`)
- Created ORM models and Alembic migration `20261202_0002` (`data_sources`, `data_assets`, `ingestion_jobs`, `datasets` with `FORCE ROW LEVEL SECURITY`).
- Built `StorageBackend` + `LocalStorageBackend` private storage with path-traversal protection.
- Implemented Celery + Redis ingestion worker (`app/workers/ingestion_tasks.py`) and parsers for CSV, Excel (`openpyxl`), PDF (`pymupdf`), DOCX (`python-docx`), and TXT.
- Implemented versioned Parquet export (`pyarrow`), schema detection, data quality reporting, and bounded Parquet preview endpoints.
- Built `/data-hub` frontend page and verified 15/15 backend pytest tests plus frontend typecheck/lint/build.

## Completed Tasks (Milestone 3 — `1.0.0-m3`)
- Created `conversations` and `messages` tables with `FORCE ROW LEVEL SECURITY` via Alembic revision `20261202_0003`.
- Implemented replaceable `LLMProvider` adapters (`OllamaLLMProvider`, `VLLMLLMProvider`).
- Built `ConversationContextBuilder`, conversation CRUD/sharing, message persistence, and SSE streaming endpoints.
- Built Next.js `/chat` workspace with conversation sidebar, streaming token display, and model status indicator.

## Completed Tasks (Milestone 4 — `1.0.0-m4`)
- Created `document_chunks` table (`VECTOR(384)`, HNSW cosine index, `FORCE ROW LEVEL SECURITY`) via Alembic revision `20261202_0004`.
- Implemented replaceable `EmbeddingProvider` (`SentenceTransformerEmbeddingProvider` for `BAAI/bge-small-en-v1.5`) and page-preserving `chunk_document_text`.
- Integrated document chunking & vector indexing into ingestion, implemented semantic search with metadata filters + hybrid reranking, and wired citations into Chat APIs and UI.

## Completed Tasks (Milestone 5 — `1.0.0-m5`)
- Added `sqlglot` AST SQL validator blocking DML/DDL, multi-statement injection, unauthorized tables/schemas, and DuckDB file/network functions.
- Built isolated in-memory DuckDB executor with external-access lockdown, memory/timeout limits, non-finite normalization, and chart spec inference.
- Built NL2SQL with single-turn repair, `QueryIntent` classifier, AI orchestrator (`document | structured | mixed | general`), and `POST /api/v1/organizations/{id}/query`.
- Rendered verified result tables, executed SQL provenance, and SVG bar/line charts (`AnalyticsChart`) in `/chat`.

## Completed Tasks (Milestone 6 — `1.0.0-m6`)
- Created `analyses` and `analysis_evidence` tables with `FORCE ROW LEVEL SECURITY` via Alembic revision `20261202_0005`.
- Built deterministic trend, anomaly, and segment analyzer (`investigations/analyzer.py`) plus hypothesis evaluator with supporting/contradicting evidence and correlation-vs-causation guards.
- Exposed `/investigate`, `/analyze`, `/analyses`, and `/analyses/{id}/evidence`, wired Path C into Chat, and built the Next.js `/investigations` page.

## Completed Tasks (Milestone 7 — `1.0.0-m7`)
- Created `recommendations` and `reports` tables with `FORCE ROW LEVEL SECURITY` via Alembic revision `20261202_0006`.
- Built evidence-backed recommendation generator, status lifecycle, and Markdown report compiler.
- Added `/api/v1/analyses/{id}/recommendations`, `/api/v1/recommendations/*`, `/api/v1/reports/*`, and Next.js `/recommendations` & `/reports` pages.

## Completed Tasks (Milestone 8 — `1.0.0-m8`)
- Extended `data_sources` with `sync_interval_minutes` and `last_sync_error` via Alembic revision `20261202_0007`.
- Implemented SSRF-safe `RestAPIConnector` and read-only `SQLDatabaseConnector` converting external payloads into versioned private Parquet datasets (`Dataset`).
- Added `POST /api/v1/data-sources/{id}/sync`, secret-free `connector_summary` redaction, scrubbed `last_sync_error` tracking, and RLS-per-org Celery Beat periodic sync (`app/workers/sync_tasks.py`).
- Updated `/data-hub` UI for REST API / SQL Database connector creation, redacted target summaries, schedule intervals, error badges, and `Sync Now`.
- Added integration and security tests (`tests/test_external_connectors.py`) covering SSRF blocking, read-only SQL enforcement, versioning, secret redaction, scheduled Beat cycles, RBAC, and cross-tenant isolation.
