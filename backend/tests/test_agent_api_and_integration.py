"""API auth, org isolation, secret safety, and real source integration tests."""

from __future__ import annotations

import asyncio
from decimal import Decimal
from typing import Any
from uuid import UUID

import httpx
import pytest
from app.agents.llm.provider import BaseModelProvider, ModelCallUsage, StructuredModelResponse
from app.agents.schemas.competitor import (
    CompetitorClassificationItem,
    CompetitorDiscoveryLLMOutput,
)
from app.agents.schemas.insight import (
    MarketAnalysisOutput,
    MarketInsightCandidate,
    QualityAssuranceLLMOutput,
)
from app.agents.schemas.pricing import PricingIntelligenceLLMOutput
from app.agents.schemas.product import (
    ProductIntelligenceLLMOutput,
    ProductMatchingLLMOutput,
)
from app.agents.schemas.research_plan import PlannerLLMResponse
from app.agents.schemas.review import ReviewLLMAnalysis
from app.api.deps import get_research_manager
from app.core.config import Settings
from app.database.session import get_redis_client, get_session_factory
from app.jobs.manager import JobManager
from app.jobs.research_manager import ResearchExecutionManager
from app.main import create_app
from httpx import AsyncClient
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession


class IntegrationScriptedProvider(BaseModelProvider):
    """Deterministic model provider for end-to-end API + Phase 2 source integration tests."""

    def resolve_provider_and_model(
        self,
        *,
        provider_override: str | None = None,
        model_override: str | None = None,
    ) -> tuple[str, str]:
        return (provider_override or "gemini", model_override or "gemini-2.5-flash")

    async def generate_structured(
        self,
        *,
        schema: type[Any],
        system_prompt: str,
        user_prompt: str,
        node_name: str,
        temperature: float | None = None,
        provider_override: str | None = None,
        model_override: str | None = None,
    ) -> StructuredModelResponse[Any]:
        mapping: dict[type[BaseModel], BaseModel] = {
            PlannerLLMResponse: PlannerLLMResponse(
                interpreted_objective="Compare olive oil competitors across US market sources",
                product_category="Pantry",
                target_brand_or_product="TerraOlive",
                required_data_types=["competitors", "products", "pricing", "reviews"],
                search_queries=["TerraOlive"],
                unsupported_requests=[],
                planning_notes="Use permitted JSON-LD and Open Food Facts sources.",
            ),
            CompetitorDiscoveryLLMOutput: CompetitorDiscoveryLLMOutput(
                assessments=[
                    CompetitorClassificationItem(
                        observed_name="TerraOlive Direct",
                        competitor_type="brand",
                        confidence_score=0.95,
                        categories=["Pantry"],
                        discovery_rationale="Verified via collected product metadata.",
                        include_as_competitor=True,
                    )
                ],
                discovered_categories=["Pantry"],
                notes="Grounded competitor summary.",
            ),
            ProductIntelligenceLLMOutput: ProductIntelligenceLLMOutput(
                summary="Extracted product identifiers and Schema.org metadata.",
                key_specifications_found=["volume_ml"],
                identifier_coverage_notes="GTIN extracted.",
                product_highlights=["TerraOlive Extra Virgin 500ml"],
            ),
            PricingIntelligenceLLMOutput: PricingIntelligenceLLMOutput(
                summary="Observed USD pricing natively.",
                regional_pricing_observations=["US: 24.99 USD"],
                price_change_notes=[],
                currency_notes="Preserved original USD currency.",
            ),
            ReviewLLMAnalysis: ReviewLLMAnalysis(
                positive_themes=["Rich aroma", "Dark glass bottle"],
                negative_themes=[],
                repeated_complaints=[],
                feature_requests=[],
                satisfaction_summary="Customers praised the harvest freshness and bottle seal.",
            ),
            ProductMatchingLLMOutput: ProductMatchingLLMOutput(
                evaluations=[],
                matching_summary="Single catalog product verified.",
            ),
            QualityAssuranceLLMOutput: QualityAssuranceLLMOutput(
                overall_status="verified",
                should_retry=False,
                verified_summary="Source evidence, GTIN, and USD pricing validated.",
                rejected_references=[],
            ),
            MarketAnalysisOutput: MarketAnalysisOutput(
                executive_summary="TerraOlive USD pricing and verified Schema.org review analyzed.",
                insights=[
                    MarketInsightCandidate(
                        insight_type="pricing",
                        title="Verified Storefront Pricing & Customer Feedback",
                        summary=(
                            "TerraOlive 500ml retails at 24.99 USD with positive review feedback."
                        ),
                        measured_facts=["Price 24.99 USD recorded from permitted JSON-LD source."],
                        interpretations=["Positioned in mid-premium pantry segment."],
                        confidence_score=0.9,
                        countries_covered=["US"],
                    )
                ],
                positioning_gaps=["No EU pricing snapshot collected"],
                evidence_limitations=[],
            ),
        }
        return StructuredModelResponse(
            parsed=mapping[schema],
            usage=ModelCallUsage(
                provider="gemini",
                model_name="gemini-2.5-flash",
                prompt_tokens=100,
                completion_tokens=50,
                total_tokens=150,
                estimated_cost_usd=Decimal("0.000120"),
                latency_ms=8,
            ),
        )


