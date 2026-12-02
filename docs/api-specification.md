# API Specification — Vyntara Enterprise Intelligence Platform (v1.0)

## Versioning & Auth
All endpoints are prefixed with `/api/v1`. Protected routes require `Authorization: Bearer <access_token>`.

## System Endpoints (Milestone 0)
- `GET /api/v1/health?strict=false` — Reports service, PostgreSQL, and Redis health (`503` if `strict=true` and degraded).
- `GET /api/v1/version` — Returns `app_name`, `version`, `release_line`, and `api_version`.

## Authentication & Users (Milestone 1)
- `POST /api/v1/auth/register` (`201`) — Register user (`email`, `full_name`, `password` >= 8 chars); returns `{ user, tokens }`.
- `POST /api/v1/auth/login` (`200`) — Authenticate with email/password; returns `{ user, tokens }`.
- `POST /api/v1/auth/refresh` (`200`) — Rotate a valid refresh token; detects reuse and revokes active tokens on replay.
- `POST /api/v1/auth/logout` (`204`) — Revoke the supplied refresh token.
- `GET /api/v1/users/me` (`200`) — Return the authenticated user profile.

## Organizations & Members (Milestone 1)
- `POST /api/v1/organizations` (`201`) — Create organization (`name`, optional `slug`) and assign caller as `owner`.
- `GET /api/v1/organizations` (`200`) — List organizations the caller belongs to, including `role` and `permissions`.
- `GET /api/v1/organizations/{organization_id}` (`200`) — Retrieve organization summary (requires membership).
- `PATCH /api/v1/organizations/{organization_id}` (`200`) — Update organization name (requires `org:manage`).
- `GET /api/v1/organizations/{organization_id}/members` (`200`) — List organization members (requires membership; RLS-scoped).
- `POST /api/v1/organizations/{organization_id}/members` (`201`) — Add registered user by `email` and `role` (requires `members:manage`; assigning `owner` requires `owner` role).
- `PATCH /api/v1/organizations/{organization_id}/members/{member_id}` (`200`) — Update member role (requires `members:manage`; protects last owner).
- `DELETE /api/v1/organizations/{organization_id}/members/{member_id}` (`204`) — Remove member (requires `members:manage`; protects last owner).

## Centralized Data Hub & Datasets (Milestone 2)
- `POST /api/v1/organizations/{organization_id}/data-sources` (`201`) — Create a data source (`file_upload` requires `data:upload`; external types require `sources:connect`).
- `GET /api/v1/organizations/{organization_id}/data-sources` (`200`) — List data sources, asset counts, and `last_synced_at` freshness.
- `GET /api/v1/organizations/{organization_id}/ingestion-jobs` (`200`) — List recent ingestion jobs and quality reports.
- `GET /api/v1/data-sources/{data_source_id}` (`200`) — Retrieve source details, uploaded assets, and recent jobs (membership + RLS verified).
- `DELETE /api/v1/data-sources/{data_source_id}` (`204`) — Delete source and purge its private storage artifacts.
- `POST /api/v1/data-sources/{data_source_id}/upload` (`201`) — Upload CSV, XLSX, XLS, PDF, DOCX, or TXT; validates extension/size, deduplicates by SHA-256, stores privately, and dispatches Celery ingestion.
- `POST /api/v1/data-sources/{data_source_id}/sync` (`200`) — Trigger immediate read-only external synchronization for `rest_api` or `sql_database` sources (`sources:connect` permission), writing a new versioned Parquet `Dataset` and returning secret-redacted error/status metadata on failure.
- `GET /api/v1/datasets?organization_id=...` (`200`) — List structured datasets for the organization or user memberships.
- `GET /api/v1/datasets/{dataset_id}/schema` (`200`) — Inspect column schema (`columns`) and `quality_report`.
- `GET /api/v1/datasets/{dataset_id}/preview?limit=25` (`200`) — Read bounded rows (`1..100`) from versioned private Parquet storage.

