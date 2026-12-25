"""Phase 7 integration, FX policy, PDF/JSON export, RBAC, and tenant-isolation tests."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from io import BytesIO
from uuid import UUID

import pytest
from app.analytics.fx_provider import BaseExchangeRateProvider, ExchangeRateQuote
from app.core.config import get_settings
from app.models.competitor import Competitor
from app.models.market import Market
from app.models.membership import OrganizationMembership, OrganizationRole
from app.models.price_observation import PriceObservation
from app.models.product import DataQualityStatus, Product
from app.models.research_source import ResearchSource
from app.simulation.schemas import (
    SimulationAssumptionInput,
    SimulationRunExecuteRequest,
    SimulationScenarioCreateRequest,
)
from app.simulation.service import SimulationService
from httpx import AsyncClient
from pypdf import PdfReader
from sqlalchemy.ext.asyncio import AsyncSession


async def _register(client: AsyncClient, email: str, org_name: str) -> tuple[str, str, str]:
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": "Phase7 Strategist",
            "password": "StrongPassword!123",
            "organization_name": org_name,
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    return data["access_token"], data["organizations"][0]["id"], data["user"]["id"]


class _DateEnforcingFxProvider(BaseExchangeRateProvider):
    """Stub returning today's rate when asked for yesterday to prove strict historical rejection."""

    async def get_rate(
        self,
        from_currency: str,
        to_currency: str,
        *,
        observation_date: date | None = None,
        provider: str | None = None,
        providers: list[str] | str | None = None,
        expand_providers: bool = False,
        fallback_policy: str = "strict",
    ) -> ExchangeRateQuote:
        _ = (provider, providers, expand_providers)
        today = datetime.now(UTC).date()
        # Simulate provider returning a prior date (2026-12-10) when exact historical date missing
        returned_date = (
            date(2026, 12, 10)
            if observation_date == date(2026, 12, 12)
            else (observation_date or today)
        )
        return ExchangeRateQuote(
            base_currency=from_currency,
            quote_currency=to_currency,
            rate=Decimal("0.92000000"),
            fx_source="Frankfurter API v2 (Blended)",
            rate_timestamp=datetime(
                returned_date.year, returned_date.month, returned_date.day, 16, 0, tzinfo=UTC
            ),
            is_available=True,
            observation_date=returned_date,
        )