async def _register_login_create_org(
    client: AsyncClient,
    *,
    email: str,
    org_name: str,
) -> tuple[str, dict[str, Any]]:
    reg_resp = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword123!", "full_name": org_name},
    )
    assert reg_resp.status_code == 201, reg_resp.text
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "StrongPassword123!"},
    )
    assert login_resp.status_code == 200, login_resp.text
    token = login_resp.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    org_resp = await client.post(
        "/api/v1/organizations",
        headers=headers,
        json={"name": org_name},
    )
    return token, org_resp.json()


@pytest.mark.asyncio
async def test_agent_api_authorization_org_isolation_and_idempotency(
    client: AsyncClient,
) -> None:
    unauth = await client.get("/api/v1/agent-research")
    assert unauth.status_code == 401

    token_a, org_a = await _register_login_create_org(
        client, email="owner_a@example.com", org_name="Alpha Org"
    )
    token_b, org_b = await _register_login_create_org(
        client, email="owner_b@example.com", org_name="Beta Org"
    )
    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # Owner A creates a market & launches autonomous research
    mkt_resp = await client.post(
        "/api/v1/markets",
        headers=headers_a,
        json={
            "code": "US",
            "name": "United States",
            "country_code": "US",
            "currency_code": "USD",
            "region": "North America",
        },
    )
    assert mkt_resp.status_code == 201

    payload = {
        "organization_id": org_a["id"],
        "objective": "Evaluate specialty coffee roasters across US",
        "category": "Beverages",
        "brand_or_product": "NordicRoast",
        "target_countries": ["US"],
        "research_depth": "quick",
        "idempotency_key": "idem-research-key-1",
    }
    create_resp = await client.post("/api/v1/agent-research", headers=headers_a, json=payload)
    assert create_resp.status_code == 202
    created = create_resp.json()
    research_id = created["id"]
    assert created["status"] in ("queued", "pending")

    # Idempotency check returns identical execution without duplicating
    create_dup = await client.post("/api/v1/agent-research", headers=headers_a, json=payload)
    assert create_dup.status_code == 202
    assert create_dup.json()["id"] == research_id

    # Owner A can read detail, agents, insights, evidence, competitors, and cancel
    assert (
        await client.get(f"/api/v1/agent-research/{research_id}", headers=headers_a)
    ).status_code == 200
    assert (
        await client.get(f"/api/v1/agent-research/{research_id}/agents", headers=headers_a)
    ).status_code == 200
    assert (
        await client.get(f"/api/v1/agent-research/{research_id}/insights", headers=headers_a)
    ).status_code == 200
    assert (
        await client.get(f"/api/v1/agent-research/{research_id}/evidence", headers=headers_a)
    ).status_code == 200
    assert (
        await client.get("/api/v1/agent-research/competitors", headers=headers_a)
    ).status_code == 200
    assert (
        await client.get("/api/v1/agent-research/insights", headers=headers_a)
    ).status_code == 200

    # Organization B CANNOT view, list with org_a filter, cancel, or resume Org A's research!
    assert (
        await client.get(f"/api/v1/agent-research/{research_id}", headers=headers_b)
    ).status_code == 403
    assert (
        await client.get(f"/api/v1/agent-research?organization_id={org_a['id']}", headers=headers_b)
    ).status_code == 403
    assert (
        await client.post(f"/api/v1/agent-research/{research_id}/cancel", headers=headers_b)
    ).status_code == 403
    assert (
        await client.post(f"/api/v1/agent-research/{research_id}/resume", headers=headers_b)
    ).status_code == 403

    # Owner A cancels queued execution -> 200 cancelled; then resumes -> 200 queued
    cancel_resp = await client.post(
        f"/api/v1/agent-research/{research_id}/cancel", headers=headers_a
    )
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == "cancelled"

    resume_resp = await client.post(
        f"/api/v1/agent-research/{research_id}/resume", headers=headers_a
    )
    assert resume_resp.status_code == 200
    assert resume_resp.json()["status"] == "queued"

    # Org B Viewer role check: register a viewer and ensure write/POST is forbidden
    viewer_token, _ = await _register_login_create_org(
        client, email="viewer_x@example.com", org_name="Viewer Own Org"
    )
    viewer_headers = {"Authorization": f"Bearer {viewer_token}"}
    await client.post(
        f"/api/v1/organizations/{org_a['id']}/members",
        headers=headers_a,
        json={"email": "viewer_x@example.com", "role": "viewer"},
    )
    forbidden_start = await client.post(
        "/api/v1/agent-research",
        headers=viewer_headers,
        json={
            "organization_id": org_a["id"],
            "objective": "Viewer must not start jobs",
            "target_countries": ["US"],
        },
    )
    assert forbidden_start.status_code == 403


