"""Official Shopify Storefront Public /products.json catalog connector."""

from __future__ import annotations

import asyncio
import json
from typing import Any
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from app.collectors.base import (
    CollectionMethod,
    CollectionRequest,
    ExtractedPriceCandidate,
    ExtractedProductCandidate,
    ExtractedVariantCandidate,
    RawEvidencePayload,
    SourceCollectionResult,
)
from app.collectors.browser.playwright_client import PlaywrightCollectionClient
from app.collectors.http.client import AsyncHttpCollectionClient
from app.collectors.sources.base_source import BaseSource, SourceConfigurationError
from app.collectors.validation.product_validator import is_valid_http_url
from app.proxy.config import ProxyEndpoint


class ShopifyPublicCatalogSource(BaseSource):
    """Collects public catalog products & variants from permitted Shopify `/products.json` URLs.

    Works on explicit caller-supplied merchant storefront URLs publishing Shopify's standard
    public `/products.json` catalog representation across any retail category.
    """

    source_key = "shopify_public_catalog"
    source_name = "Shopify Public Storefront Catalog (/products.json)"
    source_type = "api"
    base_url = "https://shopify.dev/docs/api/ajax/reference/product"
    supported_markets = ("IN", "US", "GB", "DE")
    supported_methods = (CollectionMethod.API, CollectionMethod.HTTP)
    requires_proxy = False
    permissions_notes = (
        "Executes strictly on explicit caller-supplied Shopify storefront URLs exposing "
        "public /products.json endpoints. Extracts product catalog, variants, prices, and "
        "compare-at discounts cleanly without bypassing access controls. Reviews are not included "
        "in Shopify /products.json."
    )

    def validate_configuration(self, request: CollectionRequest) -> None:
        if request.collection_method not in self.supported_methods:
            raise SourceConfigurationError(
                f"Source '{self.source_key}' requires collection_method 'api' or 'http'"
            )
        if not is_valid_http_url(request.target_url):
            raise SourceConfigurationError(
                f"Source '{self.source_key}' requires a permitted storefront target_url"
            )

    @staticmethod
    def resolve_catalog_url(target_url: str, *, max_items: int) -> str:
        parsed = urlparse(target_url.strip())
        path = parsed.path or ""
        if path.endswith(".json"):
            return target_url.strip()
        base = f"{parsed.scheme}://{parsed.netloc}{path.rstrip('/')}"
        return f"{base}/products.json?limit={min(50, max(1, max_items))}"

    async def discover_products(
        self,
        request: CollectionRequest,
        *,
        http_client: AsyncHttpCollectionClient,
        browser_client: PlaywrightCollectionClient | None = None,
        proxy: ProxyEndpoint | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> tuple[list[dict[str, Any]], list[RawEvidencePayload]]:
        _ = browser_client
        catalog_url = self.resolve_catalog_url(
            request.target_url or "", max_items=request.max_items
        )
        resp = await http_client.get(catalog_url, proxy=proxy, cancel_event=cancel_event)
        evidence = RawEvidencePayload(
            source_url=resp.url,
            content=resp.content,
            content_type=resp.content_type,
            http_status=resp.status_code,
            captured_at=resp.fetched_at,
        )
        payload = json.loads(resp.content.decode("utf-8"))
        raw_products = list(payload.get("products", []))

        query = (request.query or "").strip().lower()
        if query:
            raw_products = [
                p
                for p in raw_products
                if query in str(p.get("title") or "").lower()
                or query in str(p.get("vendor") or "").lower()
                or query in str(p.get("product_type") or "").lower()
            ]

        parsed_host = urlparse(resp.url).netloc.lower() or None
        store_base = f"{urlparse(resp.url).scheme}://{parsed_host}" if parsed_host else ""
        enriched: list[dict[str, Any]] = []
        for item in raw_products[: request.max_items]:
            if isinstance(item, dict):
                enriched.append(
                    {
                        **item,
                        "_catalog_url": resp.url,
                        "_store_base": store_base,
                        "_store_domain": parsed_host,
                        "_captured_at": resp.fetched_at,
                    }
                )
        return enriched, [evidence]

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
        title = _clean(raw_item.get("title"))
        raw_id = raw_item.get("id")
        if not title or raw_id is None:
            return None

        handle = _clean(raw_item.get("handle"))
        store_base = str(raw_item.get("_store_base") or "")
        product_url = (
            f"{store_base}/products/{handle}"
            if handle and store_base
            else str(raw_item.get("_catalog_url") or request.target_url)
        )
        raw_body = _clean(raw_item.get("body_html"))
        description = (
            BeautifulSoup(raw_body, "html.parser").get_text(" ", strip=True) if raw_body else None
        )

        variants_raw = [v for v in (raw_item.get("variants") or []) if isinstance(v, dict)]
        variants: list[ExtractedVariantCandidate] = []
        primary_sku: str | None = None
        any_available = False

        for v in variants_raw:
            v_sku = _clean(v.get("sku"))
            if not primary_sku and v_sku:
                primary_sku = v_sku
            v_avail = v.get("available")
            if v_avail is True:
                any_available = True
            variants.append(
                ExtractedVariantCandidate(
                    title=_clean(v.get("title")) or "Default Title",
                    sku=v_sku,
                    gtin=_clean(v.get("barcode")),
                    attributes={
                        k: v[k]
                        for k in (
                            "option1",
                            "option2",
                            "option3",
                            "grams",
                            "price",
                            "compare_at_price",
                        )
                        if v.get(k) is not None
                    },
                    availability="in_stock"
                    if v_avail
                    else ("out_of_stock" if v_avail is False else None),
                    variant_url=product_url,
                )
            )

        options = raw_item.get("options") or []
        tags = raw_item.get("tags") or []
        specs: dict[str, Any] = {}
        if options and isinstance(options, list):
            for opt in options:
                if isinstance(opt, dict) and opt.get("name") and opt.get("values"):
                    specs[str(opt["name"])] = opt["values"]
        if tags:
            specs["tags"] = tags

        images = [
            str(img.get("src"))
            for img in (raw_item.get("images") or [])
            if isinstance(img, dict) and img.get("src")
        ]
        vendor = _clean(raw_item.get("vendor"))
        domain = _clean(raw_item.get("_store_domain"))

        candidate = ExtractedProductCandidate(
            external_id=str(raw_id),
            title=title,
            product_url=product_url,
            source_key=self.source_key,
            country_code=request.country_code.upper(),
            source_url=str(raw_item.get("_catalog_url") or product_url),
            collected_at=raw_item.get("_captured_at"),
            brand=vendor,
            description=description,
            image_urls=images,
            category=_clean(raw_item.get("product_type")),
            sku=primary_sku,
            variants=variants,
            specifications=specs,
            availability="in_stock"
            if any_available
            else ("out_of_stock" if variants_raw else None),
            competitor_name=vendor or domain,
            competitor_domain=domain,
            raw_attributes={
                "shopify_product": {k: v for k, v in raw_item.items() if not str(k).startswith("_")}
            },
        )
        candidate.prices = await self.extract_prices(candidate, request, http_client=http_client)
        return candidate

    async def extract_prices(
        self,
        product: ExtractedProductCandidate,
        request: CollectionRequest,
        *,
        http_client: AsyncHttpCollectionClient,
        proxy: ProxyEndpoint | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> list[ExtractedPriceCandidate]:
        _ = http_client, proxy, cancel_event
        sp = (product.raw_attributes or {}).get("shopify_product") or {}
        variants = [v for v in (sp.get("variants") or []) if isinstance(v, dict)]
        if not variants:
            return []

        selected = next((v for v in variants if v.get("available")), variants[0])
        raw_price = selected.get("price")
        if raw_price is None:
            return []

        raw_compare = selected.get("compare_at_price")
        is_disc = False
        if raw_compare is not None:
            try:
                is_disc = float(raw_compare) > float(raw_price)
            except (TypeError, ValueError):
                raw_compare = None
        if not is_disc:
            raw_compare = None

        return [
            ExtractedPriceCandidate(
                raw_price=raw_price,
                raw_original_price=raw_compare,
                currency_code=request.currency_code.upper(),
                country_code=request.country_code.upper(),
                is_discounted=is_disc,
                availability="in_stock" if selected.get("available") else "out_of_stock",
                source_url=product.product_url,
                observed_at=product.collected_at,
                competitor_name=product.competitor_name,
                competitor_domain=product.competitor_domain,
            )
        ]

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
        for raw_item in discovered:
            if cancel_event is not None and cancel_event.is_set():
                break
            cand = await self.extract_product(raw_item, request, http_client=http_client)
            if cand is not None:
                products.append(cand)

        return SourceCollectionResult(
            products=products,
            evidence=evidence,
            errors=[],
            items_discovered=len(discovered),
        )


def _clean(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None