@pytest.mark.asyncio
async def test_phase7_e2e_lifecycle_reproducibility_idempotency_exports_and_comparisons(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    tok_a, org_a, _ = await _register(client, "sim_a@competex.ai", "Sim Org A")
    hdr_a = {"Authorization": f"Bearer {tok_a}"}
    org_uuid = UUID(org_a)
    now = datetime.now(UTC)

    mkt = Market(
        code="US",
        name="United States",
        country_code="US",
        currency_code="USD",
        region="North America",
        is_active=True,
    )
    src = ResearchSource(
        source_key="shopify_sim",
        name="Shopify Public",
        source_type="api",
        base_url="https://store.example",
        supported_countries=["US"],
        is_active=True,
    )
    db_session.add_all([mkt, src])
    await db_session.flush()

    comp = Competitor(
        organization_id=org_uuid,
        market_id=mkt.id,
        name="Apex Peer",
        slug="apex-peer",
        domain="apexpeer.example",
        website_url="https://apexpeer.example",
        source_key="shopify_sim",
    )
    db_session.add(comp)
    await db_session.flush()

    p1 = Product(
        organization_id=org_uuid,
        competitor_id=comp.id,
        market_id=mkt.id,
        source_id=src.id,
        external_id="sku-1",
        title="Desk Stand",
        brand="Apex",
        product_url="https://store.example/p/desk-stand",
        category="Accessories",
        specifications={"material": "aluminum"},
        availability="in_stock",
        data_quality_status=DataQualityStatus.VALID.value,
        source_url="https://store.example/products.json",
        collected_at=now - timedelta(hours=2),
    )
    p2 = Product(
        organization_id=org_uuid,
        competitor_id=comp.id,
        market_id=mkt.id,
        source_id=src.id,
        external_id="sku-2",
        title="Rival Stand",
        brand="Apex",
        product_url="https://store.example/p/rival-stand",
        category="Accessories",
        specifications={"material": "steel", "foldable": "yes"},
        availability="in_stock",
        data_quality_status=DataQualityStatus.VALID.value,
        source_url="https://store.example/products.json",
        collected_at=now - timedelta(hours=2),
    )
    db_session.add_all([p1, p2])
    await db_session.flush()

    db_session.add_all(
        [
            PriceObservation(
                organization_id=org_uuid,
                product_id=p1.id,
                market_id=mkt.id,
                source_id=src.id,
                price_amount=Decimal("50.0000"),
                currency_code="USD",
                availability="in_stock",
                is_discounted=False,
                source_url="https://store.example/p/desk-stand",
                observed_at=now - timedelta(hours=1),
            ),
            PriceObservation(
                organization_id=org_uuid,
                product_id=p2.id,
                market_id=mkt.id,
                source_id=src.id,
                price_amount=Decimal("45.0000"),
                currency_code="USD",
                availability="in_stock",
                is_discounted=True,
                source_url="https://store.example/p/rival-stand",
                observed_at=now - timedelta(hours=1),
            ),
        ]
    )
    await db_session.commit()

    # 1. Create Scenario A (Pricing Adjustment) & Scenario B (Discount Campaign)
    c1 = await client.post(
        "/api/v1/simulations/scenarios",
        headers=hdr_a,
        json={
            "organization_id": org_a,
            "name": "Match Rival Desk Price",
            "scenario_type": "pricing_adjustment",
            "product_id": str(p1.id),
            "market_id": str(mkt.id),
            "target_currency": "USD",
            "config_payload": {
                "pricing_mode": "manual",
                "proposed_price": "44.00",
                "unit_cost": "22.00",
            },
        },
    )
    assert c1.status_code == 201
    sc1 = c1.json()

    c2 = await client.post(
        "/api/v1/simulations/scenarios",
        headers=hdr_a,
        json={
            "organization_id": org_a,
            "name": "Holiday 15% Discount",
            "scenario_type": "discount_campaign",
            "product_id": str(p1.id),
            "market_id": str(mkt.id),
            "target_currency": "USD",
            "config_payload": {"discount_percentage": "15", "campaign_duration_days": 10},
        },
    )
    assert c2.status_code == 201
    sc2 = c2.json()

    # 2. Execute Scenario 1 with idempotency_key -> duplicate call returns exact same run
    r1_first = await client.post(
        f"/api/v1/simulations/scenarios/{sc1['id']}/run",
        headers=hdr_a,
        json={
            "organization_id": org_a,
            "idempotency_key": "idem-run-001",
            "include_ai_interpretation": False,
        },
    )
    assert r1_first.status_code == 201
    r1_dup = await client.post(
        f"/api/v1/simulations/scenarios/{sc1['id']}/run",
        headers=hdr_a,
        json={
            "organization_id": org_a,
            "idempotency_key": "idem-run-001",
            "include_ai_interpretation": False,
        },
    )
    assert r1_dup.status_code == 201
    assert r1_first.json()["id"] == r1_dup.json()["id"]
    run1_id = r1_first.json()["id"]

    # Execute Scenario 2
    r2 = await client.post(
        f"/api/v1/simulations/scenarios/{sc2['id']}/run",
        headers=hdr_a,
        json={"organization_id": org_a, "include_ai_interpretation": False},
    )
    assert r2.status_code == 201
    run2_id = r2.json()["id"]

    # 3. Verify updating Scenario 1 later preserves historical Run 1 reproducibility cleanly
    patch_sc1 = await client.patch(
        f"/api/v1/simulations/scenarios/{sc1['id']}",
        headers=hdr_a,
        json={"config_payload": {"pricing_mode": "manual", "proposed_price": "39.00"}},
    )
    assert patch_sc1.status_code == 200
    run1_reloaded = await client.get(
        f"/api/v1/simulations/runs/{run1_id}",
        headers=hdr_a,
        params={"organization_id": org_a},
    )
    assert run1_reloaded.status_code == 200
    res_map = {m["metric_key"]: m for m in run1_reloaded.json()["results"]}
    assert (
        res_map["proposed_price"]["simulated_value"] == "44.000000"
        or res_map["proposed_price"]["simulated_value"] == "44.00"
    )
    assert any(
        a["assumption_key"] == "proposed_price" and a["assumption_value"] == "44.00"
        for a in run1_reloaded.json()["assumptions_snapshot"]
    )

    # Verify /runs/{run_id}/results
    res_only = await client.get(
        f"/api/v1/simulations/runs/{run1_id}/results",
        headers=hdr_a,
        params={"organization_id": org_a},
    )
    assert res_only.status_code == 200
    assert len(res_only.json()) >= 2

    # 4. Sensitivity sweep endpoint
    sens_resp = await client.post(
        f"/api/v1/simulations/runs/{run1_id}/sensitivity",
        headers=hdr_a,
        json={
            "organization_id": org_a,
            "variables": [
                {
                    "parameter_key": "price_change_pct",
                    "min_value": "-10",
                    "max_value": "10",
                    "step": "10",
                }
            ],
        },
    )
    assert sens_resp.status_code == 200
    assert len(sens_resp.json()["points"]) == 3

    # 5. Comparisons CRUD & retrieval
    cmp_create = await client.post(
        "/api/v1/simulations/comparisons",
        headers=hdr_a,
        json={
            "organization_id": org_a,
            "name": "Price Cut vs 15% Off",
            "run_ids": [run1_id, run2_id],
        },
    )
    assert cmp_create.status_code == 201
    cmp_id = cmp_create.json()["id"]
    assert len(cmp_create.json()["rows"]) == 2
    assert (
        await client.get(f"/api/v1/simulations/comparisons/{cmp_id}", headers=hdr_a)
    ).status_code == 200
    assert (await client.get("/api/v1/simulations/comparisons", headers=hdr_a)).json()[
        "total_count"
    ] == 1

    # 6. Exports: JSON & real readable PDF
    json_exp = await client.get(
        f"/api/v1/simulations/runs/{run1_id}/export",
        headers=hdr_a,
        params={"organization_id": org_a, "format": "json"},
    )
    assert json_exp.status_code == 200
    assert json_exp.headers["content-type"].startswith("application/json")
    assert "Desk Stand" in json_exp.text

    pdf_exp = await client.get(
        f"/api/v1/simulations/runs/{run1_id}/export",
        headers=hdr_a,
        params={"organization_id": org_a, "format": "pdf"},
    )
    assert pdf_exp.status_code == 200
    assert pdf_exp.headers["content-type"].startswith("application/pdf")
    assert pdf_exp.content.startswith(b"%PDF-")
    reader = PdfReader(BytesIO(pdf_exp.content))
    pdf_txt = "\n".join(pg.extract_text() or "" for pg in reader.pages)
    assert "Match Rival Desk Price" in pdf_txt
    assert "Page 1 of " in pdf_txt

    # 7. Deleting an executed scenario archives it while keeping historical runs & comparisons
    del_resp = await client.delete(
        f"/api/v1/simulations/scenarios/{sc2['id']}",
        headers=hdr_a,
        params={"organization_id": org_a},
    )
    assert del_resp.status_code == 204

    active_list = (
        await client.get(
            "/api/v1/simulations/scenarios",
            headers=hdr_a,
            params={"organization_id": org_a},
        )
    ).json()
    assert all(item["id"] != sc2["id"] for item in active_list["scenarios"])

    arch_list = (
        await client.get(
            "/api/v1/simulations/scenarios",
            headers=hdr_a,
            params={"organization_id": org_a, "include_archived": True},
        )
    ).json()
    arch_sc2 = next(item for item in arch_list["scenarios"] if item["id"] == sc2["id"])
    assert arch_sc2["status"] == "archived"
    assert arch_sc2["archived_at"] is not None

    # Historical run, comparison rows, and PDF/JSON exports remain completely intact
    run2_preserved = await client.get(
        f"/api/v1/simulations/runs/{run2_id}",
        headers=hdr_a,
        params={"organization_id": org_a},
    )
    assert run2_preserved.status_code == 200
    assert len(run2_preserved.json()["results"]) >= 2
    assert (
        await client.get(
            f"/api/v1/simulations/runs/{run2_id}/export",
            headers=hdr_a,
            params={"organization_id": org_a, "format": "pdf"},
        )
    ).status_code == 200
    cmp_preserved = await client.get(
        f"/api/v1/simulations/comparisons/{cmp_id}",
        headers=hdr_a,
        params={"organization_id": org_a},
    )
    assert cmp_preserved.status_code == 200
    assert len(cmp_preserved.json()["rows"]) == 2

    # Archived scenarios reject edits and re-execution (409)
    assert (
        await client.patch(
            f"/api/v1/simulations/scenarios/{sc2['id']}",
            headers=hdr_a,
            json={"name": "Mutate Archived"},
        )
    ).status_code == 409
    assert (
        await client.post(
            f"/api/v1/simulations/scenarios/{sc2['id']}/run",
            headers=hdr_a,
            json={"organization_id": org_a},
        )
    ).status_code == 409

    # Unused drafts with zero runs are removed cleanly without destroying any evidence
    draft_resp = await client.post(
        "/api/v1/simulations/scenarios",
        headers=hdr_a,
        json={
            "organization_id": org_a,
            "name": "Unused Draft Scenario",
            "scenario_type": "pricing_adjustment",
            "config_payload": {"pricing_mode": "manual", "proposed_price": "19.00"},
        },
    )
    assert draft_resp.status_code == 201
    draft_id = draft_resp.json()["id"]
    assert (
        await client.delete(
            f"/api/v1/simulations/scenarios/{draft_id}",
            headers=hdr_a,
            params={"organization_id": org_a},
        )
    ).status_code == 204
    assert (
        await client.get(
            f"/api/v1/simulations/scenarios/{draft_id}",
            headers=hdr_a,
            params={"organization_id": org_a},
        )
    ).status_code == 404


@pytest.mark.asyncio
async def test_phase7_historical_fx_strict_vs_prior_and_tenant_rbac_isolation(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    _, org_a, user_a_id = await _register(client, "iso_a@competex.ai", "Iso Org A")
    tok_b, org_b, user_b_id = await _register(client, "iso_b@competex.ai", "Iso Org B")
    hdr_b = {"Authorization": f"Bearer {tok_b}"}

    # Unauthenticated access rejected
    client.cookies.clear()
    assert (await client.get("/api/v1/simulations/scenarios")).status_code == 401
    assert (await client.post("/api/v1/simulations/scenarios", json={})).status_code == 401

    # Seed product with historical date 2026-12-12 in USD and test EUR conversion
    mkt = Market(
        code="US",
        name="United States",
        country_code="US",
        currency_code="USD",
        region="North America",
        is_active=True,
    )
    src = ResearchSource(
        source_key="fx_src",
        name="FX Source",
        source_type="api",
        base_url="https://fx.example",
        supported_countries=["US"],
        is_active=True,
    )
    db_session.add_all([mkt, src])
    await db_session.flush()
    prod = Product(
        organization_id=UUID(org_a),
        market_id=mkt.id,
        source_id=src.id,
        external_id="fx-prod-1",
        title="Historical FX Product",
        product_url="https://fx.example/p1",
        source_url="https://fx.example/products.json",
        collected_at=datetime(2026, 12, 12, 12, 0, tzinfo=UTC),
    )
    db_session.add(prod)
    await db_session.flush()
    db_session.add(
        PriceObservation(
            organization_id=UUID(org_a),
            product_id=prod.id,
            market_id=mkt.id,
            source_id=src.id,
            price_amount=Decimal("100.00"),
            currency_code="USD",
            source_url="https://fx.example/p1",
            observed_at=datetime(2026, 12, 12, 12, 0, tzinfo=UTC),
        )
    )
    await db_session.commit()

    from app.models.user import User

    user_a = await db_session.get(User, UUID(user_a_id))
    assert user_a is not None
    svc = SimulationService(
        db_session,
        settings=get_settings(),
        fx_provider=_DateEnforcingFxProvider(),
    )
    sc = await svc.create_scenario(
        user_a,
        SimulationScenarioCreateRequest(
            organization_id=UUID(org_a),
            name="Historical FX Policy Check",
            scenario_type="pricing_adjustment",  # type: ignore[arg-type]
            product_id=prod.id,
            target_currency="EUR",
            config_payload={"pricing_mode": "manual", "proposed_price": "85.00"},
            assumptions=[
                SimulationAssumptionInput(
                    assumption_key="note",
                    assumption_value="strict_historical_test",
                )
            ],
        ),
    )

    # Under strict policy, date mismatch (2026-12-10 vs 2026-12-12) blocks silent substitution
    strict_run = await svc.run_scenario(
        user_a,
        scenario_id=sc.id,
        payload=SimulationRunExecuteRequest(
            organization_id=UUID(org_a),
            target_currency="EUR",
            effective_date=date(2026, 12, 12),
            fx_fallback_policy="strict",
            include_ai_interpretation=False,
        ),
    )
    assert strict_run.fx_provenance[0].conversion_status == "unavailable"
    assert "Missing FX conversion" in strict_run.warnings
    assert strict_run.results[0].baseline_value is None

    # Historical PriceObservation always uses its own observed_at date (2026-12-12)
    future_override_attempt = await svc.run_scenario(
        user_a,
        scenario_id=sc.id,
        payload=SimulationRunExecuteRequest(
            organization_id=UUID(org_a),
            target_currency="EUR",
            effective_date=date(2026, 12, 17),
            fx_fallback_policy="strict",
            include_ai_interpretation=False,
        ),
    )
    assert future_override_attempt.fx_provenance[0].conversion_status == "unavailable"
    assert future_override_attempt.baseline_snapshot.observed_price_target_currency is None

    # Under explicit prior_available policy, conversion proceeds with full fallback attribution
    prior_run = await svc.run_scenario(
        user_a,
        scenario_id=sc.id,
        payload=SimulationRunExecuteRequest(
            organization_id=UUID(org_a),
            target_currency="EUR",
            effective_date=date(2026, 12, 12),
            fx_fallback_policy="prior_available",
            include_ai_interpretation=False,
        ),
    )
    assert prior_run.fx_provenance[0].conversion_status == "converted"
    assert prior_run.fx_provenance[0].fallback_applied is True
    assert prior_run.fx_provenance[0].converted_amount == "92.00"

    # Cross-tenant Org B cannot inspect, run, delete, or export Org A assets
    assert (
        await client.get(f"/api/v1/simulations/scenarios/{sc.id}", headers=hdr_b)
    ).status_code == 404
    assert (
        await client.get(
            f"/api/v1/simulations/scenarios/{sc.id}",
            headers=hdr_b,
            params={"organization_id": org_a},
        )
    ).status_code == 403
    assert (
        await client.get(
            f"/api/v1/simulations/runs/{strict_run.id}/export",
            headers=hdr_b,
            params={"format": "pdf"},
        )
    ).status_code == 404
    assert (
        await client.post(
            f"/api/v1/simulations/scenarios/{sc.id}/run",
            headers=hdr_b,
            json={"organization_id": org_b},
        )
    ).status_code == 404

    # VIEWER membership cannot create or run simulations (403 RBAC enforced)
    db_session.add(
        OrganizationMembership(
            organization_id=UUID(org_a),
            user_id=UUID(user_b_id),
            role=OrganizationRole.VIEWER.value,
        )
    )
    await db_session.commit()
    assert (
        await client.post(
            "/api/v1/simulations/scenarios",
            headers=hdr_b,
            json={
                "organization_id": org_a,
                "name": "Viewer Write Attempt",
                "scenario_type": "pricing_adjustment",
                "config_payload": {"pricing_mode": "manual", "proposed_price": "10.00"},
            },
        )
    ).status_code == 403
    # Viewer CAN read Org A scenarios
    assert (
        await client.get(
            "/api/v1/simulations/scenarios",
            headers=hdr_b,
            params={"organization_id": org_a},
        )
    ).status_code == 200
