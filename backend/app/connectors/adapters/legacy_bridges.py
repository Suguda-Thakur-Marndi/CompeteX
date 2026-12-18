"""Phase 8 adapters reusing Phase 2 collectors and Phase 6.1 Frankfurter v2 client."""

from __future__ import annotations

import asyncio
import csv
import io
import logging
import time
import uuid
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

from app.analytics.fx_provider import FrankfurterExchangeRateProvider
from app.collectors.base import (
    CollectionMethod,
    CollectionRequest,
    ExtractedPriceCandidate,
    ExtractedProductCandidate,
    RawEvidencePayload,
)
from app.collectors.http.client import AsyncHttpCollectionClient, HttpCollectionError
from app.collectors.sources.merchant_product_feed import (
    MerchantProductFeedSource,
    _split_price_currency,
)
from app.collectors.sources.open_food_facts import (
    OPENFOODFACTS_API_VERSION,
    OPENFOODFACTS_LICENSES,
    OpenFoodFactsRatePolicy,
    OpenFoodFactsSource,
    get_default_openfoodfacts_policy,
)
from app.collectors.sources.permitted_jsonld import PermittedJsonLdSource
from app.collectors.sources.shopify_catalog import ShopifyPublicCatalogSource
from app.collectors.validation.product_validator import is_valid_http_url
from app.connectors.contracts import (
    ConnectorAdapter,
    ConnectorCategory,
    ConnectorCollectOutput,
    ConnectorDescriptor,
    ConnectorHealthResult,
    ConnectorLifecycleState,
    ProvenanceOrigin,
)
from app.connectors.security import extract_source_http_status, redact_secrets
from app.core.config import Settings
from app.proxy.config import ProxyEndpoint

logger = logging.getLogger(__name__)

DEFAULT_COUNTRY_GEO_METADATA: dict[str, dict[str, Any]] = {
    "IN": {
        "country_name": "India",
        "primary_currency": "INR",
        "supported_languages": ["en", "hi"],
        "timezone": "Asia/Kolkata",
    },
    "US": {
        "country_name": "United States",
        "primary_currency": "USD",
        "supported_languages": ["en"],
        "timezone": "America/New_York",
    },
    "GB": {
        "country_name": "United Kingdom",
        "primary_currency": "GBP",
        "supported_languages": ["en"],
        "timezone": "Europe/London",
    },
    "DE": {
        "country_name": "Germany",
        "primary_currency": "EUR",
        "supported_languages": ["de", "en"],
        "timezone": "Europe/Berlin",
    },
}


