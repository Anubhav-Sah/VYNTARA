"""Organization management and RBAC permission enforcement tests."""

from fastapi.testclient import TestClient

from tests.conftest import auth_headers, register_and_login


def test_organization_creation_and_rbac_matrix(client: TestClient) -> None:
    owner = register_and_login(client, email="owner@acme.io", full_name="Owner User")
    admin = register_and_login(client, email="admin@acme.io", full_name="Admin User")
    analyst = register_and_login(client, email="analyst@acme.io", full_name="Analyst User")
    viewer = register_and_login(client, email="viewer@acme.io", full_name="Viewer User")

    owner_hdrs = auth_headers(owner["tokens"]["access_token"])
    admin_hdrs = auth_headers(admin["tokens"]["access_token"])
    analyst_hdrs = auth_headers(analyst["tokens"]["access_token"])
    viewer_hdrs = auth_headers(viewer["tokens"]["access_token"])

    org_res = client.post(
        "/api/v1/organizations",
        json={"name": "Acme Corp", "slug": "acme-corp"},
        headers=owner_hdrs,
    )
    assert org_res.status_code == 201
    org_id = org_res.json()["id"]
    assert org_res.json()["role"] == "owner"

    # Owner adds admin, analyst, viewer
    add_admin = client.post(
        f"/api/v1/organizations/{org_id}/members",
        json={"email": "admin@acme.io", "role": "admin"},
        headers=owner_hdrs,
    )
    assert add_admin.status_code == 201
    admin_member_id = add_admin.json()["id"]

    add_analyst = client.post(
        f"/api/v1/organizations/{org_id}/members",
        json={"email": "analyst@acme.io", "role": "analyst"},
        headers=admin_hdrs,
    )
    assert add_analyst.status_code == 201

    add_viewer = client.post(
        f"/api/v1/organizations/{org_id}/members",
        json={"email": "viewer@acme.io", "role": "viewer"},
        headers=admin_hdrs,
    )
    assert add_viewer.status_code == 201
    viewer_member_id = add_viewer.json()["id"]

    # Viewer and analyst cannot manage org or members
    assert (
        client.patch(
            f"/api/v1/organizations/{org_id}",
            json={"name": "Hacked Name"},
            headers=viewer_hdrs,
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/organizations/{org_id}/members",
            json={"email": "other@acme.io", "role": "member"},
            headers=analyst_hdrs,
        ).status_code
        == 403
    )

    # Admin can rename org and update non-owner roles, but cannot promote to owner
    assert (
        client.patch(
            f"/api/v1/organizations/{org_id}",
            json={"name": "Acme Corporation"},
            headers=admin_hdrs,
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/organizations/{org_id}/members/{viewer_member_id}",
            json={"role": "owner"},
            headers=admin_hdrs,
        ).status_code
        == 403
    )

    # Cannot demote or remove the last owner
    members = client.get(f"/api/v1/organizations/{org_id}/members", headers=owner_hdrs).json()
    owner_member_id = next(m["id"] for m in members if m["role"] == "owner")
    assert (
        client.patch(
            f"/api/v1/organizations/{org_id}/members/{owner_member_id}",
            json={"role": "admin"},
            headers=owner_hdrs,
        ).status_code
        == 409
    )
    assert (
        client.delete(
            f"/api/v1/organizations/{org_id}/members/{owner_member_id}",
            headers=owner_hdrs,
        ).status_code
        == 409
    )

    # Owner can promote admin to owner, then demote them back
    assert (
        client.patch(
            f"/api/v1/organizations/{org_id}/members/{admin_member_id}",
            json={"role": "owner"},
            headers=owner_hdrs,
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/organizations/{org_id}/members/{admin_member_id}",
            json={"role": "admin"},
            headers=owner_hdrs,
        ).status_code
        == 200
    )
