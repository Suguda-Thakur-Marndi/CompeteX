"""End-to-end API tests for organizations, markets, and research projects."""

import pytest
from httpx import AsyncClient


async def _register_user(
    client: AsyncClient,
    email: str,
    full_name: str,
    org_name: str,
) -> tuple[str, str]:
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": full_name,
            "password": "StrongPassword!123",
            "organization_name": org_name,
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    return data["access_token"], data["organizations"][0]["id"]


@pytest.mark.asyncio
async def test_market_and_research_project_lifecycle_with_org_isolation(
    client: AsyncClient,
) -> None:
    token_a, org_a_id = await _register_user(
        client,
        "alice@competex.ai",
        "Alice Mercer",
        "Mercer Retail",
    )
    token_b, _ = await _register_user(
        client,
        "bob@competex.ai",
        "Bob Thorne",
        "Thorne Goods",
    )

    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # Create a market
    market_resp = await client.post(
        "/api/v1/markets",
        headers=headers_a,
        json={
            "code": "DE",
            "name": "Germany",
            "country_code": "DE",
            "currency_code": "EUR",
            "region": "Europe",
            "marketplace_domain": "amazon.de",
        },
    )
    assert market_resp.status_code == 201
    market_id = market_resp.json()["id"]

    # Create a research project in Org A
    project_resp = await client.post(
        "/api/v1/projects",
        headers=headers_a,
        json={
            "organization_id": org_a_id,
            "market_id": market_id,
            "name": "EU Home Espresso Benchmark",
            "description": "Initial scope for European espresso machine pricing.",
            "target_category": "Kitchen Appliances",
        },
    )
    assert project_resp.status_code == 201
    project = project_resp.json()
    assert project["slug"] == "eu-home-espresso-benchmark"
    assert project["status"] == "draft"
    assert project["market"]["code"] == "DE"

    # Org B user cannot read or mutate Org A's project
    forbidden_get = await client.get(
        f"/api/v1/projects/{project['id']}",
        headers=headers_b,
    )
    assert forbidden_get.status_code == 403

    # Update project status
    patch_resp = await client.patch(
        f"/api/v1/projects/{project['id']}",
        headers=headers_a,
        json={"status": "configured"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["status"] == "configured"

    # Add Bob as a viewer to Org A
    add_member_resp = await client.post(
        f"/api/v1/organizations/{org_a_id}/members",
        headers=headers_a,
        json={"email": "bob@competex.ai", "role": "viewer"},
    )
    assert add_member_resp.status_code == 201

    # Bob can now read the project, but viewer cannot modify it
    bob_get = await client.get(f"/api/v1/projects/{project['id']}", headers=headers_b)
    assert bob_get.status_code == 200

    bob_patch = await client.patch(
        f"/api/v1/projects/{project['id']}",
        headers=headers_b,
        json={"name": "Unauthorized Edit"},
    )
    assert bob_patch.status_code == 403

    # Owner deletes the project
    delete_resp = await client.delete(f"/api/v1/projects/{project['id']}", headers=headers_a)
    assert delete_resp.status_code == 204
