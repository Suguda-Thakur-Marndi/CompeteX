"""Unit & contract tests for Phase 8 connectors, Fernet vault, SSRF, governance, and resolution."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from unittest.mock import patch

import httpx
import pytest
from app.collectors.base import ExtractedPriceCandidate, ExtractedProductCandidate
from app.collectors.http.client import AsyncHttpCollectionClient
from app.connectors.adapters import (
    BazaarvoiceMerchantConnector,
    DataForSEOShoppingConnector,
    MerchantFeedConnector,
    SerpApiShoppingConnector,
    TrustpilotLicensedConnector,
    YotpoMerchantConnector,
)
from app.connectors.contracts import (
    ConnectorLifecycleState,
    MatchClassification,
    NormalizedReviewRecord,
    ProvenanceOrigin,
)
from app.connectors.entity_resolution import CrossSourceEntityResolver
from app.connectors.governance import SourceGovernanceEngine
from app.connectors.normalization import UnifiedNormalizationPipeline
from app.connectors.registry import build_unified_connector_registry
from app.connectors.security import (
    SecretVault,
    SSRFBlockedError,
    redact_secrets,
    validate_external_url,
    validate_external_url_sync,
)
from app.core.config import get_settings
from app.models.product import Product


def test_secret_vault_encryption_hint_and_redaction() -> None:
    settings = get_settings()
    vault = SecretVault(settings)
    raw = {"api_key": "serp_secret_value_9988"}
    cipher = vault.encrypt_credentials(raw)
    assert cipher
    assert "serp_secret_value_9988" not in cipher
    assert vault.decrypt_credentials(cipher) == raw
    hint = SecretVault.build_hint(raw)
    assert hint == "api_key:***9988"
    assert (
        redact_secrets("Auth failed for key serp_secret_value_9988", raw.values())
        == "Auth failed for key ***REDACTED***"
    )


def test_ssrf_firewall_blocks_private_loopback_metadata_and_disallowed_domains() -> None:
    blocked_urls = [
        "http://127.0.0.1:8000/secret",
        "http://localhost/admin",
        "http://169.254.169.254/latest/meta-data/",
        "https://10.0.0.5/internal",
        "ftp://example.com/feed.xml",
        "https://user:pass@example.com/feed.xml",
        "https://metadata.google.internal/computeMetadata/v1/",
    ]
    for bad in blocked_urls:
        with pytest.raises(SSRFBlockedError):
            validate_external_url_sync(bad, resolve_dns=False)

    # Disallowed domain when policy whitelist is active
    with pytest.raises(SSRFBlockedError):
        validate_external_url_sync(
            "https://othermerchant.com/products.json",
            allowed_domains=["store.figma.com"],
            resolve_dns=False,
        )

    assert (
        validate_external_url_sync(
            "https://store.figma.com/products.json",
            allowed_domains=["figma.com"],
            resolve_dns=False,
        )
        == "https://store.figma.com/products.json"
    )


@pytest.mark.asyncio
async def test_ssrf_blocks_private_dns_resolution() -> None:
    with (
        patch(
            "app.connectors.security.socket.getaddrinfo",
            return_value=[(2, 1, 6, "", ("127.0.0.1", 443))],
        ),
        pytest.raises(SSRFBlockedError),
    ):
        await validate_external_url("https://rebind.attacker.example/feed.json")


@pytest.mark.asyncio
async def test_registry_lifecycle_and_governance_blocking() -> None:
    settings = get_settings()
    reg = build_unified_connector_registry(settings)
    assert reg.has("open_food_facts")
    assert reg.has("serpapi_shopping")
    assert reg.has("trustpilot_business")
    assert reg.has("frankfurter_v2_fx")

    serp = reg.get("serpapi_shopping")
    # Never mark unverified configuration ACTIVE
    assert (
        reg.resolve_lifecycle_state(
            serp,
            is_configured=True,
            enabled=True,
            permission_granted=True,
            credentials={"api_key": "valid_placeholder"},
            last_health_passed=None,
        )
        == ConnectorLifecycleState.CONFIGURED
    )
    assert (
        reg.resolve_lifecycle_state(
            serp,
            is_configured=True,
            enabled=True,
            permission_granted=True,
            credentials={"api_key": "valid_placeholder"},
            last_health_passed=True,
        )
        == ConnectorLifecycleState.ACTIVE
    )

    gov = SourceGovernanceEngine()
    unpermitted = await gov.evaluate(
        descriptor=serp.descriptor,
        enabled=True,
        permission_granted=False,
        credentials={"api_key": "k"},
        allowed_domains=[],
        allowed_countries=["US"],
        allowed_categories=["search_shopping"],
        target_country="US",
        validate_dns=False,
    )
    assert not unpermitted.allowed
    assert unpermitted.lifecycle_state == ConnectorLifecycleState.PERMISSION_REQUIRED

    bypass_attempt = await gov.evaluate(
        descriptor=serp.descriptor,
        enabled=True,
        permission_granted=True,
        credentials={"api_key": "k"},
        allowed_domains=[],
        allowed_countries=["US"],
        allowed_categories=["search_shopping"],
        settings_payload={"mode": "bypass_captcha"},
        validate_dns=False,
    )
    assert not bypass_attempt.allowed


@pytest.mark.asyncio
async def test_search_shopping_and_review_adapters_respect_contracts_and_redaction() -> None:
    settings = get_settings()

    def _handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "serpapi.com/account.json" in url:
            return httpx.Response(200, json={"plan_name": "Pro", "total_searches_left": 450})
        if "serpapi.com/search.json" in url:
            return httpx.Response(
                200,
                json={
                    "shopping_results": [
                        {
                            "position": 1,
                            "product_id": "s-101",
                            "title": "Demo Desk Lamp",
                            "product_link": "https://merchant-a.example/lamp",
                            "source": "Merchant A",
                            "extracted_price": 49.99,
                            "price": "$49.99",
                            "availability": "in_stock",
                        }
                    ]
                },
            )
        if "api.dataforseo.com" in url:
            return httpx.Response(
                200,
                json={
                    "status_code": 20000,
                    "tasks": [
                        {
                            "result": [
                                {
                                    "items": [
                                        {
                                            "product_id": "df-1",
                                            "title": "Studio Monitor",
                                            "url": "https://merchant-b.example/mon",
                                            "seller": "Merchant B",
                                            "price": {"current": "199.00", "currency": "USD"},
                                        }
                                    ]
                                }
                            ]
                        }
                    ],
                },
            )
        if "api.trustpilot.com/v1/business-units/bu-1/reviews" in url:
            return httpx.Response(403, json={"fault": "Forbidden"})
        if "api.trustpilot.com/v1/business-units/bu-1" in url:
            return httpx.Response(
                200,
                json={
                    "displayName": "Merchant A",
                    "score": {"trustScore": 4.4},
                    "numberOfReviews": {"total": 120},
                },
            )
        if "api.yotpo.com" in url:
            return httpx.Response(
                200,
                json={
                    "response": {
                        "reviews": [
                            {
                                "id": 5001,
                                "score": 5,
                                "title": "Great battery",
                                "content": "Email test@example.com for warranty!",
                                "verified_buyer": True,
                                "created_at": "2026-12-10T10:00:00Z",
                            }
                        ]
                    }
                },
            )
        if "api.bazaarvoice.com" in url:
            return httpx.Response(
                200,
                json={
                    "Results": [
                        {
                            "Id": "bv-99",
                            "ProductId": "p-9",
                            "Rating": 4,
                            "Title": "Solid",
                            "ReviewText": "Works reliably in daily use.",
                            "IsSyndicated": True,
                            "SubmissionTime": "2026-12-11T10:00:00+00:00",
                        }
                    ]
                },
            )
        return httpx.Response(404, json={"detail": "Not mocked"})

    client = AsyncHttpCollectionClient(
        user_agent="CompeteXTest/1.0",
        min_request_interval_seconds=0.0,
        max_retries=0,
        transport=httpx.MockTransport(_handler),
    )

    serp = SerpApiShoppingConnector(settings)
    hc = await serp.test_connection(
        settings_payload={},
        credentials={"api_key": "secret_serp_1234"},
        http_client=client,
    )
    assert hc.healthy and hc.lifecycle_state == ConnectorLifecycleState.ACTIVE
    serp_out = await serp.collect(
        organization_id=str(uuid.uuid4()),
        country_code="US",
        currency_code="USD",
        query="desk lamp",
        target_url=None,
        max_items=5,
        settings_payload={},
        credentials={"api_key": "secret_serp_1234"},
        http_client=client,
    )
    assert len(serp_out.products) == 1
    assert serp_out.products[0].raw_attributes["catalog_completeness"] == "search_snippet_only"
    assert "secret_serp_1234" not in serp_out.evidence[0].source_url

    df = DataForSEOShoppingConnector(settings)
    df_out = await df.collect(
        organization_id=str(uuid.uuid4()),
        country_code="US",
        currency_code="USD",
        query="monitor",
        target_url=None,
        max_items=5,
        settings_payload={},
        credentials={"login": "u", "password": "p"},
        http_client=client,
    )
    assert len(df_out.products) == 1 and df_out.products[0].prices[0].raw_price == Decimal("199.00")

    # Trustpilot falls back honestly to aggregate-only when individual review access returns 403
    tp = TrustpilotLicensedConnector(settings)
    tp_out = await tp.collect(
        organization_id=str(uuid.uuid4()),
        country_code="GB",
        currency_code="GBP",
        query=None,
        target_url=None,
        max_items=10,
        settings_payload={"business_unit_id": "bu-1", "individual_reviews_permitted": True},
        credentials={"api_key": "tp-key"},
        http_client=client,
    )
    assert len(tp_out.reviews) == 1
    assert tp_out.reviews[0].is_aggregate_only is True
    assert tp_out.reviews[0].review_text is None
    assert tp_out.reviews[0].rating == Decimal("4.4")
    assert any("401/403" in w for w in tp_out.warnings)

    yotpo = YotpoMerchantConnector(settings)
    y_out = await yotpo.collect(
        organization_id=str(uuid.uuid4()),
        country_code="US",
        currency_code="USD",
        query=None,
        target_url=None,
        max_items=5,
        settings_payload={"domain_key": "p-1"},
        credentials={"app_key": "yk"},
        http_client=client,
    )
    assert y_out.reviews[0].verified_purchase is True
    assert "[redacted-email]" in (y_out.reviews[0].review_text or "")

    bv = BazaarvoiceMerchantConnector(settings)
    bv_out = await bv.collect(
        organization_id=str(uuid.uuid4()),
        country_code="US",
        currency_code="USD",
        query="p-9",
        target_url=None,
        max_items=5,
        settings_payload={},
        credentials={"passkey": "bvpk"},
        http_client=client,
    )
    assert bv_out.reviews[0].consent_metadata["is_syndicated"] is True


@pytest.mark.asyncio
async def test_merchant_feed_csv_and_xxe_safety() -> None:
    csv_body = (
        "id,title,brand,gtin,price,currency,availability,link\n"
        "SKU1,Organic Coffee,RoastersCo,0123456789012,18.50 USD,USD,in stock,https://shop.example/c1\n"
    )
    xxe_xml = (
        '<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><rss/>'
    )

    def _handler(request: httpx.Request) -> httpx.Response:
        if "xxe.xml" in str(request.url):
            return httpx.Response(200, text=xxe_xml, headers={"content-type": "application/xml"})
        return httpx.Response(200, text=csv_body, headers={"content-type": "text/csv"})

    client = AsyncHttpCollectionClient(
        user_agent="CompeteXTest/1.0",
        min_request_interval_seconds=0.0,
        max_retries=0,
        transport=httpx.MockTransport(_handler),
    )
    feed = MerchantFeedConnector()
    csv_out = await feed.collect(
        organization_id=str(uuid.uuid4()),
        country_code="US",
        currency_code="USD",
        query=None,
        target_url="https://shop.example/products.csv",
        max_items=10,
        settings_payload={"feed_format": "csv"},
        credentials={},
        http_client=client,
    )
    assert len(csv_out.products) == 1
    assert csv_out.products[0].gtin == "0123456789012"
    assert csv_out.products[0].prices[0].raw_price == "18.50"

    with pytest.raises(Exception, match="DOCTYPE/ENTITY"):
        await feed.collect(
            organization_id=str(uuid.uuid4()),
            country_code="US",
            currency_code="USD",
            query=None,
            target_url="https://shop.example/xxe.xml",
            max_items=10,
            settings_payload={},
            credentials={},
            http_client=client,
        )


def test_normalization_preserves_originals_and_entity_resolution_conflicts() -> None:
    norm = UnifiedNormalizationPipeline()
    cand = ExtractedProductCandidate(
        external_id="p1",
        title="  Acme   Pro   Kettle  ",
        product_url="https://shop.example/k1",
        source_key="shopify_public_catalog",
        country_code="us",
        source_url="https://shop.example/products.json",
        collected_at=datetime.now(UTC),
        brand="  Acme ",
        gtin="0123-4567-89012",
        prices=[
            ExtractedPriceCandidate(
                raw_price="99.90",
                raw_original_price="120.00",
                currency_code="usd",
                source_url="https://shop.example/k1",
                observed_at=datetime.now(UTC),
            )
        ],
    )
    out = norm.normalize_product(cand, provenance_origin=ProvenanceOrigin.MERCHANT_SUBMITTED)
    assert out.title == "Acme Pro Kettle"
    assert out.gtin == "0123456789012"
    assert out.raw_attributes["provenance_origin"] == "merchant_submitted"
    assert out.raw_attributes["_phase8_original"]["raw_title"] == "  Acme   Pro   Kettle  "

    rev_blocked = norm.normalize_review(
        NormalizedReviewRecord(
            external_review_id="r1",
            product_external_id="p1",
            product_title="Kettle",
            rating=Decimal("4.0"),
            review_text="Should be stripped",
            text_access_permitted=False,
        )
    )
    assert rev_blocked.review_text is None

    # Entity resolution never auto-merges merely similar titles and catches GTIN conflicts
    resolver = CrossSourceEntityResolver()
    org_id = uuid.uuid4()
    s1, s2 = uuid.uuid4(), uuid.uuid4()
    p_base = Product(
        id=uuid.uuid4(),
        organization_id=org_id,
        source_id=s1,
        external_id="a",
        title="Acme Espresso Machine Black",
        brand="Acme",
        gtin="1234567890123",
        sku="ACM-10",
        product_url="https://s1.example/p",
        source_url="https://s1.example/p",
        collected_at=datetime.now(UTC),
        specifications={"voltage": "120V"},
    )
    p_same_gtin = Product(
        id=uuid.uuid4(),
        organization_id=org_id,
        source_id=s2,
        external_id="b",
        title="Espresso Maker Acme",
        brand="Acme",
        gtin="1234567890123",
        product_url="https://s2.example/p",
        source_url="https://s2.example/p",
        collected_at=datetime.now(UTC),
        specifications={"voltage": "230V"},
    )
    p_conflict_gtin = Product(
        id=uuid.uuid4(),
        organization_id=org_id,
        source_id=s2,
        external_id="c",
        title="Acme Espresso Machine Black",
        brand="Acme",
        gtin="9999999999999",
        product_url="https://s2.example/c",
        source_url="https://s2.example/c",
        collected_at=datetime.now(UTC),
    )
    p_title_only = Product(
        id=uuid.uuid4(),
        organization_id=org_id,
        source_id=s2,
        external_id="d",
        title="Acme Espresso Machine Black Pro",
        brand=None,
        gtin=None,
        product_url="https://s2.example/d",
        source_url="https://s2.example/d",
        collected_at=datetime.now(UTC),
    )

    m_gtin = resolver.evaluate_pair(p_base, p_same_gtin)
    assert m_gtin.classification == MatchClassification.EXACT_MATCH
    assert any("voltage" in c for c in m_gtin.conflicts)

    m_conf = resolver.evaluate_pair(p_base, p_conflict_gtin)
    assert m_conf.classification == MatchClassification.REJECTED

    m_title = resolver.evaluate_pair(p_base, p_title_only)
    assert m_title.classification == MatchClassification.POSSIBLE_MATCH
    assert m_title.evidence_summary["auto_merge_blocked"] is True