@pytest.mark.asyncio
async def test_end_to_end_real_phase2_collectors_partial_source_and_no_secret_leak(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Exercise POST -> ResearchExecutionManager -> Phase 2 Collectors -> PostgreSQL -> Detail."""
    # Set proxy secrets in settings and verify they never appear in DB or API output.
    secret_user = "dp_secret_user_xyz"
    secret_pass = "dp_super_secret_pw_987"
    settings = Settings(
        agent_worker_enabled=False,
        agent_checkpoint_enabled=False,
        dataimpulse_enabled=True,
        dataimpulse_username=secret_user,
        dataimpulse_password=secret_pass,
        gemini_api_key="dummy-never-leaked-gemini-key",
    )
    session_factory = get_session_factory()
    redis_client = get_redis_client()

    # Controlled HTTP responses serving Schema.org JSON-LD HTML & Open Food Facts fixture
    jsonld_html = """
    <html><head>
    <script type="application/ld+json">
    {
      "@context": "https://schema.org/",
      "@type": "Product",
      "name": "TerraOlive Extra Virgin Olive Oil 500ml",
      "sku": "TO-500",
      "gtin13": "0012345678905",
      "brand": {"@type": "Brand", "name": "TerraOlive Direct"},
      "offers": {
        "@type": "Offer",
        "price": "24.99",
        "priceCurrency": "USD",
        "availability": "https://schema.org/InStock",
        "url": "https://store.terraolive.example/products/500ml"
      },
      "aggregateRating": {"@type": "AggregateRating", "ratingValue": "4.8", "reviewCount": 14},
      "review": [
        {
          "@type": "Review",
          "author": {"@type": "Person", "name": "Elena"},
          "datePublished": "2026-11-10",
          "reviewBody": "Rich aroma and dark glass bottle protects freshness.",
          "reviewRating": {"@type": "Rating", "ratingValue": 5}
        }
      ]
    }
    </script></head><body><h1>TerraOlive</h1></body></html>
    """

    def _mock_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "terraolive.example" in url:
            return httpx.Response(
                200,
                text=jsonld_html,
                headers={"content-type": "text/html; charset=utf-8"},
            )
        if "prices.openfoodfacts.org" in url:
            # Simulate failed external OFF source (404 non-retryable) -> tests partial completion
            return httpx.Response(404, json={"error": "upstream unavailable"})
        return httpx.Response(404, text="Not Found")

    # Allow test domain without live DNS resolution and route AsyncClient to MockTransport
    monkeypatch.setattr(
        "socket.getaddrinfo",
        lambda host, *args, **kwargs: [(2, 1, 6, "", ("93.184.216.34", 443))],
    )
    orig_async_client = httpx.AsyncClient

    def _patched_async_client(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        kwargs["transport"] = httpx.MockTransport(_mock_handler)
        return orig_async_client(*args, **kwargs)

    monkeypatch.setattr("app.collectors.http.client.httpx.AsyncClient", _patched_async_client)

    job_manager = JobManager(
        settings=settings, session_factory=session_factory, redis_client=redis_client
    )
    research_manager = ResearchExecutionManager(
        settings=settings,
        session_factory=session_factory,
        job_manager=job_manager,
        redis_client=redis_client,
        model_provider=IntegrationScriptedProvider(),
    )

    test_app = create_app()
    test_app.dependency_overrides[get_research_manager] = lambda: research_manager

    transport = httpx.ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as api_client:
        token, org = await _register_login_create_org(
            api_client, email="integ@example.com", org_name="Integration Org"
        )
        headers = {"Authorization": f"Bearer {token}"}
        await api_client.post(
            "/api/v1/markets",
            headers=headers,
            json={
                "code": "US",
                "name": "United States",
                "country_code": "US",
                "currency_code": "USD",
                "region": "North America",
            },
        )

        start_resp = await api_client.post(
            "/api/v1/agent-research",
            headers=headers,
            json={
                "organization_id": org["id"],
                "objective": "Analyze TerraOlive olive oil pricing and reviews in US",
                "category": "Pantry",
                "brand_or_product": "TerraOlive",
                "target_countries": ["US"],
                "research_depth": "quick",
                "target_urls": ["https://store.terraolive.example/products/500ml"],
            },
        )
        assert start_resp.status_code == 202
        exec_id = UUID(start_resp.json()["id"])

        # Execute the queued workflow directly via ResearchExecutionManager
        await research_manager.run_execution_now(exec_id)

        detail_resp = await api_client.get(f"/api/v1/agent-research/{exec_id}", headers=headers)
        assert detail_resp.status_code == 200
        detail = detail_resp.json()

        # OFF returned 503 while PermittedJsonLdSource succeeded -> partial/completed with evidence
        assert detail["status"] in ("completed", "partially_completed")
        assert detail["progress_percent"] == 100
        assert detail["verified_observations_count"] >= 2
        assert detail["review_availability_status"] == "available"
        assert detail["review_summary_payload"]["review_count"] == 1
        assert len(detail["insights"]) >= 1
        assert len(detail["evidence_references"]) >= 1
        assert len(detail["agent_runs"]) >= 7

        # Verify proxy credentials and LLM API key NEVER leaked into JSON outputs
        serialized = detail_resp.text
        assert secret_user not in serialized
        assert secret_pass not in serialized
        assert "dummy-never-leaked-gemini-key" not in serialized

    await research_manager.stop_worker()
    await asyncio.sleep(0)
