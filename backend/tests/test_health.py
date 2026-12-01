"""Tests for Milestone 0 foundation endpoints and configuration."""

from fastapi.testclient import TestClient

from app.core.config import read_app_version
from app.main import app


client = TestClient(app)


def test_version_endpoint_returns_v1_milestone() -> None:
    response = client.get("/api/v1/version")
    assert response.status_code == 200
    payload = response.json()
    assert payload["version"] == read_app_version()
    assert payload["release_line"] == "1.0"
    assert payload["api_version"] == "v1"


def test_health_endpoint_reports_ok_when_dependencies_healthy(monkeypatch) -> None:
    monkeypatch.setattr("app.api.router.check_database_health", lambda: (True, "connected"))
    monkeypatch.setattr("app.api.router.check_redis_health", lambda: (True, "connected"))

    response = client.get("/api/v1/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["checks"]["database"]["healthy"] is True
    assert payload["checks"]["redis"]["healthy"] is True


def test_health_endpoint_reports_degraded_and_503_when_strict(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.api.router.check_database_health",
        lambda: (False, "unavailable: OperationalError"),
    )
    monkeypatch.setattr("app.api.router.check_redis_health", lambda: (True, "connected"))

    non_strict = client.get("/api/v1/health")
    assert non_strict.status_code == 200
    assert non_strict.json()["status"] == "degraded"

    strict = client.get("/api/v1/health?strict=true")
    assert strict.status_code == 503
    assert strict.json()["status"] == "degraded"

