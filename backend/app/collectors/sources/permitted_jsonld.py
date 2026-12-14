"""Permitted public Schema.org JSON-LD webpage connector using HTTPX or Playwright."""

import asyncio
from typing import Any

from app.collectors.base import (
    CollectionMethod,
    CollectionRequest,
    ExtractedPriceCandidate,
    ExtractedProductCandidate,
    RawEvidencePayload,
    SourceCollectionResult,
)
from app.collectors.browser.playwright_client import PlaywrightCollectionClient
from app.collectors.extraction.product_extractor import ProductExtractor
from app.collectors.http.client import AsyncHttpCollectionClient
from app.collectors.sources.base_source import BaseSource, SourceConfigurationError
from app.collectors.validation.product_validator import is_valid_http_url
from app.proxy.config import ProxyEndpoint


class PermittedJsonLdSource(BaseSource):
    """Collects Schema.org Product/Offer JSON-LD from an explicitly permitted target URL."""

    source_key = "permitted_jsonld"
    source_name = "Permitted Structured Webpage (JSON-LD)"
    source_type = "feed"
    base_url = "https://schema.org/Product"
    supported_markets = ("IN", "US", "GB", "DE")
    supported_methods = (CollectionMethod.HTTP, CollectionMethod.BROWSER)
    requires_proxy = False
    permissions_notes = (
        "Executes only against an explicit caller-supplied URL where automated access "
        "is permitted. Extracts Schema.org JSON-LD Product/Offer and OpenGraph tags."
    )

    def __init__(self, product_extractor: ProductExtractor | None = None) -> None:
        self.product_extractor = product_extractor or ProductExtractor()

    def validate_configuration(self, request: CollectionRequest) -> None:
        if request.collection_method not in self.supported_methods:
            raise SourceConfigurationError(
                f"Source '{self.source_key}' requires collection_method 'http' or 'browser'"
            )
        if not is_valid_http_url(request.target_url):
            raise SourceConfigurationError(
                f"Source '{self.source_key}' requires a valid target_url"
            )

    async def discover_products(
        self,
        request: CollectionRequest,
        *,
        http_client: AsyncHttpCollectionClient,
        browser_client: PlaywrightCollectionClient | None = None,
        proxy: ProxyEndpoint | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> tuple[list[dict[str, Any]], list[RawEvidencePayload]]:
        target_url = request.target_url or ""
        if request.collection_method == CollectionMethod.BROWSER:
            if browser_client is None:
                raise SourceConfigurationError("Playwright browser client is not configured")
            rendered = await browser_client.fetch_page(target_url, proxy=proxy)
            html_bytes = rendered.html.encode("utf-8")
            evidence = RawEvidencePayload(
                source_url=rendered.final_url,
                content=html_bytes,
                content_type="text/html; charset=utf-8",
                http_status=rendered.status_code,
                captured_at=rendered.captured_at,
            )
            return [
                {
                    "html": rendered.html,
                    "page_url": rendered.final_url,
                    "captured_at": rendered.captured_at,
                }
            ], [evidence]

        resp = await http_client.get(target_url, proxy=proxy, cancel_event=cancel_event)
        html = resp.content.decode("utf-8", errors="replace")
        evidence = RawEvidencePayload(
            source_url=resp.url,
            content=resp.content,
            content_type=resp.content_type,
            http_status=resp.status_code,
            captured_at=resp.fetched_at,
        )
        return [
            {
                "html": html,
                "page_url": resp.url,
                "captured_at": resp.fetched_at,
            }
        ], [evidence]

    async def extract_product(
        self,
        raw_item: dict[str, Any],
        request: CollectionRequest,
        *,
        http_client: AsyncHttpCollectionClient,
        browser_client: PlaywrightCollectionClient | None = None,
        proxy: ProxyEndpoint | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> ExtractedProductCandidate | None:
        _ = http_client, browser_client, proxy, cancel_event
        candidates = self.product_extractor.extract_from_html(
            raw_item["html"],
            page_url=raw_item["page_url"],
            source_key=self.source_key,
            country_code=request.country_code.upper(),
            collected_at=raw_item["captured_at"],
        )
        return candidates[0] if candidates else None

    async def extract_prices(
        self,
        product: ExtractedProductCandidate,
        request: CollectionRequest,
        *,
        http_client: AsyncHttpCollectionClient,
        proxy: ProxyEndpoint | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> list[ExtractedPriceCandidate]:
        _ = request, http_client, proxy, cancel_event
        return list(product.prices)

    async def collect(
        self,
        request: CollectionRequest,
        *,
        http_client: AsyncHttpCollectionClient,
        browser_client: PlaywrightCollectionClient | None = None,
        proxy: ProxyEndpoint | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> SourceCollectionResult:
        self.validate_configuration(request)
        discovered, evidence = await self.discover_products(
            request,
            http_client=http_client,
            browser_client=browser_client,
            proxy=proxy,
            cancel_event=cancel_event,
        )

        products: list[ExtractedProductCandidate] = []
        for item in discovered:
            extracted = self.product_extractor.extract_from_html(
                item["html"],
                page_url=item["page_url"],
                source_key=self.source_key,
                country_code=request.country_code.upper(),
                collected_at=item["captured_at"],
            )
            products.extend(extracted[: request.max_items])

        return SourceCollectionResult(
            products=products,
            evidence=evidence,
            errors=[],
            items_discovered=len(products),
        )
