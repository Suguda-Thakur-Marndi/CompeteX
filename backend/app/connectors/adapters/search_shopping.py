"""Commercially authorized search and shopping intelligence connector adapters."""

from __future__ import annotations

import asyncio
import json
import time
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from urllib.parse import urlparse

from app.collectors.base import (
    ExtractedPriceCandidate,
    ExtractedProductCandidate,
    RawEvidencePayload,
)
from app.collectors.http.client import AsyncHttpCollectionClient, HttpCollectionError
from app.collectors.normalization.currency_normalizer import CurrencyNormalizer
from app.collectors.sources.merchant_product_feed import _split_price_currency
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

_COUNTRY_CURRENCY = {"IN": "INR", "US": "USD", "GB": "GBP", "DE": "EUR"}
_COUNTRY_GOOGLE_DOMAIN = {
    "IN": "google.co.in",
    "US": "google.com",
    "GB": "google.co.uk",
    "DE": "google.de",
}


def _parse_search_price(raw: Any) -> tuple[Decimal | None, str | None]:
    if raw is None:
        return None, None
    tok, curr = _split_price_currency(str(raw))
    if not tok:
        return None, curr
    try:
        return CurrencyNormalizer.parse_decimal_amount(tok), curr
    except ValueError:
        return None, curr


