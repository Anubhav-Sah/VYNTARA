"""Authentication, token rotation, and logout revocation tests."""

from fastapi.testclient import TestClient

from tests.conftest import auth_headers, register_and_login


def test_register_duplicate_email_and_login_flow(client: TestClient) -> None:
    created = register_and_login(
        client, email="Alice@Company.com", full_name="Alice Admin", password="Password123!"
    )
    assert created["user"]["email"] == "alice@company.com"
    assert created["tokens"]["token_type"] == "bearer"

    dup = client.post(
        "/api/v1/auth/register",
        json={"email": "alice@company.com", "full_name": "Duplicate", "password": "Password123!"},
    )
    assert dup.status_code == 409

    bad_login = client.post(
        "/api/v1/auth/login",
        json={"email": "alice@company.com", "password": "WrongPassword!"},
    )
    assert bad_login.status_code == 401

    good_login = client.post(
        "/api/v1/auth/login",
        json={"email": "alice@company.com", "password": "Password123!"},
    )
    assert good_login.status_code == 200
    access_token = good_login.json()["tokens"]["access_token"]

    me = client.get("/api/v1/users/me", headers=auth_headers(access_token))
    assert me.status_code == 200
    assert me.json()["email"] == "alice@company.com"


def test_users_me_requires_valid_bearer_token(client: TestClient) -> None:
    assert client.get("/api/v1/users/me").status_code == 401
    assert client.get("/api/v1/users/me", headers=auth_headers("not-a-jwt")).status_code == 401


def test_refresh_token_rotation_and_reuse_revocation(client: TestClient) -> None:
    auth = register_and_login(client)
    first_refresh = auth["tokens"]["refresh_token"]

    rotated = client.post("/api/v1/auth/refresh", json={"refresh_token": first_refresh})
    assert rotated.status_code == 200
    second_refresh = rotated.json()["refresh_token"]
    assert second_refresh != first_refresh

    # Reusing an already-rotated refresh token must fail AND revoke active tokens.
    reused = client.post("/api/v1/auth/refresh", json={"refresh_token": first_refresh})
    assert reused.status_code == 401

    after_reuse = client.post("/api/v1/auth/refresh", json={"refresh_token": second_refresh})
    assert after_reuse.status_code == 401


def test_logout_revokes_refresh_token(client: TestClient) -> None:
    auth = register_and_login(client)
    refresh_token = auth["tokens"]["refresh_token"]

    logout = client.post("/api/v1/auth/logout", json={"refresh_token": refresh_token})
    assert logout.status_code == 204

    refresh_after_logout = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_token})
    assert refresh_after_logout.status_code == 401
