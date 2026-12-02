"""Integration and security tests for Milestone 8 external connectors and sync."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
import uuid

from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import SessionLocal, set_rls_context
from app.modules.data_sources.models import DataSource, DataSourceStatus
from app.modules.ingestion.models import IngestionJob, IngestionStatus
from app.workers.sync_tasks import run_scheduled_sync_cycle
from tests.conftest import auth_headers, register_and_login


def _create_org(client: TestClient, headers: dict[str, str], name: str = "Connector Org") -> str:
    res = client.post("/api/v1/organizations", json={"name": name}, headers=headers)
    assert res.status_code == 201, res.text
    return res.json()["id"]


def test_connector_ssrf_and_sqlite_blocked_by_default(client: TestClient) -> None:
    """Private/loopback/metadata URLs and local SQLite URLs must be rejected by default."""
    auth = register_and_login(client)
    headers = auth_headers(auth["tokens"]["access_token"])
    org_id = _create_org(client, headers, "SSRF Guard Org")

    for dangerous_url in [
        "http://127.0.0.1:8000/secret",
        "http://localhost:8080/internal",
        "http://169.254.169.254/latest/meta-data/",
        "ftp://example.com/data.json",
    ]:
        res = client.post(
            f"/api/v1/organizations/{org_id}/data-sources",
            json={
                "name": "Bad REST Source",
                "source_type": "rest_api",
                "config_json": {"endpoint_url": dangerous_url},
            },
            headers=headers,
        )
        assert res.status_code == 400, f"Expected SSRF rejection for {dangerous_url}: {res.text}"

    sql_res = client.post(
        f"/api/v1/organizations/{org_id}/data-sources",
        json={
            "name": "Local SQLite",
            "source_type": "sql_database",
            "config_json": {
                "connection_url": "sqlite:///./blocked.db",
                "table_name": "orders",
            },
        },
        headers=headers,
    )
    assert sql_res.status_code == 400
    assert sql_res.json()["error"]["code"] == "sqlite_connector_blocked"


def test_rest_api_connector_sync_redaction_and_versioning(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """REST connector flattens nested JSON into versioned Parquet datasets and redacts tokens."""
    monkeypatch.setenv("ALLOW_PRIVATE_CONNECTOR_URLS", "true")
    get_settings.cache_clear()

    batch = {"value": 1}

    def mock_handler(request: httpx.Request) -> httpx.Response:
        if request.headers.get("Authorization") != "Bearer secret-api-token-999":
            return httpx.Response(401, json={"error": "unauthorized"})
        if request.url.path == "/redirect":
            return httpx.Response(302, headers={"Location": "http://127.0.0.1/other"})
        if request.url.path == "/v1/orders":
            return httpx.Response(
                200,
                json={
                    "data": {
                        "items": [
                            {"order_id": 101, "region": "North", "revenue": 1200 * batch["value"]},
                            {"order_id": 102, "region": "South", "revenue": 850 * batch["value"]},
                        ]
                    }
                },
            )
        return httpx.Response(500, json={"error": "upstream crash"})

    transport = httpx.MockTransport(mock_handler)
    real_httpx_client = httpx.Client

    def patched_client(*args, **kwargs):
        kwargs["transport"] = transport
        return real_httpx_client(*args, **kwargs)

    monkeypatch.setattr("app.infrastructure.connectors.rest_api_connector.httpx.Client", patched_client)

    try:
        auth = register_and_login(client)
        headers = auth_headers(auth["tokens"]["access_token"])
        org_id = _create_org(client, headers, "REST Sync Org")

        create_res = client.post(
            f"/api/v1/organizations/{org_id}/data-sources",
            json={
                "name": "Orders API",
                "source_type": "rest_api",
                "sync_interval_minutes": 30,
                "config_json": {
                    "endpoint_url": "https://api.vendor.example/v1/orders",
                    "records_path": "data.items",
                    "auth_token": "secret-api-token-999",
                },
            },
            headers=headers,
        )
        assert create_res.status_code == 201, create_res.text
        created = create_res.json()
        assert "secret-api-token-999" not in create_res.text
        assert created["connector_summary"]["has_auth_token"] is True
        assert created["connector_summary"]["records_path"] == "data.items"
        assert created["sync_interval_minutes"] == 30
        source_id = created["id"]

        # First sync -> dataset v1
        sync1 = client.post(f"/api/v1/data-sources/{source_id}/sync", headers=headers)
        assert sync1.status_code == 200, sync1.text
        assert sync1.json()["asset"]["version"] == 1
        assert sync1.json()["job"]["status"] == "completed"
        assert sync1.json()["job"]["quality_report"]["row_count"] == 2

        # Second sync -> dataset v2 with updated values
        batch["value"] = 2
        sync2 = client.post(f"/api/v1/data-sources/{source_id}/sync", headers=headers)
        assert sync2.status_code == 200, sync2.text
        assert sync2.json()["asset"]["version"] == 2

        datasets_res = client.get(f"/api/v1/datasets?organization_id={org_id}", headers=headers)
        assert datasets_res.status_code == 200
        datasets = datasets_res.json()
        assert len(datasets) == 2
        versions = sorted(ds["version"] for ds in datasets)
        assert versions == [1, 2]

        preview_res = client.get(f"/api/v1/datasets/{datasets[0]['id']}/preview?limit=5", headers=headers)
        assert preview_res.status_code == 200
        assert len(preview_res.json()["rows"]) == 2

        # Redirect blocking test
        redirect_res = client.post(
            f"/api/v1/organizations/{org_id}/data-sources",
            json={
                "name": "Redirecting API",
                "source_type": "rest_api",
                "config_json": {
                    "endpoint_url": "https://api.vendor.example/redirect",
                    "auth_token": "secret-api-token-999",
                },
            },
            headers=headers,
        )
        assert redirect_res.status_code == 201
        bad_sync = client.post(
            f"/api/v1/data-sources/{redirect_res.json()['id']}/sync",
            headers=headers,
        )
        assert bad_sync.status_code == 400
        assert bad_sync.json()["error"]["code"] == "redirect_blocked"

        detail = client.get(f"/api/v1/data-sources/{redirect_res.json()['id']}", headers=headers)
        assert detail.status_code == 200
        assert detail.json()["status"] == DataSourceStatus.ERROR.value
        assert "redirect" in (detail.json()["last_sync_error"] or "").lower()
        assert "secret-api-token-999" not in detail.text
    finally:
        monkeypatch.delenv("ALLOW_PRIVATE_CONNECTOR_URLS", raising=False)
        get_settings.cache_clear()


def test_sql_connector_read_only_validation_and_sync(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SQL connector rejects write statements and imports read-only SELECT results into Parquet."""
    monkeypatch.setenv("ALLOW_PRIVATE_CONNECTOR_URLS", "true")
    get_settings.cache_clear()

    db_file = tmp_path / "warehouse.sqlite"
    with sqlite3.connect(db_file) as conn:
        conn.execute("CREATE TABLE sales_orders (id INTEGER PRIMARY KEY, region TEXT, amount REAL)")
        conn.execute("INSERT INTO sales_orders VALUES (1, 'West', 420.5), (2, 'East', 910.0)")
        conn.commit()

    sqlite_url = f"sqlite:///{db_file.as_posix()}"

    try:
        auth = register_and_login(client)
        headers = auth_headers(auth["tokens"]["access_token"])
        org_id = _create_org(client, headers, "SQL Sync Org")

        # Reject mutating SQL at source creation time
        bad_sql = client.post(
            f"/api/v1/organizations/{org_id}/data-sources",
            json={
                "name": "Unsafe SQL",
                "source_type": "sql_database",
                "config_json": {
                    "connection_url": sqlite_url,
                    "query": "DELETE FROM sales_orders",
                },
            },
            headers=headers,
        )
        assert bad_sql.status_code == 400
        assert bad_sql.json()["error"]["code"] == "write_operation_forbidden"

        good_sql = client.post(
            f"/api/v1/organizations/{org_id}/data-sources",
            json={
                "name": "Warehouse Sales",
                "source_type": "sql_database",
                "sync_interval_minutes": 15,
                "config_json": {
                    "connection_url": sqlite_url,
                    "query": "SELECT id, region, amount FROM sales_orders WHERE amount > 100",
                },
            },
            headers=headers,
        )
        assert good_sql.status_code == 201, good_sql.text
        created = good_sql.json()
        assert sqlite_url not in good_sql.text
        assert created["connector_summary"]["has_custom_query"] is True

        sync_res = client.post(f"/api/v1/data-sources/{created['id']}/sync", headers=headers)
        assert sync_res.status_code == 200, sync_res.text
        assert sync_res.json()["job"]["status"] == "completed"
        assert sync_res.json()["job"]["quality_report"]["row_count"] == 2
        assert sync_res.json()["job"]["quality_report"]["column_count"] == 3
    finally:
        monkeypatch.delenv("ALLOW_PRIVATE_CONNECTOR_URLS", raising=False)
        get_settings.cache_clear()


