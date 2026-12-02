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

## TD-006: Argon2id + PyJWT + Hashed Refresh Token Rotation
- **Decision**: Use `argon2-cffi` for password hashing, `PyJWT` for stateless short-lived access tokens (`30m`), and persisted SHA-256-hashed refresh tokens with rotation and reuse revocation.
- **Why**: Eliminates legacy `passlib`/`bcrypt` Python 3.13 compatibility issues, avoids storing plaintext refresh tokens in the database, and enables immediate session invalidation on logout or replay detection.

## TD-007: Non-Superuser PostgreSQL Role (`vyntara_app`) + `FORCE ROW LEVEL SECURITY`
- **Decision**: Enforce RLS via `FORCE ROW LEVEL SECURITY` combined with transaction-local `SET LOCAL ROLE vyntara_app` (`NOBYPASSRLS`) and `set_config('app.current_org_id', ..., true)`.
- **Why**: PostgreSQL superusers bypass RLS automatically; binding a non-superuser role per transaction guarantees database-level isolation even when connection pools share a privileged owner account. Write services construct response DTOs after `db.flush()` and before `db.commit()` because `COMMIT` resets `SET LOCAL` variables.

## TD-008: Private Storage Key Abstraction + SHA-256 Idempotency
- **Decision**: Store raw uploads, extracted document text, and Parquet datasets behind `StorageBackend` keys (`orgs/{org_id}/...`) rather than exposing filesystem paths in APIs, and deduplicate identical uploads per data source via SHA-256 checksums.
- **Why**: Keeps private company data inaccessible from public URLs, prevents directory traversal attacks, ensures S3 migration requires only a backend swap, and prevents duplicate ingestion runs.

## TD-009: Configurable Ingestion Dispatch (`celery` vs `inline`)
- **Decision**: Support Redis + Celery async task dispatch (`INGESTION_DISPATCH_MODE=celery`) as the default alongside an `inline` mode for tests and single-process local demos.
- **Why**: Production and full-stack dev run ingestion out-of-process in Celery workers without blocking FastAPI, while tests and minimal local setups can still execute the exact same `run_ingestion_job` pipeline deterministically. Also calls `db.expire_all()` after cross-session inline execution so SQLAlchemy identity maps do not serve stale `queued` objects.

## TD-010: Replaceable `LLMProvider` Adapter & Decoupled SSE DB Sessions
- **Decision**: Abstract LLM inference behind `LLMProvider` (`OpenAICompatibleLLMProvider` for hosted open-weight APIs like Groq/OpenRouter/Together/HF, `OllamaLLMProvider` for local dev, and `VLLMLLMProvider` for self-hosted GPU serving) and persist the user message before opening the `StreamingResponse`, committing the assistant response in a short-lived `SessionLocal()` at stream completion.
- **Why**: Lets developers run without local GPU/Ollama installation using hosted open-weight model APIs while keeping self-hosted vLLM/Ollama zero-code swaps via `.env`, avoids holding database connections open during slow token generation, and guarantees honest `error` SSE events when an inference server is unreachable.

## TD-011: Explicit Embedding Dimension + Hybrid Semantic/Lexical Reranking
- **Decision**: Configure `EMBEDDING_DIMENSION=384` explicitly for `BAAI/bge-small-en-v1.5` (used by both the Alembic migration and `SentenceTransformerEmbeddingProvider` validation), skip embedding queries when an organization has 0 indexed chunks, and combine `pgvector` cosine similarity (`0.8`) with keyword overlap (`0.2`) plus a `rag_min_similarity` threshold.
- **Why**: Prevents silent vector-dimension mismatches across embedding models, keeps non-document chat turns fast without unnecessary model invocations, improves precision on exact domain terms/metrics, and guards against hallucinated citations when evidence is absent.

## TD-012: `sqlglot` AST Validation + Isolated In-Memory Arrow/DuckDB Execution
- **Decision**: Validate all LLM-proposed SQL via `sqlglot` (`dialect="duckdb"`), execute inside a per-query `:memory:` DuckDB instance pre-loaded via PyArrow from verified tenant Parquet files, and set `enable_external_access = false` + `lock_configuration = true` with a `threading.Timer` interrupt before running SQL.
- **Why**: Prompting alone cannot stop SQL injection or arbitrary file-read functions (`read_parquet`, `read_csv`, `http_get`). Separating Parquet loading (via `StorageBackend` in Python) from locked-down DuckDB SQL execution guarantees zero filesystem/network access and strict tenant table isolation.

## TD-013: Deterministic Statistical Engine + Empirical Hypothesis Evaluation
- **Decision**: Compute all period trends, z-score/PoP anomalies, segment deltas, and cross-metric co-movement deterministically via validated DuckDB queries before asking the LLM to summarize findings.
- **Why**: Guarantees numerical accuracy, forces explicit separation of correlation from causation, preserves contradicting segment evidence, and keeps investigations auditable via persisted `analysis_evidence` rows.
- **Decision**: Validate all LLM-proposed SQL via `sqlglot` (`dialect="duckdb"`), execute inside a per-query `:memory:` DuckDB instance pre-loaded via PyArrow from verified tenant Parquet files, and set `enable_external_access = false` + `lock_configuration = true` with a `threading.Timer` interrupt before running SQL.
- **Why**: Prompting alone cannot stop SQL injection or arbitrary file-read functions (`read_parquet`, `read_csv`, `http_get`). Separating Parquet loading (via `StorageBackend` in Python) from locked-down DuckDB SQL execution guarantees zero filesystem/network access and strict tenant table isolation.
- **Decision**: Configure `EMBEDDING_DIMENSION=384` explicitly for `BAAI/bge-small-en-v1.5` (used by both the Alembic migration and `SentenceTransformerEmbeddingProvider` validation), skip embedding queries when an organization has 0 indexed chunks, and combine `pgvector` cosine similarity (`0.8`) with keyword overlap (`0.2`) plus a `rag_min_similarity` threshold.
- **Why**: Prevents silent vector-dimension mismatches across embedding models, keeps non-document chat turns fast without unnecessary model invocations, improves precision on exact domain terms/metrics, and guards against hallucinated citations when evidence is absent.

