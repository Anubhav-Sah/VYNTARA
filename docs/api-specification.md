# API Specification — Vyntara Enterprise Intelligence Platform (v1.0)

## Versioning
All endpoints are prefixed with `/api/v1`. Breaking changes in future releases will be introduced under `/api/v2` while preserving `/api/v1` stability.

## Implemented Endpoints (Milestone 0)

### `GET /api/v1/health`
- **Query Params**: `strict` (`bool`, default `false`).
- **Behavior**: Probes PostgreSQL (`SELECT 1`) and Redis (`PING`). Returns overall `status` (`"ok"` or `"degraded"`), platform version metadata, and individual dependency statuses. Returns HTTP `503` when `strict=true` and any dependency is unreachable.

### `GET /api/v1/version`
- **Behavior**: Returns `app_name`, `version` (from `VERSION`), `release_line` (`"1.0"`), and `api_version` (`"v1"`).

## Planned Endpoint Groups (Milestones 1–8)
- `/api/v1/auth/*` and `/api/v1/users/me` (Milestone 1)
- `/api/v1/organizations/*` and members (Milestone 1)
- `/api/v1/organizations/{id}/data-sources`, `/api/v1/data-sources/*`, `/api/v1/datasets/*` (Milestone 2 & 5)
- `/api/v1/organizations/{id}/conversations`, `/api/v1/conversations/*` (Milestone 3)
- `/api/v1/organizations/{id}/query`, `analyze`, `investigate`, `/api/v1/analyses/*` (Milestone 4–6)
- `/api/v1/recommendations/*`, `/api/v1/reports/*` (Milestone 7)

