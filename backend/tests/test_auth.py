"""Authentication, Argon2 hashing, JWT, and protected route tests."""

import pytest
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from httpx import AsyncClient


def test_argon2_password_hashing_and_verification() -> None:
    raw = "ObservatoryPass#2026"
    hashed = hash_password(raw)
    assert hashed.startswith("$argon2")
    assert hashed != raw
    assert verify_password(raw, hashed) is True
    assert verify_password("wrong-password", hashed) is False


def test_jwt_roundtrip() -> None:
    token = create_access_token("11111111-1111-1111-1111-111111111111")
    payload = decode_access_token(token)
    assert payload["sub"] == "11111111-1111-1111-1111-111111111111"
    assert payload["type"] == "access"


@pytest.mark.asyncio
async def test_register_login_and_protected_me_flow(client: AsyncClient) -> None:
    register_response = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "Analyst@CompeteX.ai",
            "full_name": "Elena Vance",
            "password": "SecurePassword!99",
            "organization_name": "Vance Analytics",
        },
    )
    assert register_response.status_code == 201
    register_data = register_response.json()
    assert register_data["token_type"] == "bearer"
    assert register_data["user"]["email"] == "analyst@competex.ai"
    assert "password_hash" not in register_data["user"]
    assert len(register_data["organizations"]) == 1
    assert register_data["organizations"][0]["name"] == "Vance Analytics"
    assert register_data["organizations"][0]["role"] == "owner"

    # Duplicate email fails with 409 Conflict
    dup_response = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "analyst@competex.ai",
            "full_name": "Duplicate",
            "password": "SecurePassword!99",
        },
    )
    assert dup_response.status_code == 409
    assert dup_response.json()["error"]["code"] == "CONFLICT"

    # Invalid password fails with 401
    bad_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "analyst@competex.ai", "password": "Incorrect!123"},
    )
    assert bad_login.status_code == 401

    # Valid login issues token
    login_response = await client.post(
        "/api/v1/auth/login",
        json={"email": "analyst@competex.ai", "password": "SecurePassword!99"},
    )
    assert login_response.status_code == 200
    access_token = login_response.json()["access_token"]

    # Protected route rejects missing token and cookie
    client.cookies.clear()
    unauth_me = await client.get("/api/v1/auth/me")
    assert unauth_me.status_code == 401

    # Protected route accepts valid bearer token
    me_response = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert me_response.status_code == 200
    me_data = me_response.json()
    assert me_data["user"]["full_name"] == "Elena Vance"
    assert len(me_data["organizations"]) == 1
