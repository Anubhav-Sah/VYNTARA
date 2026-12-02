# Database Design — Vyntara Enterprise Intelligence Platform (v1.0)

## Applied Migrations
- **`20261202_0001`**: Milestone 1 authentication, organizations, memberships, refresh tokens, and PostgreSQL RLS.
- **`20261202_0002`**: Milestone 2 Centralized Data Hub (`data_sources`, `data_assets`, `ingestion_jobs`, `datasets`) with `FORCE ROW LEVEL SECURITY`.
- **`20261202_0003`**: Milestone 3 Universal Company Chat (`conversations`, `messages`) with `FORCE ROW LEVEL SECURITY`.
- **`20261202_0004`**: Milestone 4 Document Intelligence (`document_chunks` with `pgvector` `VECTOR(384)`, HNSW index, and `FORCE ROW LEVEL SECURITY`).
- **`20261202_0005`**: Milestone 6 Root-Cause Investigations (`analyses`, `analysis_evidence`) with `FORCE ROW LEVEL SECURITY`.
- **`20261202_0006`**: Milestone 7 Recommendations & Reports (`recommendations`, `reports`) with `FORCE ROW LEVEL SECURITY`.
- **`20261202_0007`**: Milestone 8 External Integrations (`data_sources.sync_interval_minutes`, `data_sources.last_sync_error`).

## Implemented Tables (Milestone 1)

### `users`
- `id` (`UUID`, PK)
- `email` (`VARCHAR(320)`, unique, indexed)
- `full_name` (`VARCHAR(255)`)
- `password_hash` (`VARCHAR(255)`, Argon2id)
- `is_active` (`BOOLEAN`, default `true`)
- `created_at`, `updated_at` (`TIMESTAMPTZ`)

### `organizations`
- `id` (`UUID`, PK)
- `name` (`VARCHAR(255)`)
- `slug` (`VARCHAR(100)`, unique, indexed)
- `created_at`, `updated_at` (`TIMESTAMPTZ`)

### `organization_members` (RLS Enforced)
- `id` (`UUID`, PK)
- `organization_id` (`UUID`, FK → `organizations.id`, `ON DELETE CASCADE`, indexed)
- `user_id` (`UUID`, FK → `users.id`, `ON DELETE CASCADE`, indexed)
- `role` (`VARCHAR(32)`: `owner | admin | analyst | member | viewer`)
- `created_at`, `updated_at` (`TIMESTAMPTZ`)
- Unique constraint `uq_org_member (organization_id, user_id)`

### `refresh_tokens`
- `id` (`UUID`, PK)
- `user_id` (`UUID`, FK → `users.id`, `ON DELETE CASCADE`, indexed)
- `token_jti` (`VARCHAR(64)`, unique, indexed)
- `token_hash` (`VARCHAR(64)`, unique — SHA-256 of raw JWT)
- `expires_at` (`TIMESTAMPTZ`)
- `revoked_at` (`TIMESTAMPTZ`, nullable)
- `created_at` (`TIMESTAMPTZ`)

## PostgreSQL Row-Level Security (RLS)
- Migration `20261202_0001` creates the non-superuser role `vyntara_app` (`NOSUPERUSER NOBYPASSRLS`) and enables `FORCE ROW LEVEL SECURITY` on `organization_members`.
- Backend requests bind transaction-local variables via `set_rls_context()` (`SET LOCAL ROLE vyntara_app` + `set_config('app.current_org_id', ..., true)` + `set_config('app.current_user_id', ..., true)`).
- Policy `organization_members_tenant_isolation`:
  - When `app.current_org_id` is set, only rows matching `organization_id = app.current_org_id` are readable/writable.
  - When `app.current_org_id` is empty and `app.current_user_id` is set (for listing a user's own organizations), only rows matching `user_id = app.current_user_id` are visible.
  - With neither set, zero rows are accessible.

## Planned Tables (Milestones 8–9)
`audit_logs`.

## Implemented Recommendations & Reports Tables (Milestone 7 — RLS Enforced)
- **`recommendations`**: Actionable recommendations linked to `analyses` (`problem_identified`, `recommended_action`, `rationale`, `supporting_evidence`, `expected_benefit`, `priority`, `potential_risks`, `success_measurement`, `status`).
- **`reports`**: Generated Markdown executive and investigation reports (`title`, `report_type`, `content_markdown`, `summary_json`).

## Implemented Investigation Tables (Milestone 6 — RLS Enforced)
- **`analyses`**: Organization-scoped persisted root-cause and diagnostic investigations (`analysis_type`, `question`, `metric_name`, `status`, `summary`, `findings_json`, `limitations_json`, optional `conversation_id`).
- **`analysis_evidence`**: Verifiable supporting/contradicting SQL, trend, segmentation, anomaly, and document evidence linked to `analyses`.

## Implemented Document Intelligence Table (Milestone 4 — RLS Enforced)
- **`document_chunks`**: Organization-scoped text chunks (`organization_id`, `data_source_id`, `data_asset_id`, `chunk_index`, `page_number`, `content`, `token_count`, `metadata_json`, `embedding VECTOR(384)` with `ix_document_chunks_embedding_hnsw` cosine index). Dimension is explicitly configured via `EMBEDDING_DIMENSION`.

## Implemented Chat Tables (Milestone 3 — RLS Enforced)
- **`conversations`**: Organization-scoped conversations (`organization_id`, `created_by`, `title`, `is_shared`, timestamps).
- **`messages`**: Persisted turn history (`organization_id`, `conversation_id`, `user_id`, `role`, `content`, `metadata_json`, timestamps).

## Implemented Data Hub Tables (Milestones 2 & 8 — RLS Enforced)
- **`data_sources`**: Organization-scoped file upload or external connector sources (`source_type`, `status`, `config_json`, `sync_interval_minutes`, `last_synced_at`, `last_sync_error`).
- **`data_assets`**: Uploaded/synced file metadata (`original_filename`, `file_type`, `asset_kind`, `file_size_bytes`, `checksum_sha256`, `storage_key`, `extracted_text_key`, `version`, `metadata_json`).
- **`ingestion_jobs`**: Asynchronous job lifecycle (`queued`, `processing`, `validating`, `indexing`, `completed`, `failed`, `cancelled`), `celery_task_id`, `error_message`, `quality_report`.
- **`datasets`**: Structured dataset metadata (`table_name`, `version`, `parquet_key`, `row_count`, `column_count`, `schema_json`, `quality_report`).