class OpenFoodFactsConnector(ConnectorAdapter):
    """Bridges Phase 2 OpenFoodFactsSource (v3.6) with food-domain scoping and RPM controls."""

    descriptor = ConnectorDescriptor(
        connector_key="open_food_facts",
        provider_name="Open Food Facts",
        name="Open Food Facts v3.6 (Food & Grocery Catalog)",
        category=ConnectorCategory.PRODUCT_CATALOG,
        base_url="https://world.openfoodfacts.org",
        documentation_url="https://openfoodfacts.github.io/openfoodfacts-server/api/",
        supported_countries=("IN", "US", "GB", "DE"),
        supported_data_categories=("products", "prices", "availability"),
        auth_requirements=(),
        permission_requirements=(
            "Requires configured contact email for User-Agent 'CompeteXAI/1.0 (email)'. "
            "Food & grocery domain only (not a general e-commerce catalog). Rate limited: "
            "15 product reads/min, 10 search requests/min."
        ),
        rate_limit_rpm=10,
        available_fields=(
            "barcode",
            "product_name",
            "brands",
            "categories",
            "image_urls",
            "nutriscore_grade",
            "open_prices_observations",
        ),
        default_freshness_sla_hours=48,
        legacy_source_key="open_food_facts",
        domain_restrictions="Food, beverage, and consumer packaged grocery items only.",
        license_notes=(
            f"ODbL-1.0 ({OPENFOODFACTS_LICENSES['database']}), "
            f"DbCL-1.0 ({OPENFOODFACTS_LICENSES['contents']}), "
            f"Images CC-BY-SA. API {OPENFOODFACTS_API_VERSION}."
        ),
    )

    def __init__(self, settings: Settings, policy: OpenFoodFactsRatePolicy | None = None) -> None:
        self._settings = settings
        self._rate_policy = policy or get_default_openfoodfacts_policy()

    def _build_source(self, settings_payload: dict[str, Any]) -> OpenFoodFactsSource:
        contact_email = (
            str(
                settings_payload.get("contact_email")
                or self._settings.openfoodfacts_contact_email
                or ""
            ).strip()
            or None
        )
        env = (
            str(settings_payload.get("environment") or self._settings.openfoodfacts_environment)
            .strip()
            .lower()
        )
        mode: str = "production" if env == "production" else "staging"
        return OpenFoodFactsSource(
            environment=mode,  # type: ignore[arg-type]
            contact_email=contact_email,
            app_name=self._settings.openfoodfacts_app_name,
            production_base_url=self._settings.openfoodfacts_production_base_url,
            staging_base_url=self._settings.openfoodfacts_staging_base_url,
            prices_base_url=self._settings.openfoodfacts_prices_base_url,
            staging_username=self._settings.openfoodfacts_staging_username,
            staging_password=self._settings.openfoodfacts_staging_password,
            require_contact_email=(self._settings.environment != "test"),
            timeout_seconds=self._settings.openfoodfacts_timeout_seconds,
            max_retries=self._settings.openfoodfacts_max_retries,
            rate_policy=self._rate_policy,
        )

    async def test_connection(
        self,
        *,
        settings_payload: dict[str, Any],
        credentials: dict[str, str],
        http_client: AsyncHttpCollectionClient,
    ) -> ConnectorHealthResult:
        _ = credentials
        source = self._build_source(settings_payload)
        if self._settings.environment != "test" and not source.contact_email:
            return ConnectorHealthResult(
                lifecycle_state=ConnectorLifecycleState.AUTHENTICATION_REQUIRED,
                healthy=False,
                message=(
                    "Configure contact_email in settings or OPENFOODFACTS_CONTACT_EMAIL "
                    "to comply with Open Food Facts API User-Agent policy."
                ),
            )
        probe_barcode = str(settings_payload.get("test_barcode") or "3017620422003").strip()
        url = f"{source.product_api_base_url}/api/v3/product/{probe_barcode}"
        headers = {"User-Agent": source.build_user_agent() or self._settings.openfoodfacts_app_name}
        t0 = time.perf_counter()
        try:
            resp = await http_client.get(
                url,
                headers=headers,
                params={"fields": "code,product_name,brands"},
                auth=source.staging_auth,
                rate_limiter=self._rate_policy.read_limiter,
                rate_limit_key=f"off:health:{source.environment}",
                circuit_breaker=self._rate_policy.circuit_breaker,
                circuit_breaker_key=f"off:{source.environment}",
                allowed_status_codes=(404,),
            )
        except HttpCollectionError as exc:
            upstream = extract_source_http_status(exc)
            state = (
                ConnectorLifecycleState.RATE_LIMITED
                if upstream == 429
                else ConnectorLifecycleState.ERROR
            )
            return ConnectorHealthResult(
                lifecycle_state=state,
                healthy=False,
                http_status=upstream,
                message=exc.message,
            )
        latency = int((time.perf_counter() - t0) * 1000)
        return ConnectorHealthResult(
            lifecycle_state=ConnectorLifecycleState.ACTIVE,
            healthy=True,
            latency_ms=latency,
            http_status=resp.status_code,
            message=(
                f"Open Food Facts {source.environment} API v{OPENFOODFACTS_API_VERSION} reachable."
            ),
            details={"environment": source.environment, "base_url": source.product_api_base_url},
        )

    async def collect(
        self,
        *,
        organization_id: str,
        country_code: str,
        currency_code: str,
        query: str | None,
        target_url: str | None,
        max_items: int,
        settings_payload: dict[str, Any],
        credentials: dict[str, str],
        http_client: AsyncHttpCollectionClient,
        proxy: ProxyEndpoint | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> ConnectorCollectOutput:
        _ = credentials
        source = self._build_source(settings_payload)
        req = CollectionRequest(
            organization_id=uuid.UUID(organization_id),
            job_id=uuid.uuid4(),
            country_code=country_code,
            currency_code=currency_code,
            collection_method=CollectionMethod.API,
            query=query,
            target_url=target_url,
            max_items=min(max_items, 50),
        )
        source.validate_configuration(req)
        result = await source.collect(
            req,
            http_client=http_client,
            proxy=proxy,
            cancel_event=cancel_event,
        )
        return ConnectorCollectOutput(
            products=result.products,
            evidence=result.evidence,
            warnings=[e.message for e in result.errors],
            provider_metadata={
                "environment": source.environment,
                "api_version": OPENFOODFACTS_API_VERSION,
            },
            provenance_origin=ProvenanceOrigin.PROVIDER_SUPPLIED,
        )


class ShopifyCatalogConnector(ConnectorAdapter):
    """Bridges Phase 2 ShopifyPublicCatalogSource (/products.json) across permitted storefronts."""

    descriptor = ConnectorDescriptor(
        connector_key="shopify_public_catalog",
        provider_name="Shopify Storefront",
        name="Shopify Public Storefront (/products.json)",
        category=ConnectorCategory.PRODUCT_CATALOG,
        base_url="https://shopify.dev/docs/api/ajax/reference/product",
        documentation_url="https://shopify.dev/docs/api/ajax/reference/product",
        supported_countries=("IN", "US", "GB", "DE"),
        supported_data_categories=("products", "prices", "availability", "variants"),
        auth_requirements=(),
        permission_requirements=(
            "Requires explicit caller-supplied storefront domain permitted under Source Policy. "
            "Public /products.json catalogs only; no customer reviews included."
        ),
        rate_limit_rpm=30,
        available_fields=(
            "title",
            "brand",
            "sku",
            "variants",
            "price",
            "compare_at_price",
            "availability",
            "image_urls",
        ),
        default_freshness_sla_hours=24,
        requires_target_url=True,
        legacy_source_key="shopify_public_catalog",
        domain_restrictions="Permitted public Shopify storefronts exposing /products.json.",
    )

    def __init__(self) -> None:
        self._source = ShopifyPublicCatalogSource()

    async def test_connection(
        self,
        *,
        settings_payload: dict[str, Any],
        credentials: dict[str, str],
        http_client: AsyncHttpCollectionClient,
    ) -> ConnectorHealthResult:
        _ = credentials
        target_url = str(settings_payload.get("target_url") or "").strip()
        if not is_valid_http_url(target_url):
            return ConnectorHealthResult(
                lifecycle_state=ConnectorLifecycleState.CONFIGURED,
                healthy=False,
                message=(
                    "Provide a valid storefront target_url before verifying Shopify /products.json."
                ),
            )
        probe_url = self._source.resolve_catalog_url(target_url, max_items=1)
        t0 = time.perf_counter()
        try:
            resp = await http_client.get(probe_url)
        except HttpCollectionError as exc:
            upstream = extract_source_http_status(exc)
            state = (
                ConnectorLifecycleState.RATE_LIMITED
                if upstream == 429
                else ConnectorLifecycleState.ERROR
            )
            return ConnectorHealthResult(
                lifecycle_state=state,
                healthy=False,
                http_status=upstream,
                message=exc.message,
            )
        latency = int((time.perf_counter() - t0) * 1000)
        return ConnectorHealthResult(
            lifecycle_state=ConnectorLifecycleState.ACTIVE,
            healthy=True,
            latency_ms=latency,
            http_status=resp.status_code,
            message=f"Verified Shopify public /products.json endpoint ({probe_url}).",
        )

    async def collect(
        self,
        *,
        organization_id: str,
        country_code: str,
        currency_code: str,
        query: str | None,
        target_url: str | None,
        max_items: int,
        settings_payload: dict[str, Any],
        credentials: dict[str, str],
        http_client: AsyncHttpCollectionClient,
        proxy: ProxyEndpoint | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> ConnectorCollectOutput:
        _ = credentials
        effective_url = target_url or str(settings_payload.get("target_url") or "").strip() or None
        req = CollectionRequest(
            organization_id=uuid.UUID(organization_id),
            job_id=uuid.uuid4(),
            country_code=country_code,
            currency_code=currency_code,
            collection_method=CollectionMethod.API,
            query=query,
            target_url=effective_url,
            max_items=max_items,
        )
        self._source.validate_configuration(req)
        result = await self._source.collect(
            req,
            http_client=http_client,
            proxy=proxy,
            cancel_event=cancel_event,
        )
        return ConnectorCollectOutput(
            products=result.products,
            evidence=result.evidence,
            warnings=[e.message for e in result.errors],
            provenance_origin=ProvenanceOrigin.MERCHANT_SUBMITTED,
        )


class MerchantFeedConnector(ConnectorAdapter):
    """Unified Merchant Product Feed connector (XML, RSS/Atom, JSON DataFeed, CSV)."""

    descriptor = ConnectorDescriptor(
        connector_key="merchant_product_feed",
        provider_name="Merchant Feeds",
        name="Merchant Product Feed (XML / RSS / Atom / JSON / CSV)",
        category=ConnectorCategory.MERCHANT_FEED,
        base_url="https://support.google.com/merchants/answer/7052112",
        documentation_url="https://support.google.com/merchants/answer/7052112",
        supported_countries=("IN", "US", "GB", "DE"),
        supported_data_categories=("products", "prices", "availability"),
        auth_requirements=(),
        permission_requirements=(
            "Requires explicit caller-supplied merchant feed URL approved by Source Policy. "
            "Blocks XML entity expansion and internal network targets."
        ),
        rate_limit_rpm=30,
        available_fields=(
            "id",
            "title",
            "brand",
            "gtin",
            "price",
            "currency",
            "availability",
            "link",
        ),
        default_freshness_sla_hours=24,
        requires_target_url=True,
        legacy_source_key="merchant_product_feed",
    )

    def __init__(self, *, max_feed_bytes: int = 5 * 1024 * 1024) -> None:
        self._legacy = MerchantProductFeedSource()
        self._max_feed_bytes = max_feed_bytes

    async def test_connection(
        self,
        *,
        settings_payload: dict[str, Any],
        credentials: dict[str, str],
        http_client: AsyncHttpCollectionClient,
    ) -> ConnectorHealthResult:
        _ = credentials
        target_url = str(settings_payload.get("target_url") or "").strip()
        if not is_valid_http_url(target_url):
            return ConnectorHealthResult(
                lifecycle_state=ConnectorLifecycleState.CONFIGURED,
                healthy=False,
                message="Provide a valid http/https feed target_url before verifying the feed.",
            )
        t0 = time.perf_counter()
        try:
            resp = await http_client.get(target_url)
        except HttpCollectionError as exc:
            return ConnectorHealthResult(
                lifecycle_state=ConnectorLifecycleState.ERROR,
                healthy=False,
                http_status=exc.status_code,
                message=exc.message,
            )
        latency = int((time.perf_counter() - t0) * 1000)
        if len(resp.content) > self._max_feed_bytes:
            return ConnectorHealthResult(
                lifecycle_state=ConnectorLifecycleState.ERROR,
                healthy=False,
                latency_ms=latency,
                http_status=resp.status_code,
                message=f"Feed payload exceeds safe byte limit ({self._max_feed_bytes} bytes).",
            )
        return ConnectorHealthResult(
            lifecycle_state=ConnectorLifecycleState.ACTIVE,
            healthy=True,
            latency_ms=latency,
            http_status=resp.status_code,
            message=f"Merchant feed endpoint reachable ({len(resp.content)} bytes).",
        )

    async def collect(
        self,
        *,
        organization_id: str,
        country_code: str,
        currency_code: str,
        query: str | None,
        target_url: str | None,
        max_items: int,
        settings_payload: dict[str, Any],
        credentials: dict[str, str],
        http_client: AsyncHttpCollectionClient,
        proxy: ProxyEndpoint | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> ConnectorCollectOutput:
        _ = credentials
        effective_url = target_url or str(settings_payload.get("target_url") or "").strip()
        req = CollectionRequest(
            organization_id=uuid.UUID(organization_id),
            job_id=uuid.uuid4(),
            country_code=country_code,
            currency_code=currency_code,
            collection_method=CollectionMethod.HTTP,
            query=query,
            target_url=effective_url,
            max_items=max_items,
        )
        self._legacy.validate_configuration(req)
        resp = await http_client.get(effective_url, proxy=proxy, cancel_event=cancel_event)
        if len(resp.content) > self._max_feed_bytes:
            raise HttpCollectionError(
                f"Feed payload exceeds maximum safe limit ({self._max_feed_bytes} bytes)",
                code="FEED_TOO_LARGE",
                status_code=422,
                target_url=effective_url,
            )
        raw_text = resp.content.decode("utf-8", errors="replace").lstrip("\ufeff").strip()
        if "<!doctype" in raw_text[:2000].lower() or "<!entity" in raw_text[:2000].lower():
            raise HttpCollectionError(
                "Unsafe XML DOCTYPE/ENTITY declarations rejected",
                code="UNSAFE_FEED_XML",
                status_code=422,
                target_url=effective_url,
            )

        evidence = RawEvidencePayload(
            source_url=resp.url,
            content=resp.content,
            content_type=resp.content_type,
            http_status=resp.status_code,
            captured_at=resp.fetched_at,
        )
        feed_format = str(settings_payload.get("feed_format") or "").strip().lower()
        is_csv = (
            feed_format == "csv"
            or resp.content_type.startswith("text/csv")
            or (
                not raw_text.startswith("{")
                and not raw_text.startswith("[")
                and not raw_text.startswith("<")
            )
        )
        if is_csv:
            products = self._parse_csv_products(
                raw_text,
                feed_url=resp.url,
                captured_at=resp.fetched_at,
                country_code=country_code,
                default_currency=currency_code,
                query=query,
                max_items=max_items,
            )
            return ConnectorCollectOutput(
                products=products,
                evidence=[evidence],
                provenance_origin=ProvenanceOrigin.MERCHANT_SUBMITTED,
            )

        # Reuse legacy XML/RSS/Atom/JSON DataFeed parser cleanly.
        domain = urlparse(resp.url).netloc.lower() or None
        if raw_text.startswith("{") or raw_text.startswith("["):
            raw_items = self._legacy._parse_json_feed(
                raw_text, feed_url=resp.url, feed_domain=domain, captured_at=resp.fetched_at
            )
        else:
            raw_items = self._legacy._parse_xml_feed(
                raw_text, feed_url=resp.url, feed_domain=domain, captured_at=resp.fetched_at
            )
        if query:
            ql = query.strip().lower()
            raw_items = [
                it
                for it in raw_items
                if ql in str(it.get("title") or "").lower()
                or ql in str(it.get("brand") or "").lower()
            ]
        products: list[ExtractedProductCandidate] = []
        for item in raw_items[:max_items]:
            cand = await self._legacy.extract_product(item, req, http_client=http_client)
            if cand is not None:
                products.append(cand)
        return ConnectorCollectOutput(
            products=products,
            evidence=[evidence],
            provenance_origin=ProvenanceOrigin.MERCHANT_SUBMITTED,
        )

    def _parse_csv_products(
        self,
        raw_text: str,
        *,
        feed_url: str,
        captured_at: datetime,
        country_code: str,
        default_currency: str,
        query: str | None,
        max_items: int,
    ) -> list[ExtractedProductCandidate]:
        reader = csv.DictReader(io.StringIO(raw_text))
        domain = urlparse(feed_url).netloc.lower() or None
        out: list[ExtractedProductCandidate] = []
        ql = (query or "").strip().lower()
        for idx, row in enumerate(reader):
            if len(out) >= max_items:
                break
            norm_row = {
                str(k).strip().lower(): (str(v).strip() if v is not None else "")
                for k, v in row.items()
                if k
            }
            title = norm_row.get("title") or norm_row.get("product_title") or norm_row.get("name")
            if not title:
                continue
            if ql and ql not in title.lower() and ql not in norm_row.get("brand", "").lower():
                continue
            link = (
                norm_row.get("link")
                or norm_row.get("url")
                or norm_row.get("product_url")
                or feed_url
            )
            if not is_valid_http_url(link):
                link = feed_url
            ext_id = (
                norm_row.get("id")
                or norm_row.get("sku")
                or norm_row.get("gtin")
                or f"csv-{idx + 1}"
            )
            price_num, price_curr = _split_price_currency(
                norm_row.get("price") or norm_row.get("sale_price")
            )
            curr = norm_row.get("currency") or price_curr or default_currency
            prices: list[ExtractedPriceCandidate] = []
            if price_num is not None:
                orig_num, _ = _split_price_currency(
                    norm_row.get("regular_price") or norm_row.get("compare_at_price")
                )
                prices.append(
                    ExtractedPriceCandidate(
                        raw_price=price_num,
                        raw_original_price=orig_num,
                        currency_code=curr,
                        country_code=country_code.upper(),
                        is_discounted=orig_num is not None and orig_num != price_num,
                        availability=norm_row.get("availability") or None,
                        source_url=link,
                        observed_at=captured_at,
                        competitor_name=norm_row.get("brand") or domain,
                        competitor_domain=domain,
                    )
                )
            img = norm_row.get("image_link") or norm_row.get("image_url")
            out.append(
                ExtractedProductCandidate(
                    external_id=ext_id,
                    title=title,
                    product_url=link,
                    source_key=self.descriptor.connector_key,
                    country_code=country_code.upper(),
                    source_url=feed_url,
                    collected_at=captured_at,
                    brand=norm_row.get("brand") or None,
                    description=norm_row.get("description") or None,
                    image_urls=[img] if img and is_valid_http_url(img) else [],
                    category=norm_row.get("product_type") or norm_row.get("category") or None,
                    sku=norm_row.get("sku") or None,
                    gtin=norm_row.get("gtin") or norm_row.get("ean") or norm_row.get("upc") or None,
                    availability=norm_row.get("availability") or None,
                    prices=prices,
                    competitor_name=norm_row.get("brand") or domain,
                    competitor_domain=domain,
                    raw_attributes={"csv_row": norm_row},
                )
            )
        return out


class PermittedJsonLdConnector(ConnectorAdapter):
    """Bridges Phase 2 PermittedJsonLdSource for authorized structured Schema.org URLs."""

    descriptor = ConnectorDescriptor(
        connector_key="permitted_jsonld",
        provider_name="Schema.org JSON-LD",
        name="Permitted Structured Webpage (Schema.org JSON-LD)",
        category=ConnectorCategory.PRODUCT_CATALOG,
        base_url="https://schema.org/Product",
        documentation_url="https://schema.org/Product",
        supported_countries=("IN", "US", "GB", "DE"),
        supported_data_categories=("products", "prices", "availability", "reviews"),
        auth_requirements=(),
        permission_requirements=(
            "Executes only against explicitly permitted caller-supplied URLs without bypassing "
            "paywalls, authentication, or CAPTCHA."
        ),
        rate_limit_rpm=20,
        available_fields=(
            "title",
            "brand",
            "sku",
            "gtin",
            "price",
            "availability",
            "aggregateRating",
        ),
        default_freshness_sla_hours=24,
        requires_target_url=True,
        supports_reviews=True,
        legacy_source_key="permitted_jsonld",
    )

    def __init__(self) -> None:
        self._source = PermittedJsonLdSource()

    async def test_connection(
        self,
        *,
        settings_payload: dict[str, Any],
        credentials: dict[str, str],
        http_client: AsyncHttpCollectionClient,
    ) -> ConnectorHealthResult:
        _ = credentials
        target_url = str(settings_payload.get("target_url") or "").strip()
        if not is_valid_http_url(target_url):
            return ConnectorHealthResult(
                lifecycle_state=ConnectorLifecycleState.CONFIGURED,
                healthy=False,
                message=(
                    "Provide a valid permitted webpage target_url to test Schema.org extraction."
                ),
            )
        t0 = time.perf_counter()
        try:
            resp = await http_client.get(target_url)
        except HttpCollectionError as exc:
            return ConnectorHealthResult(
                lifecycle_state=ConnectorLifecycleState.ERROR,
                healthy=False,
                http_status=exc.status_code,
                message=exc.message,
            )
        latency = int((time.perf_counter() - t0) * 1000)
        return ConnectorHealthResult(
            lifecycle_state=ConnectorLifecycleState.ACTIVE,
            healthy=True,
            latency_ms=latency,
            http_status=resp.status_code,
            message=f"Permitted webpage responded cleanly ({resp.status_code}).",
        )

    async def collect(
        self,
        *,
        organization_id: str,
        country_code: str,
        currency_code: str,
        query: str | None,
        target_url: str | None,
        max_items: int,
        settings_payload: dict[str, Any],
        credentials: dict[str, str],
        http_client: AsyncHttpCollectionClient,
        proxy: ProxyEndpoint | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> ConnectorCollectOutput:
        _ = credentials
        effective_url = target_url or str(settings_payload.get("target_url") or "").strip() or None
        req = CollectionRequest(
            organization_id=uuid.UUID(organization_id),
            job_id=uuid.uuid4(),
            country_code=country_code,
            currency_code=currency_code,
            collection_method=CollectionMethod.HTTP,
            query=query,
            target_url=effective_url,
            max_items=max_items,
        )
        self._source.validate_configuration(req)
        result = await self._source.collect(
            req,
            http_client=http_client,
            proxy=proxy,
            cancel_event=cancel_event,
        )
        return ConnectorCollectOutput(
            products=result.products,
            evidence=result.evidence,
            warnings=[e.message for e in result.errors],
            provenance_origin=ProvenanceOrigin.DIRECTLY_OBSERVED,
        )


class FrankfurterCurrencyGeoConnector(ConnectorAdapter):
    """Unified Currency & Geographic Metadata adapter reusing Frankfurter API v2."""

    descriptor = ConnectorDescriptor(
        connector_key="frankfurter_v2_fx",
        provider_name="Frankfurter API v2",
        name="Frankfurter API v2 (Reference FX & Geo Metadata)",
        category=ConnectorCategory.CURRENCY_GEO,
        base_url="https://api.frankfurter.dev/v2",
        documentation_url="https://frankfurter.dev",
        supported_countries=("IN", "US", "GB", "DE"),
        supported_data_categories=("currencies", "exchange_rates", "providers"),
        auth_requirements=(),
        permission_requirements="Public no-key institutional reference exchange-rate metadata API.",
        rate_limit_rpm=60,
        available_fields=("currencies", "providers", "historical_rates", "country_geo_defaults"),
        default_freshness_sla_hours=24,
        license_notes="Middle reference rates (Frankfurter v2); provider-specific terms apply.",
    )

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def test_connection(
        self,
        *,
        settings_payload: dict[str, Any],
        credentials: dict[str, str],
        http_client: AsyncHttpCollectionClient,
    ) -> ConnectorHealthResult:
        _ = settings_payload, credentials, http_client
        client = FrankfurterExchangeRateProvider(
            base_url=self._settings.fx_frankfurter_base_url,
            timeout_seconds=self._settings.fx_timeout_seconds,
            max_retries=self._settings.fx_max_retries,
        )
        t0 = time.perf_counter()
        try:
            currencies = await client.get_currencies(raise_on_error=True)
            providers = await client.get_providers(raise_on_error=True)
        except Exception as exc:
            return ConnectorHealthResult(
                lifecycle_state=ConnectorLifecycleState.ERROR,
                healthy=False,
                message=redact_secrets(str(exc)),
            )
        latency = int((time.perf_counter() - t0) * 1000)
        return ConnectorHealthResult(
            lifecycle_state=ConnectorLifecycleState.ACTIVE,
            healthy=True,
            latency_ms=latency,
            http_status=200,
            message=(
                f"Frankfurter v2 live metadata verified ({len(currencies)} currencies, "
                f"{len(providers)} institutional providers)."
            ),
            details={"currencies_count": len(currencies), "providers_count": len(providers)},
        )

    async def collect(
        self,
        *,
        organization_id: str,
        country_code: str,
        currency_code: str,
        query: str | None,
        target_url: str | None,
        max_items: int,
        settings_payload: dict[str, Any],
        credentials: dict[str, str],
        http_client: AsyncHttpCollectionClient,
        proxy: ProxyEndpoint | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> ConnectorCollectOutput:
        _ = organization_id, currency_code, query, target_url, max_items
        _ = settings_payload, credentials, http_client, proxy, cancel_event
        client = FrankfurterExchangeRateProvider(
            base_url=self._settings.fx_frankfurter_base_url,
            timeout_seconds=self._settings.fx_timeout_seconds,
            max_retries=self._settings.fx_max_retries,
        )
        currencies = await client.get_currencies(raise_on_error=True)
        providers = await client.get_providers(raise_on_error=True)
        return ConnectorCollectOutput(
            products=[],
            evidence=[],
            warnings=[],
            provider_metadata={
                "country_code": country_code.upper(),
                "geo_defaults": DEFAULT_COUNTRY_GEO_METADATA.get(country_code.upper(), {}),
                "currencies_count": len(currencies),
                "providers_count": len(providers),
                "synced_at": datetime.now(UTC).isoformat(),
            },
            provenance_origin=ProvenanceOrigin.PROVIDER_SUPPLIED,
        )
