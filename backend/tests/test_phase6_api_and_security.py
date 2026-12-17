"""Database, API, RBAC, multi-tenant isolation, and end-to-end tests for Phase 6."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from io import BytesIO
from uuid import UUID, uuid4

import pytest
from app.core.config import get_settings
from app.models.agent_research import (
    MatchValidationStatus,
    ProductMatchResult,
    QAStatus,
    ResearchExecution,
)
from app.models.competitor import Competitor
from app.models.market import Market
from app.models.membership import OrganizationMembership, OrganizationRole
from app.models.monitoring import (
    AlertSeverity,
    ChangeCategory,
    DetectedChange,
    MonitoringConfiguration,
    MonitoringFrequency,
    MonitoringTargetType,
)
from app.models.price_observation import PriceObservation
from app.models.product import DataQualityStatus, Product
from app.models.research_source import ResearchSource
from app.strategic_intelligence.service import StrategicIntelligenceService
from httpx import AsyncClient
from pypdf import PdfReader
from sqlalchemy.ext.asyncio import AsyncSession


async def _register_user(client: AsyncClient, email: str, org_name: str) -> tuple[str, str, str]:
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": "Phase6 User",
            "password": "StrongPassword!123",
            "organization_name": org_name,
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    return data["access_token"], data["organizations"][0]["id"], data["user"]["id"]


@pytest.mark.asyncio
async def test_phase6_end_to_end_synthesis_missing_data_honesty_and_triage(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    tok_a, org_a, user_a = await _register_user(client, "strat_a@competex.ai", "Org Alpha")
    headers_a = {"Authorization": f"Bearer {tok_a}"}
    org_uuid = UUID(org_a)
    now = datetime.now(UTC)

    market = Market(
        code="US",
        name="United States",
        country_code="US",
        currency_code="USD",
        region="North America",
        is_active=True,
    )
    src = ResearchSource(
        source_key="shopify_json",
        name="Shopify Storefront",
        source_type="api",
        base_url="https://shopify.example",
        supported_countries=["US"],
        is_active=True,
    )
    db_session.add_all([market, src])
    await db_session.flush()

    comp_strong = Competitor(
        organization_id=org_uuid,
        market_id=market.id,
        name="Alpha Gear",
        slug="alpha-gear",
        domain="alphagear.example",
        website_url="https://alphagear.example",
        source_key="shopify_json",
    )
    comp_sparse = Competitor(
        organization_id=org_uuid,
        market_id=market.id,
        name="Sparse Rival",
        slug="sparse-rival",
        domain="sparse.example",
        website_url="https://sparse.example",
        source_key="shopify_json",
    )
    db_session.add_all([comp_strong, comp_sparse])
    await db_session.flush()

    # Validated matched pair + 3rd product with missing fields & sparse competitor
    prod_target = Product(
        organization_id=org_uuid,
        competitor_id=comp_strong.id,
        market_id=market.id,
        source_id=src.id,
        external_id="alpha-1",
        title="Pro Wireless Mic USB-C",
        brand="Alpha",
        model_number="PM-100",
        sku="AL-PM100",
        gtin="0123456789012",
        category="Microphones",
        description="Studio condenser wireless microphone with USB-C digital output.",
        product_url="https://alphagear.example/pm100",
        source_url="https://alphagear.example/pm100",
        availability="in_stock",
        data_quality_status=DataQualityStatus.VALID.value,
        collected_at=now - timedelta(hours=4),
        specifications={
            "warranty": "2 Years",
            "materials": "Anodized Aluminum",
            "explicitly_absent_features": ["XLR Cable"],
        },
        raw_attributes={
            "shippingDetails": "Free 2-day US shipping",
            "aggregateRating": {"ratingValue": 4.6, "reviewCount": 4},
            "review": [
                {
                    "reviewBody": "Battery life drops after 3 hours, wish it lasted longer.",
                    "reviewRating": {"ratingValue": 2},
                    "datePublished": (now - timedelta(days=2)).isoformat(),
                },
                {
                    "reviewBody": "Battery drains too fast during recording sessions.",
                    "reviewRating": {"ratingValue": 2},
                    "datePublished": (now - timedelta(days=1)).isoformat(),
                },
                {
                    "reviewBody": "Build quality and aluminum stand are solid for podcasts.",
                    "reviewRating": {"ratingValue": 5},
                    "datePublished": (now - timedelta(days=1)).isoformat(),
                },
            ],
        },
    )
    prod_peer = Product(
        organization_id=org_uuid,
        competitor_id=comp_sparse.id,
        market_id=market.id,
        source_id=src.id,
        external_id="sparse-1",
        title="Pro Wireless Mic USB-C Edition",
        brand="Alpha",
        model_number="PM-100",
        sku="SP-PM100",
        gtin="0123456789012",
        category="Microphones",
        product_url="https://sparse.example/pm100",
        source_url="https://sparse.example/pm100",
        availability="in_stock",
        data_quality_status=DataQualityStatus.VALID.value,
        collected_at=now - timedelta(hours=3),
        specifications={"XLR Cable": True},  # Warranty omitted -> unknown_not_observed!
        raw_attributes={},
    )
    db_session.add_all([prod_target, prod_peer])
    await db_session.flush()

    exec_rec = ResearchExecution(
        organization_id=org_uuid,
        objective="Match wireless microphone products",
        langgraph_thread_id=f"thread-{uuid4()}",
    )
    db_session.add(exec_rec)
    await db_session.flush()

    db_session.add(
        ProductMatchResult(
            organization_id=org_uuid,
            execution_id=exec_rec.id,
            primary_product_id=prod_target.id,
            matched_product_id=prod_peer.id,
            match_confidence=Decimal("0.960"),
            validation_status=MatchValidationStatus.MATCHED.value,
            matched_identifiers=["gtin:0123456789012"],
            differences=[],
            matching_explanation="Exact GTIN match",
            qa_status=QAStatus.VERIFIED.value,
        )
    )

    # Price observations showing prod_target above peer price
    db_session.add_all(
        [
            PriceObservation(
                organization_id=org_uuid,
                product_id=prod_target.id,
                market_id=market.id,
                source_id=src.id,
                price_amount=Decimal("160.00"),
                currency_code="USD",
                availability="in_stock",
                source_url=prod_target.source_url,
                observed_at=now - timedelta(days=5),
            ),
            PriceObservation(
                organization_id=org_uuid,
                product_id=prod_target.id,
                market_id=market.id,
                source_id=src.id,
                price_amount=Decimal("165.00"),
                currency_code="USD",
                availability="in_stock",
                source_url=prod_target.source_url,
                observed_at=now - timedelta(hours=2),
            ),
            PriceObservation(
                organization_id=org_uuid,
                product_id=prod_peer.id,
                market_id=market.id,
                source_id=src.id,
                price_amount=Decimal("110.00"),
                currency_code="USD",
                availability="in_stock",
                source_url=prod_peer.source_url,
                observed_at=now - timedelta(hours=2),
            ),
            PriceObservation(
                organization_id=org_uuid,
                product_id=prod_peer.id,
                market_id=market.id,
                source_id=src.id,
                price_amount=Decimal("115.00"),
                currency_code="USD",
                availability="in_stock",
                source_url=prod_peer.source_url,
                observed_at=now - timedelta(hours=1),
            ),
        ]
    )

    mon_cfg = MonitoringConfiguration(
        organization_id=org_uuid,
        market_id=market.id,
        created_by_id=UUID(user_a),
        name="Mic Monitor",
        target_type=MonitoringTargetType.PRODUCT.value,
        target_identifiers=[str(prod_target.id)],
        selected_sources=["shopify_json"],
        frequency=MonitoringFrequency.DAILY.value,
    )
    db_session.add(mon_cfg)
    await db_session.flush()

    db_session.add(
        DetectedChange(
            organization_id=org_uuid,
            monitoring_config_id=mon_cfg.id,
            target_id=str(prod_target.id),
            target_type="product",
            product_id=prod_target.id,
            competitor_id=comp_strong.id,
            market_id=market.id,
            change_category=ChangeCategory.PRICING.value,
            change_type="price_increased",
            severity=AlertSeverity.MEDIUM.value,
            previous_value={"price": "160.00"},
            new_value={"price": "165.00"},
            absolute_diff=Decimal("5.0000"),
            percentage_diff=Decimal("3.13"),
            currency_code="USD",
            source_url=prod_target.source_url,
            evidence_ref=f"obs:{uuid4()}",
            detected_at=now - timedelta(hours=1),
            confidence=Decimal("0.950"),
            verification_status="verified",
            summary="Alpha Gear price rose slightly while staying above peer median.",
            change_fingerprint=f"fp-{uuid4()}",
        )
    )
    await db_session.commit()

    # 1. Refresh & persist synthesis via REST API (AI disabled / fallback safe)
    refresh_resp = await client.post(
        "/api/v1/strategic-intelligence/refresh",
        headers=headers_a,
        json={
            "organization_id": org_a,
            "country_code": "US",
            "target_currency": "USD",
            "window_days": 30,
            "include_ai_interpretation": True,
        },
    )
    assert refresh_resp.status_code == 200
    overview = refresh_resp.json()
    assert overview["analysis_run_id"] is not None
    assert overview["counts"]["competitors_analyzed"] == 2
    assert overview["counts"]["pricing_strategies"] == 2
    assert overview["customer_needs_status"] == "available"

    # 2. Check Module B competitor profiles: Sparse Rival has unobserved reviews, NOT weak reviews
    comp_resp = await client.get(
        f"/api/v1/strategic-intelligence/competitors?organization_id={org_a}",
        headers=headers_a,
    )
    assert comp_resp.status_code == 200
    profiles = {p["competitor_name"]: p for p in comp_resp.json()["profiles"]}
    sparse_profile = profiles["Sparse Rival"]
    assert any(
        u["dimension"] == "customer_reviews" for u in sparse_profile["unobserved_indicators"]
    )
    assert not any(w["dimension"] == "customer_reviews" for w in sparse_profile["weaknesses"])

    # 3. Check Module C pricing postures
    price_resp = await client.get(
        f"/api/v1/strategic-intelligence/pricing-strategies?organization_id={org_a}&target_currency=USD",
        headers=headers_a,
    )
    assert price_resp.status_code == 200
    by_prod = {s["product_title"]: s for s in price_resp.json()["strategies"]}
    assert by_prod["Pro Wireless Mic USB-C"]["strategy_type"] == "consider_price_reduction"
    assert by_prod["Pro Wireless Mic USB-C Edition"]["strategy_type"] == "consider_price_increase"

    # 4. Check Module D tri-state positioning matrix
    pos_resp = await client.get(
        f"/api/v1/strategic-intelligence/product-positioning?organization_id={org_a}",
        headers=headers_a,
    )
    assert pos_resp.status_code == 200
    pos = pos_resp.json()["analyses"][0]
    assert pos["is_validated_match"] is True
    warranty_row = next(r for r in pos["feature_matrix"] if r["attribute_key"] == "core:warranty")
    assert warranty_row["cells_by_product"][str(prod_target.id)]["state"] == "present"
    assert warranty_row["cells_by_product"][str(prod_peer.id)]["state"] == "unknown_not_observed"
    xlr_row = next(r for r in pos["feature_matrix"] if r["label"] == "XLR Cable")
    assert xlr_row["cells_by_product"][str(prod_target.id)]["state"] == "explicitly_absent"

    # 5. Check Module E verified customer needs
    needs_resp = await client.get(
        f"/api/v1/strategic-intelligence/customer-needs?organization_id={org_a}",
        headers=headers_a,
    )
    assert needs_resp.status_code == 200
    needs = needs_resp.json()
    assert needs["availability_status"] == "available"
    assert needs["text_reviews_count"] == 3
    assert any(n["category"] == "battery_life" for n in needs["recurring_complaints"])

    # 6. List recommendations & triage one, then refresh again and verify triage preserved
    rec_resp = await client.get(
        f"/api/v1/strategic-intelligence/recommendations?organization_id={org_a}",
        headers=headers_a,
    )
    assert rec_resp.status_code == 200
    rec_id = rec_resp.json()["recommendations"][0]["id"]
    rec_key = rec_resp.json()["recommendations"][0]["recommendation_key"]

    patch_resp = await client.patch(
        f"/api/v1/strategic-intelligence/recommendations/{rec_id}?organization_id={org_a}",
        headers=headers_a,
        json={"status": "accepted", "review_note": "Confirmed by pricing committee"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["status"] == "accepted"

    # Refresh again and assert accepted triage state persists cleanly
    await client.post(
        "/api/v1/strategic-intelligence/refresh",
        headers=headers_a,
        json={"organization_id": org_a, "country_code": "US", "include_ai_interpretation": False},
    )
    rec_after = await client.get(
        f"/api/v1/strategic-intelligence/recommendations?organization_id={org_a}",
        headers=headers_a,
    )
    matched = next(
        r for r in rec_after.json()["recommendations"] if r["recommendation_key"] == rec_key
    )
    assert matched["status"] == "accepted"
    assert matched["review_note"] == "Confirmed by pricing committee"

    # 7. Generate executive report & test markdown/html/json exports
    rep_resp = await client.post(
        "/api/v1/strategic-intelligence/reports",
        headers=headers_a,
        json={
            "organization_id": org_a,
            "title": "US Microphone Intelligence Brief",
            "report_type": "executive_strategy",
            "country_code": "US",
            "target_currency": "USD",
            "include_ai_interpretation": False,
        },
    )
    assert rep_resp.status_code == 201
    report_id = rep_resp.json()["id"]

    md_exp = await client.get(
        f"/api/v1/strategic-intelligence/reports/{report_id}/export?organization_id={org_a}&format=markdown",
        headers=headers_a,
    )
    assert md_exp.status_code == 200
    assert "US Microphone Intelligence Brief" in md_exp.text

    html_exp = await client.get(
        f"/api/v1/strategic-intelligence/reports/{report_id}/export?organization_id={org_a}&format=html",
        headers=headers_a,
    )
    assert html_exp.status_code == 200
    assert "<html" in html_exp.text.lower()

    json_exp = await client.get(
        f"/api/v1/strategic-intelligence/reports/{report_id}/export?organization_id={org_a}&format=json",
        headers=headers_a,
    )
    assert json_exp.status_code == 200
    assert json_exp.json()["id"] == report_id

    pdf_exp = await client.get(
        f"/api/v1/strategic-intelligence/reports/{report_id}/export?organization_id={org_a}&format=pdf",
        headers=headers_a,
    )
    assert pdf_exp.status_code == 200
    assert pdf_exp.headers["content-type"].startswith("application/pdf")
    assert pdf_exp.content.startswith(b"%PDF-")
    pdf_reader = PdfReader(BytesIO(pdf_exp.content))
    pdf_text = "\n".join((p.extract_text() or "") for p in pdf_reader.pages)
    assert "US Microphone Intelligence Brief" in pdf_text
    _ = StrategicIntelligenceService
    _ = get_settings


@pytest.mark.asyncio
async def test_phase6_organization_isolation_and_rbac(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    tok_a, org_a, _ = await _register_user(client, "owner_a@competex.ai", "Org A")
    tok_b, org_b, user_b = await _register_user(client, "viewer_b@competex.ai", "Org B")
    headers_a = {"Authorization": f"Bearer {tok_a}"}
    headers_b = {"Authorization": f"Bearer {tok_b}"}

    # Org A creates report
    rep_a = await client.post(
        "/api/v1/strategic-intelligence/reports",
        headers=headers_a,
        json={"organization_id": org_a, "title": "Confidential A Brief"},
    )
    assert rep_a.status_code == 201
    rep_a_id = rep_a.json()["id"]

    # Org B user cannot read Org A's overview or report (403/404 isolation)
    cross_overview = await client.get(
        f"/api/v1/strategic-intelligence/overview?organization_id={org_a}",
        headers=headers_b,
    )
    assert cross_overview.status_code == 403

    cross_report = await client.get(
        f"/api/v1/strategic-intelligence/reports/{rep_a_id}?organization_id={org_b}",
        headers=headers_b,
    )
    assert cross_report.status_code == 404

    # Add user_b as VIEWER of Org A -> allowed GET, blocked 403 on write operations
    db_session.add(
        OrganizationMembership(
            organization_id=UUID(org_a),
            user_id=UUID(user_b),
            role=OrganizationRole.VIEWER.value,
        )
    )
    await db_session.commit()

    viewer_get = await client.get(
        f"/api/v1/strategic-intelligence/overview?organization_id={org_a}",
        headers=headers_b,
    )
    assert viewer_get.status_code == 200

    viewer_post = await client.post(
        "/api/v1/strategic-intelligence/refresh",
        headers=headers_b,
        json={"organization_id": org_a},
    )
    assert viewer_post.status_code == 403

    viewer_report = await client.post(
        "/api/v1/strategic-intelligence/reports",
        headers=headers_b,
        json={"organization_id": org_a},
    )
    assert viewer_report.status_code == 403