class SerpApiShoppingConnector(ConnectorAdapter):
    """Adapter for commercial SerpApi Google Shopping / Search Intelligence API."""

    descriptor = ConnectorDescriptor(
        connector_key="serpapi_shopping",
        provider_name="SerpApi",
        name="SerpApi Commercial Shopping Intelligence",
        category=ConnectorCategory.SEARCH_SHOPPING,
        base_url="https://serpapi.com",
        documentation_url="https://serpapi.com/google-shopping-api",
        supported_countries=("IN", "US", "GB", "DE"),
        supported_data_categories=("search_shopping", "products", "prices"),
        auth_requirements=("api_key",),
        permission_requirements=(
            "Requires valid commercial SerpApi api_key and active quota. Search results reflect "
            "query snippets, not complete merchant live catalogs."
        ),
        rate_limit_rpm=30,
        available_fields=(
            "search_result_title",
            "product_title",
            "product_url",
            "merchant_name",
            "displayed_price",
            "currency",
            "availability",
            "rating_summary",
        ),
        default_freshness_sla_hours=12,
        license_notes="Commercial SerpApi subscription contract & per-search credit quotas apply.",
    )

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def _resolve_api_key(self, credentials: dict[str, str]) -> str | None:
        return (credentials.get("api_key") or self._settings.serpapi_api_key or "").strip() or None

    async def test_connection(
        self,
        *,
        settings_payload: dict[str, Any],
        credentials: dict[str, str],
        http_client: AsyncHttpCollectionClient,
    ) -> ConnectorHealthResult:
        _ = settings_payload
        api_key = self._resolve_api_key(credentials)
        if not api_key:
            return ConnectorHealthResult(
                lifecycle_state=ConnectorLifecycleState.AUTHENTICATION_REQUIRED,
                healthy=False,
                message="SerpApi api_key is required in encrypted connector configuration.",
            )
        t0 = time.perf_counter()
        try:
            resp = await http_client.get(
                "https://serpapi.com/account.json",
                params={"api_key": api_key},
            )
            payload = json.loads(resp.content.decode("utf-8"))
        except HttpCollectionError as exc:
            upstream = extract_source_http_status(exc)
            state = (
                ConnectorLifecycleState.AUTHENTICATION_REQUIRED
                if upstream in (401, 403)
                else (
                    ConnectorLifecycleState.RATE_LIMITED
                    if upstream == 429
                    else ConnectorLifecycleState.ERROR
                )
            )
            return ConnectorHealthResult(
                lifecycle_state=state,
                healthy=False,
                http_status=upstream,
                message=redact_secrets(exc.message, [api_key]),
            )
        latency = int((time.perf_counter() - t0) * 1000)
        left = payload.get("total_searches_left")
        return ConnectorHealthResult(
            lifecycle_state=ConnectorLifecycleState.ACTIVE,
            healthy=True,
            latency_ms=latency,
            http_status=resp.status_code,
            message=f"SerpApi account verified cleanly (searches_left={left}).",
            details={"plan_name": payload.get("plan_name"), "total_searches_left": left},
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
        _ = organization_id, target_url, proxy
        api_key = self._resolve_api_key(credentials)
        if not api_key:
            raise HttpCollectionError(
                "Missing SerpApi api_key",
                code="SERPAPI_AUTH_REQUIRED",
                status_code=401,
            )
        cc = country_code.strip().upper()
        q = (query or str(settings_payload.get("default_query") or "")).strip()
        if not q:
            raise HttpCollectionError(
                "SerpApi shopping collection requires a search query",
                code="SERPAPI_QUERY_REQUIRED",
                status_code=422,
            )
        resp = await http_client.get(
            "https://serpapi.com/search.json",
            params={
                "engine": "google_shopping",
                "q": q,
                "gl": cc.lower(),
                "google_domain": _COUNTRY_GOOGLE_DOMAIN.get(cc, "google.com"),
                "api_key": api_key,
            },
            cancel_event=cancel_event,
        )
        payload = json.loads(resp.content.decode("utf-8"))
        captured_at = resp.fetched_at
        # Redact credentials from stored raw evidence URL/metadata cleanly.
        clean_url = "https://serpapi.com/search.json?engine=google_shopping"
        evidence = RawEvidencePayload(
            source_url=clean_url,
            content=resp.content,
            content_type=resp.content_type,
            http_status=resp.status_code,
            captured_at=captured_at,
        )
        results = list(payload.get("shopping_results") or [])[:max_items]
        products: list[ExtractedProductCandidate] = []
        default_curr = currency_code.strip().upper() or _COUNTRY_CURRENCY.get(cc, "USD")

        for idx, row in enumerate(results):
            if not isinstance(row, dict):
                continue
            title = str(row.get("title") or "").strip()
            link = str(row.get("product_link") or row.get("link") or "").strip()
            if not title or not is_valid_http_url(link):
                continue
            ext_id = str(row.get("product_id") or row.get("position") or f"serp-{idx + 1}")
            merchant = str(row.get("source") or "").strip() or None
            domain = urlparse(link).netloc.lower() or None
            extracted_val = row.get("extracted_price")
            raw_price_token = extracted_val if extracted_val is not None else row.get("price")
            parsed_num, parsed_curr = _parse_search_price(raw_price_token)
            eff_curr = parsed_curr or default_curr
            prices: list[ExtractedPriceCandidate] = []
            if parsed_num is not None:
                orig_num, _ = _parse_search_price(
                    row.get("extracted_old_price") or row.get("old_price")
                )
                prices.append(
                    ExtractedPriceCandidate(
                        raw_price=parsed_num,
                        raw_original_price=orig_num,
                        currency_code=eff_curr,
                        country_code=cc,
                        is_discounted=orig_num is not None and orig_num != parsed_num,
                        shipping_info=str(row.get("delivery") or "").strip() or None,
                        availability=str(row.get("availability") or "").strip() or None,
                        source_url=link,
                        observed_at=captured_at,
                        competitor_name=merchant,
                        competitor_domain=domain,
                        price_provenance="search_snippet_displayed_price",
                    )
                )
            thumb = str(row.get("thumbnail") or "").strip()
            products.append(
                ExtractedProductCandidate(
                    external_id=f"serpapi:{ext_id}",
                    title=title,
                    product_url=link,
                    source_key=self.descriptor.connector_key,
                    country_code=cc,
                    source_url=clean_url,
                    collected_at=captured_at,
                    image_urls=[thumb] if is_valid_http_url(thumb) else [],
                    availability=str(row.get("availability") or "").strip() or None,
                    prices=prices,
                    competitor_name=merchant,
                    competitor_domain=domain,
                    raw_attributes={
                        "search_result": row,
                        "catalog_completeness": "search_snippet_only",
                        "provenance_origin": ProvenanceOrigin.PROVIDER_SUPPLIED.value,
                    },
                )
            )

        return ConnectorCollectOutput(
            products=products,
            evidence=[evidence],
            warnings=[
                "Search & Shopping snippets reflect query-time offers, not full live catalogs."
            ],
            provider_metadata={"query": q, "results_returned": len(products)},
            provenance_origin=ProvenanceOrigin.PROVIDER_SUPPLIED,
        )


class DataForSEOShoppingConnector(ConnectorAdapter):
    """Adapter for commercial DataForSEO Merchant / Google Shopping API."""

    descriptor = ConnectorDescriptor(
        connector_key="dataforseo_shopping",
        provider_name="DataForSEO",
        name="DataForSEO Merchant & Shopping API",
        category=ConnectorCategory.SEARCH_SHOPPING,
        base_url="https://api.dataforseo.com/v3",
        documentation_url="https://docs.dataforseo.com/v3/merchant/google/products/live/",
        supported_countries=("IN", "US", "GB", "DE"),
        supported_data_categories=("search_shopping", "products", "prices"),
        auth_requirements=("login", "password"),
        permission_requirements=(
            "Requires authorized DataForSEO API login & password. Usage billed per API task; "
            "results represent shopping SERP snapshots."
        ),
        rate_limit_rpm=20,
        available_fields=(
            "search_result_title",
            "product_title",
            "product_url",
            "merchant_name",
            "displayed_price",
            "currency",
            "availability",
        ),
        default_freshness_sla_hours=12,
        license_notes="DataForSEO API agreement and rate/balance quotas apply.",
    )

    _LOCATION_NAMES = {
        "US": "United States",
        "GB": "United Kingdom",
        "DE": "Germany",
        "IN": "India",
    }

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def _resolve_auth(self, credentials: dict[str, str]) -> tuple[str, str] | None:
        login = (credentials.get("login") or self._settings.dataforseo_login or "").strip()
        pwd = (credentials.get("password") or self._settings.dataforseo_password or "").strip()
        if login and pwd:
            return (login, pwd)
        return None

    async def test_connection(
        self,
        *,
        settings_payload: dict[str, Any],
        credentials: dict[str, str],
        http_client: AsyncHttpCollectionClient,
    ) -> ConnectorHealthResult:
        _ = settings_payload
        auth = self._resolve_auth(credentials)
        if not auth:
            return ConnectorHealthResult(
                lifecycle_state=ConnectorLifecycleState.AUTHENTICATION_REQUIRED,
                healthy=False,
                message="DataForSEO login and password credentials are required.",
            )
        t0 = time.perf_counter()
        try:
            resp = await http_client.get(
                "https://api.dataforseo.com/v3/appendix/user_data",
                auth=auth,
            )
            payload = json.loads(resp.content.decode("utf-8"))
        except HttpCollectionError as exc:
            upstream = extract_source_http_status(exc)
            state = (
                ConnectorLifecycleState.AUTHENTICATION_REQUIRED
                if upstream in (401, 403)
                else ConnectorLifecycleState.ERROR
            )
            return ConnectorHealthResult(
                lifecycle_state=state,
                healthy=False,
                http_status=upstream,
                message=redact_secrets(exc.message, auth),
            )
        latency = int((time.perf_counter() - t0) * 1000)
        return ConnectorHealthResult(
            lifecycle_state=ConnectorLifecycleState.ACTIVE,
            healthy=True,
            latency_ms=latency,
            http_status=resp.status_code,
            message="DataForSEO API credentials verified cleanly.",
            details={"status_code": payload.get("status_code")},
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
        _ = organization_id, target_url, proxy, cancel_event
        auth = self._resolve_auth(credentials)
        if not auth:
            raise HttpCollectionError(
                "Missing DataForSEO login/password credentials",
                code="DATAFORSEO_AUTH_REQUIRED",
                status_code=401,
            )
        cc = country_code.strip().upper()
        q = (query or str(settings_payload.get("default_query") or "")).strip()
        if not q:
            raise HttpCollectionError(
                "DataForSEO collection requires a search query",
                code="DATAFORSEO_QUERY_REQUIRED",
                status_code=422,
            )
        # Note: DataForSEO merchant endpoint accepts live GET/POST; retrieve via permitted endpoint.
        endpoint = "https://api.dataforseo.com/v3/merchant/google/products/task_get/advanced"
        resp = await http_client.get(
            endpoint,
            auth=auth,
            params={"keyword": q, "location_name": self._LOCATION_NAMES.get(cc, "United States")},
        )
        captured_at = resp.fetched_at or datetime.now(UTC)
        payload = json.loads(resp.content.decode("utf-8"))
        evidence = RawEvidencePayload(
            source_url=endpoint,
            content=resp.content,
            content_type=resp.content_type,
            http_status=resp.status_code,
            captured_at=captured_at,
        )
        tasks = list(payload.get("tasks") or [])
        items: list[dict[str, Any]] = []
        for t in tasks:
            if isinstance(t, dict):
                for res in list(t.get("result") or []):
                    if isinstance(res, dict):
                        items.extend(list(res.get("items") or []))

        products: list[ExtractedProductCandidate] = []
        default_curr = currency_code.strip().upper() or _COUNTRY_CURRENCY.get(cc, "USD")
        for idx, row in enumerate(items[:max_items]):
            if not isinstance(row, dict):
                continue
            title = str(row.get("title") or "").strip()
            link = str(row.get("url") or "").strip()
            if not title or not is_valid_http_url(link):
                continue
            merchant = str(row.get("seller") or row.get("domain") or "").strip() or None
            domain = urlparse(link).netloc.lower() or None
            price_val = row.get("price")
            curr_val = str(row.get("currency") or default_curr).strip().upper()
            prices: list[ExtractedPriceCandidate] = []
            if isinstance(price_val, dict):
                amt, curr2 = _parse_search_price(price_val.get("current"))
                curr_val = str(price_val.get("currency") or curr2 or curr_val)
            else:
                amt, curr2 = _parse_search_price(price_val)
                curr_val = curr2 or curr_val
            if amt is not None:
                prices.append(
                    ExtractedPriceCandidate(
                        raw_price=amt,
                        currency_code=curr_val,
                        country_code=cc,
                        availability=str(row.get("availability") or "").strip() or None,
                        source_url=link,
                        observed_at=captured_at,
                        competitor_name=merchant,
                        competitor_domain=domain,
                        price_provenance="search_snippet_displayed_price",
                    )
                )
            products.append(
                ExtractedProductCandidate(
                    external_id=f"dataforseo:{row.get('product_id') or idx + 1}",
                    title=title,
                    product_url=link,
                    source_key=self.descriptor.connector_key,
                    country_code=cc,
                    source_url=endpoint,
                    collected_at=captured_at,
                    availability=str(row.get("availability") or "").strip() or None,
                    prices=prices,
                    competitor_name=merchant,
                    competitor_domain=domain,
                    raw_attributes={
                        "dataforseo_item": row,
                        "catalog_completeness": "search_snippet_only",
                        "provenance_origin": ProvenanceOrigin.PROVIDER_SUPPLIED.value,
                    },
                )
            )

        return ConnectorCollectOutput(
            products=products,
            evidence=[evidence],
            warnings=["DataForSEO shopping snippets represent SERP snapshots, not full catalogs."],
            provider_metadata={"query": q, "results_returned": len(products)},
            provenance_origin=ProvenanceOrigin.PROVIDER_SUPPLIED,
        )