def test_scheduled_sync_cycle_and_rbac_cross_tenant_isolation(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scheduler syncs only due sources; RBAC & cross-tenant access are strictly enforced."""
    monkeypatch.setenv("ALLOW_PRIVATE_CONNECTOR_URLS", "true")
    get_settings.cache_clear()

    def mock_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=[{"sku": "A1", "stock": 40}])

    transport = httpx.MockTransport(mock_handler)
    real_httpx_client = httpx.Client

    def patched_client(*args, **kwargs):
        kwargs["transport"] = transport
        return real_httpx_client(*args, **kwargs)

    monkeypatch.setattr("app.infrastructure.connectors.rest_api_connector.httpx.Client", patched_client)

    try:
        owner_auth = register_and_login(client, email=f"owner-{uuid.uuid4().hex[:6]}@example.com")
        owner_headers = auth_headers(owner_auth["tokens"]["access_token"])
        org_id = _create_org(client, owner_headers, "Scheduler Org")

        member_auth = register_and_login(client, email=f"member-{uuid.uuid4().hex[:6]}@example.com")
        member_headers = auth_headers(member_auth["tokens"]["access_token"])
        add_member = client.post(
            f"/api/v1/organizations/{org_id}/members",
            json={"email": member_auth["user"]["email"], "role": "member"},
            headers=owner_headers,
        )
        assert add_member.status_code == 201, add_member.text

        # Member lacks Permission.SOURCES_CONNECT
        member_create = client.post(
            f"/api/v1/organizations/{org_id}/data-sources",
            json={
                "name": "Unauthorized REST",
                "source_type": "rest_api",
                "config_json": {"endpoint_url": "https://api.vendor.example/inventory"},
            },
            headers=member_headers,
        )
        assert member_create.status_code == 403

        # Owner creates scheduled REST source
        create_res = client.post(
            f"/api/v1/organizations/{org_id}/data-sources",
            json={
                "name": "Scheduled Inventory",
                "source_type": "rest_api",
                "sync_interval_minutes": 60,
                "config_json": {"endpoint_url": "https://api.vendor.example/inventory"},
            },
            headers=owner_headers,
        )
        assert create_res.status_code == 201
        source_id = uuid.UUID(create_res.json()["id"])

        # Member cannot trigger sync either
        member_sync = client.post(f"/api/v1/data-sources/{source_id}/sync", headers=member_headers)
        assert member_sync.status_code == 403

        # Another tenant sees 404 (cross-tenant isolation)
        other_auth = register_and_login(client, email=f"other-{uuid.uuid4().hex[:6]}@example.com")
        other_headers = auth_headers(other_auth["tokens"]["access_token"])
        other_sync = client.post(f"/api/v1/data-sources/{source_id}/sync", headers=other_headers)
        assert other_sync.status_code == 404

        # First scheduler cycle runs immediately because last_synced_at is None
        with SessionLocal() as db:
            first_run = run_scheduled_sync_cycle(db, inline=True)
            assert len(first_run) == 1
            assert first_run[0]["status"] == IngestionStatus.COMPLETED.value

            # Immediately re-running should skip because interval (60m) hasn't elapsed
            second_run = run_scheduled_sync_cycle(db, inline=True)
            assert second_run == []

            # Simulate elapsed interval (> 60m)
            future_time = datetime.now(timezone.utc) + timedelta(minutes=65)
            third_run = run_scheduled_sync_cycle(db, inline=True, now=future_time)
            assert len(third_run) == 1
            assert third_run[0]["status"] == IngestionStatus.COMPLETED.value

            set_rls_context(db, org_id=uuid.UUID(org_id))
            jobs = list(
                db.scalars(
                    select(IngestionJob).where(IngestionJob.data_source_id == source_id)
                ).all()
            )
            assert len(jobs) == 2
            src = db.scalar(select(DataSource).where(DataSource.id == source_id))
            assert src is not None and src.last_synced_at is not None
    finally:
        monkeypatch.delenv("ALLOW_PRIVATE_CONNECTOR_URLS", raising=False)
        get_settings.cache_clear()
