"""Shared pytest fixtures for Milestone 1 integration tests."""

from collections.abc import Generator
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import text

from app.core.database import SessionLocal
from app.main import app


@pytest.fixture()
def client() -> TestClient:
    """FastAPI TestClient backed by the configured PostgreSQL database."""
    return TestClient(app)


@pytest.fixture(autouse=True)
def clean_test_database() -> Generator[None, None, None]:
    """Reset Milestone 1 and 2 tables around each test for deterministic isolation."""
    yield
    with SessionLocal() as db:
        db.execute(
            text(
                "TRUNCATE TABLE reports, recommendations, analysis_evidence, analyses, document_chunks, "
                "messages, conversations, datasets, ingestion_jobs, data_assets, data_sources, "
                "refresh_tokens, organization_members, organizations, users CASCADE"
            )
        )
        db.commit()


def register_and_login(
    client: TestClient,
    *,
    email: str | None = None,
    full_name: str = "Test User",
    password: str = "StrongPass123!",
) -> dict:
    """Helper to register a user and return the auth response payload."""
    unique_email = email or f"user-{uuid.uuid4().hex[:8]}@example.com"
    res = client.post(
        "/api/v1/auth/register",
        json={"email": unique_email, "full_name": full_name, "password": password},
    )
    assert res.status_code == 201, res.text
    return res.json()


def auth_headers(access_token: str) -> dict[str, str]:
    """Build Bearer authorization headers."""
    return {"Authorization": f"Bearer {access_token}"}
