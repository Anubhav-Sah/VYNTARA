"""Cross-tenant isolation tests at both API and PostgreSQL RLS layers."""

import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from app.core.database import SessionLocal, set_rls_context
from tests.conftest import auth_headers, register_and_login


def test_cross_tenant_api_access_is_blocked(client: TestClient) -> None:
    user_a = register_and_login(client, email="a@org-a.com", full_name="User A")
    user_b = register_and_login(client, email="b@org-b.com", full_name="User B")

    hdrs_a = auth_headers(user_a["tokens"]["access_token"])
    hdrs_b = auth_headers(user_b["tokens"]["access_token"])

    org_a = client.post("/api/v1/organizations", json={"name": "Org A"}, headers=hdrs_a).json()
    org_b = client.post("/api/v1/organizations", json={"name": "Org B"}, headers=hdrs_b).json()

    # Listing orgs only returns own org
    list_a = client.get("/api/v1/organizations", headers=hdrs_a).json()
    assert [o["id"] for o in list_a] == [org_a["id"]]

    # User A cannot read, update, list members, or invite members on Org B
    assert client.get(f"/api/v1/organizations/{org_b['id']}", headers=hdrs_a).status_code == 403
    assert (
        client.patch(
            f"/api/v1/organizations/{org_b['id']}",
            json={"name": "Hijacked"},
            headers=hdrs_a,
        ).status_code
        == 403
    )
    assert client.get(f"/api/v1/organizations/{org_b['id']}/members", headers=hdrs_a).status_code == 403
    assert (
        client.post(
            f"/api/v1/organizations/{org_b['id']}/members",
            json={"email": "a@org-a.com", "role": "owner"},
            headers=hdrs_a,
        ).status_code
        == 403
    )


def test_postgresql_rls_enforces_tenant_isolation(client: TestClient) -> None:
    user_a = register_and_login(client, email="rls-a@org-a.com", full_name="RLS A")
    user_b = register_and_login(client, email="rls-b@org-b.com", full_name="RLS B")

    org_a = client.post(
        "/api/v1/organizations",
        json={"name": "RLS Org A"},
        headers=auth_headers(user_a["tokens"]["access_token"]),
    ).json()
    org_b = client.post(
        "/api/v1/organizations",
        json={"name": "RLS Org B"},
        headers=auth_headers(user_b["tokens"]["access_token"]),
    ).json()

    org_a_id = uuid.UUID(org_a["id"])
    org_b_id = uuid.UUID(org_b["id"])
    user_a_id = uuid.UUID(user_a["user"]["id"])

    with SessionLocal() as db:
        # 1. With no tenant or user context under vyntara_app, 0 rows are visible.
        set_rls_context(db, org_id=None, user_id=None)
        no_ctx_rows = db.execute(text("SELECT organization_id FROM organization_members")).fetchall()
        assert no_ctx_rows == []
        db.rollback()

        # 2. Bound to Org A, an unfiltered SELECT returns ONLY Org A rows.
        set_rls_context(db, org_id=org_a_id, user_id=user_a_id)
        org_a_rows = db.execute(text("SELECT organization_id FROM organization_members")).fetchall()
        assert [row[0] for row in org_a_rows] == [org_a_id]

        # 3. Bound to Org A, attempting to insert a row for Org B fails PostgreSQL RLS WITH CHECK.
        with pytest.raises(ProgrammingError):
            db.execute(
                text(
                    "INSERT INTO organization_members (id, organization_id, user_id, role, created_at, updated_at) "
                    "VALUES (:id, :org_id, :user_id, 'member', now(), now())"
                ),
                {"id": uuid.uuid4(), "org_id": org_b_id, "user_id": user_a_id},
            )
        db.rollback()