## Universal Company Chat & LLM Status (Milestone 3)
- `GET /api/v1/llm/status` (`200`) — Reports configured `provider`, `model`, and connectivity status.
- `POST /api/v1/organizations/{organization_id}/conversations` (`201`) — Create a conversation (`title`, `is_shared`).
- `GET /api/v1/organizations/{organization_id}/conversations` (`200`) — List user's own and organization-shared conversations.
- `GET /api/v1/conversations/{conversation_id}` (`200`) — Fetch conversation metadata.
- `PATCH /api/v1/conversations/{conversation_id}` (`200`) — Rename or toggle `is_shared` (creator or `org:manage`).
- `DELETE /api/v1/conversations/{conversation_id}` (`204`) — Delete conversation and messages.
- `GET /api/v1/conversations/{conversation_id}/messages` (`200`) — Retrieve ordered message history.
- `POST /api/v1/conversations/{conversation_id}/messages` (`200`) — Send message and persist assistant response (`503` if model server offline).
- `POST /api/v1/conversations/{conversation_id}/messages/stream` (`200`, `text/event-stream`) — Stream SSE events (`user_message`, `token`, `done`, `error`).

## Document Intelligence / RAG (Milestone 4)
- `GET /api/v1/organizations/{organization_id}/documents` (`200`) — List unstructured document assets with indexed `chunk_count` and quality metadata.
- `POST /api/v1/organizations/{organization_id}/documents/search` (`200`) — Semantic `pgvector` search with metadata filters (`data_source_id`, `data_asset_id`, `file_types`) and hybrid reranking.
- Chat responses (`POST /api/v1/conversations/{id}/messages` and `/messages/stream`) automatically attach grounded `citations` inside `assistant_message.metadata_json.citations` when indexed company documents exist.

## Structured Data Intelligence & Querying (Milestone 5)
- `POST /api/v1/organizations/{organization_id}/query` (`200`) — Routes natural-language questions across read-only DuckDB SQL analytics and/or Document RAG, returning `{ intent, answer, analytics, citations, warnings }`.
- Universal Company Chat (`/conversations/{id}/messages` and `/messages/stream`) automatically executes read-only DuckDB SQL for structured/mixed questions and persists `analytics` (`executed_sql`, `columns`, `rows`, `chart_spec`, `datasets_used`) inside `assistant_message.metadata_json`.

## Root-Cause Investigations (Milestone 6)
- `POST /api/v1/organizations/{organization_id}/investigate` (`201`) — Run full root-cause investigation and persist `Analysis` + `AnalysisEvidence`.
- `POST /api/v1/organizations/{organization_id}/analyze` (`201`) — Run diagnostic analysis.
- `GET /api/v1/organizations/{organization_id}/analyses` (`200`) — List past investigations for the organization.
- `GET /api/v1/analyses/{analysis_id}` (`200`) — Retrieve detailed investigation findings and evidence records.
- `GET /api/v1/analyses/{analysis_id}/evidence` (`200`) — Retrieve evidence records for an analysis.

## Recommendations & Reports (Milestone 7)
- `POST /api/v1/analyses/{analysis_id}/recommendations` (`201`) — Generate and persist evidence-backed recommendations from a completed analysis.
- `GET /api/v1/recommendations?organization_id=...` (`200`) — List recommendations for the organization.
- `GET /api/v1/recommendations/{recommendation_id}` (`200`) — Retrieve recommendation details.
- `PATCH /api/v1/recommendations/{recommendation_id}` (`200`) — Update recommendation tracking status.
- `POST /api/v1/reports` (`201`) — Compile and persist a Markdown report (requires `reports:generate`).
- `GET /api/v1/reports?organization_id=...` (`200`) and `GET /api/v1/reports/{report_id}` (`200`) — List and fetch reports.

## Implemented Endpoint Groups (Milestones 2–8)
- `/api/v1/organizations/{id}/data-sources`, `/api/v1/data-sources/*`, `/api/v1/datasets/*` (Milestones 2, 5 & 8)
- `/api/v1/organizations/{id}/conversations`, `/api/v1/conversations/*` (Milestone 3)
- `/api/v1/organizations/{id}/query`, `analyze`, `investigate`, `/api/v1/analyses/*` (Milestones 4–6)
- `/api/v1/recommendations/*`, `/api/v1/reports/*` (Milestone 7)
- Planned (Milestone 9): `audit_logs` & production readiness hardening.
