"""Tests for HTTP collection client, connector registry, and source connectors."""

import asyncio
import json
from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from app.collectors.base import CollectionMethod, CollectionRequest
from app.collectors.browser.playwright_client import BrowserFetchResult
from app.collectors.http.client import (
    AsyncHttpCollectionClient,
    CollectionCancelledError,
    HttpCollectionError,
)
from app.collectors.registry import SourceRegistry, build_default_registry
from app.collectors.sources.base_source import SourceConfigurationError
from app.collectors.sources.open_food_facts import OpenFoodFactsSource
from app.collectors.sources.permitted_jsonld import PermittedJsonLdSource
from app.core.exceptions import NotFoundError


def test_source_registry_manages_connectors() -> None:
    registry = build_default_registry()
    assert registry.has("open_food_facts")
    assert registry.has("permitted_jsonld")
    assert isinstance(registry.get("open_food_facts"), OpenFoodFactsSource)

    with pytest.raises(NotFoundError):
        registry.get("missing_source")

    custom_registry = SourceRegistry()
    source = OpenFoodFactsSource()
    custom_registry.register(source)
    with pytest.raises(ValueError):
        custom_registry.register(source)


@pytest.mark.asyncio
async def test_http_client_retries_transient_503_and_respects_cancellation() -> None:
    attempts = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts < 2:
            return httpx.Response(503, text="busy")
        return httpx.Response(200, json={"ok": True}, headers={"content-type": "application/json"})

    client = AsyncHttpCollectionClient(
        user_agent="CompeteX-Test/1.0",
        max_concurrency=2,
        max_retries=2,
        min_request_interval_seconds=0.0,
        transport=httpx.MockTransport(handler),
    )

    resp = await client.get("https://example.org/data")
    assert resp.status_code == 200
    assert attempts == 2

    cancel_event = asyncio.Event()
    cancel_event.set()
    with pytest.raises(CollectionCancelledError):
        await client.get("https://example.org/data", cancel_event=cancel_event)


@pytest.mark.asyncio
async def test_http_client_raises_on_404_and_407() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        if "authfail" in str(request.url):
            return httpx.Response(407)
        return httpx.Response(404)

    client = AsyncHttpCollectionClient(
        user_agent="CompeteX-Test/1.0",
        max_retries=1,
        min_request_interval_seconds=0.0,
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(HttpCollectionError) as not_found_exc:
        await client.get("https://example.org/missing")
    assert not_found_exc.value.code == "SOURCE_HTTP_404"
    assert not_found_exc.value.retryable is False

    with pytest.raises(HttpCollectionError) as proxy_exc:
        await client.get("https://example.org/authfail")
    assert proxy_exc.value.code == "PROXY_AUTH_FAILED"


@pytest.mark.asyncio
async def test_open_food_facts_source_discovers_and_extracts_products_and_prices() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "/api/v1/products" in url:
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "code": "3017620422003",
                            "product_name": "Nutella Hazelnut Spread",
                            "brands": "Ferrero",
                            "categories_tags": ["en:breakfasts", "en:chocolate-spreads"],
                            "image_url": "https://images.openfoodfacts.org/nutella.jpg",
                            "quantity": "400 g",
                            "nutriscore_grade": "e",
                        }
                    ]
                },
            )
        if "/api/v1/prices" in url:
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "id": 9001,
                            "product_code": "3017620422003",
                            "price": 3.49,
                            "price_without_discount": 3.99,
                            "price_is_discounted": True,
                            "currency": "EUR",
                            "date": "2026-12-01",
                            "created": "2026-12-01T10:15:00Z",
                            "location": {
                                "osm_brand": "REWE",
                                "osm_name": "REWE Markt",
                                "osm_address_country_code": "DE",
                                "website_url": "https://www.rewe.de",
                            },
                        }
                    ]
                },
            )
        return httpx.Response(404)

    http_client = AsyncHttpCollectionClient(
        user_agent="CompeteX-Test/1.0",
        min_request_interval_seconds=0.0,
        transport=httpx.MockTransport(handler),
    )
    source = OpenFoodFactsSource()
    request = CollectionRequest(
        organization_id=uuid4(),
        job_id=uuid4(),
        country_code="DE",
        currency_code="EUR",
        collection_method=CollectionMethod.API,
        query="Nutella",
        max_items=5,
    )
    result = await source.collect(request, http_client=http_client)

    assert result.items_discovered == 1
    assert len(result.products) == 1
    assert len(result.evidence) == 2

    product = result.products[0]
    assert product.external_id == "3017620422003"
    assert product.brand == "Ferrero"
    assert product.specifications["quantity"] == "400 g"
    assert product.competitor_name == "REWE"
    assert len(product.prices) == 1
    assert product.prices[0].currency_code == "EUR"
    assert product.prices[0].is_discounted is True

    bad_request = CollectionRequest(
        organization_id=uuid4(),
        job_id=uuid4(),
        country_code="FR",
        currency_code="EUR",
        collection_method=CollectionMethod.API,
    )
    with pytest.raises(SourceConfigurationError):
        source.validate_configuration(bad_request)


@pytest.mark.asyncio
async def test_permitted_jsonld_source_supports_browser_extraction() -> None:
    html = json.dumps(
        {
            "@context": "https://schema.org",
            "@type": "Product",
            "name": "Precision Pour-Over Kettle",
            "brand": {"@type": "Brand", "name": "BrewCraft"},
            "sku": "BC-KTL-01",
            "gtin13": "4006381333931",
            "offers": {
                "@type": "Offer",
                "price": "89.90",
                "priceCurrency": "GBP",
                "availability": "https://schema.org/InStock",
                "seller": {"@type": "Organization", "name": "BrewCraft UK"},
            },
        }
    )
    sample_page = f'<html><head><script type="application/ld+json">{html}</script></head></html>'

    mock_browser = AsyncMock()
    mock_browser.fetch_page.return_value = BrowserFetchResult(
        url="https://example.co.uk/kettle",
        final_url="https://example.co.uk/kettle",
        status_code=200,
        html=sample_page,
        captured_at=datetime.now(UTC),
    )

    http_client = AsyncHttpCollectionClient(
        user_agent="CompeteX-Test/1.0",
        min_request_interval_seconds=0.0,
    )
    source = PermittedJsonLdSource()
    request = CollectionRequest(
        organization_id=uuid4(),
        job_id=uuid4(),
        country_code="GB",
        currency_code="GBP",
        collection_method=CollectionMethod.BROWSER,
        target_url="https://example.co.uk/kettle",
        max_items=5,
    )
    result = await source.collect(request, http_client=http_client, browser_client=mock_browser)
    assert len(result.products) == 1
    assert result.products[0].title == "Precision Pour-Over Kettle"
    assert result.products[0].prices[0].currency_code == "GBP"
    assert result.products[0].prices[0].raw_price == "89.90"
