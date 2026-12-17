"""Open Food Facts API v3.6 & Open Prices public ODbL REST API source connector."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import UTC, datetime
from typing import Any, Literal
from urllib.parse import urlparse

from app.collectors.base import (
    CollectionMethod,
    CollectionRequest,
    ExtractedPriceCandidate,
    ExtractedProductCandidate,
    RawEvidencePayload,
    SourceCollectionResult,
    SourceStageError,
)
from app.collectors.browser.playwright_client import PlaywrightCollectionClient
from app.collectors.http.client import AsyncHttpCollectionClient, HttpCollectionError
from app.collectors.http.rate_limiter import CircuitBreaker, SlidingWindowRateLimiter
from app.collectors.sources.base_source import BaseSource, SourceConfigurationError
from app.proxy.config import ProxyEndpoint

logger = logging.getLogger(__name__)

_BARCODE_RE = re.compile(r"^\d{8,14}$")
_EXPLICIT_BARCODE_PREFIX_RE = re.compile(r"^(?:barcode|ean|upc|gtin)\s*:\s*(.+)$", re.I)

OPENFOODFACTS_API_VERSION = "3.6"
OPENFOODFACTS_PRODUCTION_URL = "https://world.openfoodfacts.org"
OPENFOODFACTS_STAGING_URL = "https://world.openfoodfacts.net"
OPENFOODFACTS_PRICES_URL = "https://prices.openfoodfacts.org"
OPENFOODFACTS_BULK_EXPORTS = (
    "https://static.openfoodfacts.org/data/openfoodfacts-products.jsonl.gz",
    "https://static.openfoodfacts.org/data/en.openfoodfacts.org.products.csv.gz",
)
OPENFOODFACTS_LICENSES = {
    "database": "Open Database License (ODbL-1.0)",
    "contents": "Database Contents License (DbCL-1.0)",
    "images": "Creative Commons Attribution-ShareAlike (CC-BY-SA)",
    "api_usage_form": "https://forms.gle/hwaeqBfs8ywwhbTg8",
}
_V3_FIELDS = (
    "code,product_name,brands,categories_tags,image_url,quantity,"
    "generic_name,nutriscore_grade,ecoscore_grade,completeness,last_modified_t,tags_sources"
)


class OpenFoodFactsRatePolicy:
    """Centralized per-IP rate limiting (15 reads/min, 10 search/min) and circuit breaking."""

    def __init__(
        self,
        *,
        product_read_rpm: int = 15,
        search_rpm: int = 10,
        window_seconds: float = 60.0,
        failure_threshold: int = 5,
        recovery_seconds: float = 60.0,
    ) -> None:
        self.read_limiter = SlidingWindowRateLimiter(
            max_requests=min(15, max(1, product_read_rpm)),
            window_seconds=window_seconds,
        )
        self.search_limiter = SlidingWindowRateLimiter(
            max_requests=min(10, max(1, search_rpm)),
            window_seconds=window_seconds,
        )
        self.circuit_breaker = CircuitBreaker(
            failure_threshold=failure_threshold,
            recovery_timeout_seconds=recovery_seconds,
        )


_DEFAULT_OFF_POLICY: OpenFoodFactsRatePolicy | None = None


def get_default_openfoodfacts_policy() -> OpenFoodFactsRatePolicy:
    """Return process-wide shared Open Food Facts rate limiter & circuit breaker."""
    global _DEFAULT_OFF_POLICY
    if _DEFAULT_OFF_POLICY is None:
        _DEFAULT_OFF_POLICY = OpenFoodFactsRatePolicy()
    return _DEFAULT_OFF_POLICY


def reset_default_openfoodfacts_policy() -> None:
    """Reset the shared policy singleton (for clean unit/integration test isolation)."""
    global _DEFAULT_OFF_POLICY
    _DEFAULT_OFF_POLICY = None


class OpenFoodFactsSource(BaseSource):
    """Connector for Open Food Facts API v3.6 (staging/production) & Open Prices API v1."""

    source_key = "open_food_facts"
    source_name = "Open Food Facts API v3.6 & Open Prices API"
    source_type = "api"
    base_url = OPENFOODFACTS_PRICES_URL
    product_api_base_url = OPENFOODFACTS_PRODUCTION_URL
    supported_markets = ("IN", "US", "GB", "DE")
    supported_methods = (CollectionMethod.API,)
    requires_proxy = False
    permissions_notes = (
        "Open Food Facts API v3.6 (production: world.openfoodfacts.org; staging: "
        "world.openfoodfacts.net) + Open Prices v1 (prices.openfoodfacts.org). "
        "Requires User-Agent 'CompeteXAI/1.0 (CONTACT_EMAIL)', enforces 15 req/min product reads "
        "and 10 req/min searches (no search-as-you-type; use nightly JSONL/CSV bulk exports for "
        "large datasets). Database: ODbL-1.0; Contents: DbCL-1.0; Images: CC-BY-SA. "
        "Community-contributed observations; Open Prices rows are NOT verified retail prices."
    )
    config_metadata: dict[str, Any] = {
        "api_version": OPENFOODFACTS_API_VERSION,
        "staging_base_url": OPENFOODFACTS_STAGING_URL,
        "production_base_url": OPENFOODFACTS_PRODUCTION_URL,
        "prices_base_url": OPENFOODFACTS_PRICES_URL,
        "rate_limits_rpm": {"product_read": 15, "search": 10},
        "bulk_exports": list(OPENFOODFACTS_BULK_EXPORTS),
        "licenses": dict(OPENFOODFACTS_LICENSES),
        "prices_verified_market": False,
        "supports_reviews": False,
    }

    def __init__(
        self,
        *,
        environment: Literal["staging", "production"] = "production",
        contact_email: str | None = None,
        app_name: str = "CompeteXAI/1.0",
        production_base_url: str = OPENFOODFACTS_PRODUCTION_URL,
        staging_base_url: str = OPENFOODFACTS_STAGING_URL,
        prices_base_url: str = OPENFOODFACTS_PRICES_URL,
        staging_username: str | None = None,
        staging_password: str | None = None,
        require_contact_email: bool = False,
        timeout_seconds: float = 15.0,
        max_retries: int = 2,
        rate_policy: OpenFoodFactsRatePolicy | None = None,
    ) -> None:
        self.environment: Literal["staging", "production"] = environment
        self.contact_email = (
            contact_email.strip() if contact_email and contact_email.strip() else None
        )
        self.app_name = app_name.strip() or "CompeteXAI/1.0"
        self.production_base_url = production_base_url.rstrip("/")
        self.staging_base_url = staging_base_url.rstrip("/")
        self.base_url = prices_base_url.rstrip("/")
        self.product_api_base_url = (
            self.staging_base_url if self.environment == "staging" else self.production_base_url
        )
        self.staging_auth: tuple[str, str] | None = (
            (staging_username, staging_password)
            if self.environment == "staging" and staging_username and staging_password
            else None
        )
        self.require_contact_email = require_contact_email
        self.timeout_seconds = timeout_seconds
        self.max_retries = max(0, max_retries)
        self.rate_policy = rate_policy or get_default_openfoodfacts_policy()

        self.config_metadata = {
            **type(self).config_metadata,
            "environment": self.environment,
            "active_product_api_base_url": self.product_api_base_url,
            "contact_email_configured": bool(self.contact_email),
        }

    def build_user_agent(self) -> str | None:
        """Return 'CompeteXAI/1.0 (CONTACT_EMAIL)' only when a contact email is configured."""
        if not self.contact_email:
            return None
        return f"{self.app_name} ({self.contact_email})"

    def _request_headers(self) -> dict[str, str] | None:
        ua = self.build_user_agent()
        return {"User-Agent": ua} if ua else None

    @staticmethod
    def _extract_barcode_from_request(request: CollectionRequest) -> tuple[str | None, bool]:
        """Return (barcode_or_none, explicit_barcode_intent)."""
        query = (request.query or "").strip()
        if query:
            prefix_match = _EXPLICIT_BARCODE_PREFIX_RE.match(query)
            if prefix_match:
                return prefix_match.group(1).strip(), True
            if query.isdigit():
                return query, True

        if request.target_url:
            parsed = urlparse(request.target_url.strip())
            parts = [seg for seg in parsed.path.split("/") if seg]
            if "product" in parts:
                idx = parts.index("product")
                if idx + 1 < len(parts):
                    token = parts[idx + 1].removesuffix(".json").strip()
                    return token, True
        return None, False

    def validate_configuration(self, request: CollectionRequest) -> None:
        if request.collection_method not in self.supported_methods:
            raise SourceConfigurationError(
                f"Source '{self.source_key}' supports methods: "
                f"{[m.value for m in self.supported_methods]}"
            )
        if request.country_code.upper() not in self.supported_markets:
            raise SourceConfigurationError(
                f"Country '{request.country_code}' is not configured for '{self.source_key}'"
            )
        if self.require_contact_email and not self.contact_email:
            raise SourceConfigurationError(
                "OPENFOODFACTS_CONTACT_EMAIL is required so requests identify as "
                "'CompeteXAI/1.0 (CONTACT_EMAIL)'"
            )
        if request.max_items > 100:
            raise SourceConfigurationError(
                "Open Food Facts API must not be used to fetch large datasets (>100 items); "
                f"use nightly bulk exports instead: {', '.join(OPENFOODFACTS_BULK_EXPORTS)}"
            )

        barcode_token, explicit_intent = self._extract_barcode_from_request(request)
        if explicit_intent and (not barcode_token or not _BARCODE_RE.match(barcode_token)):
            raise SourceConfigurationError(
                f"Invalid Open Food Facts barcode '{barcode_token or ''}': "
                "expected 8 to 14 numeric digits"
            )

        query = (request.query or "").strip()
        if query and not explicit_intent and len(query) < 2:
            raise SourceConfigurationError(
                "Search query must be at least 2 characters; search-as-you-type requests are "
                "prohibited by Open Food Facts API policy"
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
        """Discover products via Open Food Facts API v3.6 barcode read or Open Prices v1."""
        items, evidence, _ = await self._discover_with_errors(
            request,
            http_client=http_client,
            browser_client=browser_client,
            proxy=proxy,
            cancel_event=cancel_event,
        )
        return items, evidence

    async def _discover_with_errors(
        self,
        request: CollectionRequest,
        *,
        http_client: AsyncHttpCollectionClient,
        browser_client: PlaywrightCollectionClient | None = None,
        proxy: ProxyEndpoint | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> tuple[list[dict[str, Any]], list[RawEvidencePayload], list[SourceStageError]]:
        _ = browser_client
        evidence_items: list[RawEvidencePayload] = []
        stage_errors: list[SourceStageError] = []
        query = (request.query or "").strip()
        req_headers = self._request_headers()

        barcode_token, explicit_intent = self._extract_barcode_from_request(request)
        if explicit_intent and barcode_token:
            items, ev, errs = await self._discover_by_barcode(
                barcode_token,
                http_client=http_client,
                headers=req_headers,
                proxy=proxy,
                cancel_event=cancel_event,
            )
            evidence_items.extend(ev)
            stage_errors.extend(errs)
            return items, evidence_items, stage_errors

        # Do not assume Open Food Facts v2 search exists in API v3; search uses Open Prices v1
        # strictly within the 10 req/min search rate-limit bucket.
        if query:
            url = f"{self.base_url}/api/v1/products"
            params: dict[str, str | int] = {
                "product_name__like": query,
                "size": request.max_items,
                "order_by": "-price_count",
            }
            resp = await http_client.get(
                url,
                params=params,
                headers=req_headers,
                proxy=proxy,
                cancel_event=cancel_event,
                timeout_override=self.timeout_seconds,
                max_retries_override=self.max_retries,
                rate_limiter=self.rate_policy.search_limiter,
                rate_limit_key=f"off:{self.environment}:search",
                circuit_breaker=self.rate_policy.circuit_breaker,
                circuit_breaker_key=urlparse(url).netloc.lower(),
            )
            evidence_items.append(
                RawEvidencePayload(
                    source_url=resp.url,
                    content=resp.content,
                    content_type=resp.content_type,
                    http_status=resp.status_code,
                    captured_at=resp.fetched_at,
                )
            )
            data = json.loads(resp.content.decode("utf-8"))
            raw_items = list(data.get("items", []))
            for item in raw_items:
                if isinstance(item, dict):
                    item.setdefault("_off_api_version", "open_prices_v1")
            return raw_items[: request.max_items], evidence_items, stage_errors

        url = f"{self.base_url}/api/v1/prices"
        params = {
            "currency": request.currency_code.upper(),
            "size": request.max_items,
            "order_by": "-date",
        }
        resp = await http_client.get(
            url,
            params=params,
            headers=req_headers,
            proxy=proxy,
            cancel_event=cancel_event,
            timeout_override=self.timeout_seconds,
            max_retries_override=self.max_retries,
            rate_limiter=self.rate_policy.search_limiter,
            rate_limit_key=f"off:{self.environment}:search",
            circuit_breaker=self.rate_policy.circuit_breaker,
            circuit_breaker_key=urlparse(url).netloc.lower(),
        )
        evidence_items.append(
            RawEvidencePayload(
                source_url=resp.url,
                content=resp.content,
                content_type=resp.content_type,
                http_status=resp.status_code,
                captured_at=resp.fetched_at,
            )
        )
        data = json.loads(resp.content.decode("utf-8"))
        discovered_by_code: dict[str, dict[str, Any]] = {}
        for price_row in data.get("items", []):
            code = price_row.get("product_code")
            if not code:
                continue
            entry = discovered_by_code.setdefault(
                code,
                {
                    "code": code,
                    "product_obj": price_row.get("product") or {},
                    "inline_prices": [],
                    "_off_api_version": "open_prices_v1",
                },
            )
            entry["inline_prices"].append(price_row)
        return list(discovered_by_code.values())[: request.max_items], evidence_items, stage_errors

    async def _discover_by_barcode(
        self,
        barcode: str,
        *,
        http_client: AsyncHttpCollectionClient,
        headers: dict[str, str] | None,
        proxy: ProxyEndpoint | None,
        cancel_event: asyncio.Event | None,
    ) -> tuple[list[dict[str, Any]], list[RawEvidencePayload], list[SourceStageError]]:
        evidence: list[RawEvidencePayload] = []
        errors: list[SourceStageError] = []
        off_url = f"{self.product_api_base_url}/api/v3/product/{barcode}"
        params = {"fields": _V3_FIELDS}

        resp = await http_client.get(
            off_url,
            params=params,
            headers=headers,
            auth=self.staging_auth,
            proxy=proxy,
            cancel_event=cancel_event,
            timeout_override=self.timeout_seconds,
            max_retries_override=self.max_retries,
            rate_limiter=self.rate_policy.read_limiter,
            rate_limit_key=f"off:{self.environment}:product_read",
            circuit_breaker=self.rate_policy.circuit_breaker,
            circuit_breaker_key=urlparse(off_url).netloc.lower(),
            allowed_status_codes=(400, 404),
        )

        extraction_status = (
            "captured"
            if resp.status_code < 400
            else "not_found"
            if resp.status_code == 404
            else "invalid_request"
        )
        evidence.append(
            RawEvidencePayload(
                source_url=resp.url,
                content=resp.content,
                content_type=resp.content_type,
                http_status=resp.status_code,
                captured_at=resp.fetched_at,
                extraction_status=extraction_status,
            )
        )

        try:
            payload = json.loads(resp.content.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            errors.append(
                SourceStageError(
                    stage="discover",
                    error_code="OFF_INVALID_JSON",
                    message=f"Open Food Facts v3 returned non-JSON payload: {exc}",
                    target_url=resp.url,
                    retryable=False,
                )
            )
            return [], evidence, errors

        api_status = str(payload.get("status") or "").strip().lower()
        result_meta = payload.get("result") if isinstance(payload.get("result"), dict) else {}
        result_id = str(result_meta.get("id") or "")

        if resp.status_code >= 400 or api_status == "failure" or result_id == "product_not_found":
            is_invalid = resp.status_code == 400 or result_id == "invalid_code"
            errors.append(
                SourceStageError(
                    stage="discover",
                    error_code="OFF_INVALID_BARCODE" if is_invalid else "OFF_PRODUCT_NOT_FOUND",
                    message=(
                        result_meta.get("name")
                        or f"Open Food Facts product '{barcode}' error (HTTP {resp.status_code})"
                    ),
                    target_url=resp.url,
                    retryable=False,
                    details={
                        "api_version": OPENFOODFACTS_API_VERSION,
                        "environment": self.environment,
                        "http_status": resp.status_code,
                        "api_status": api_status or None,
                        "result": result_meta or None,
                        "errors": payload.get("errors"),
                    },
                )
            )
            return [], evidence, errors

        product_data = payload.get("product")
        if not isinstance(product_data, dict):
            return [], evidence, errors

        enriched = dict(product_data)
        enriched.setdefault("code", payload.get("code") or barcode)
        enriched["_off_api_version"] = OPENFOODFACTS_API_VERSION
        enriched["_off_api_status"] = api_status or "success"
        enriched["_off_warnings"] = payload.get("warnings") or []
        enriched["_off_errors"] = payload.get("errors") or []
        enriched["_off_result"] = result_meta or None
        enriched["_off_retrieved_at"] = resp.fetched_at.isoformat()
        return [enriched], evidence, errors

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
        product_obj = raw_item.get("product_obj") if "product_obj" in raw_item else raw_item
        if not isinstance(product_obj, dict):
            return None

        code = str(product_obj.get("code") or raw_item.get("code") or "").strip()
        if not code:
            return None

        title = self._clean_text(product_obj.get("product_name"))
        if not title:
            return None

        brands = self._clean_text(product_obj.get("brands"))
        brand = brands.split(",", 1)[0].strip() if brands else None

        categories = self._parse_categories(product_obj.get("categories_tags"))
        category = categories[-1] if categories else None
        image_url = self._clean_text(product_obj.get("image_url"))
        quantity = self._clean_text(product_obj.get("quantity"))
        description = self._clean_text(product_obj.get("generic_name"))

        specs: dict[str, Any] = {}
        if quantity:
            specs["quantity"] = quantity
        if product_obj.get("nutriscore_grade") not in (None, "", "unknown"):
            specs["nutriscore_grade"] = str(product_obj["nutriscore_grade"]).upper()
        if product_obj.get("ecoscore_grade") not in (None, "", "unknown"):
            specs["ecoscore_grade"] = str(product_obj["ecoscore_grade"]).upper()

        api_version = str(
            product_obj.get("_off_api_version")
            or raw_item.get("_off_api_version")
            or OPENFOODFACTS_API_VERSION
        )
        retrieved_at_iso = product_obj.get("_off_retrieved_at") or datetime.now(UTC).isoformat()
        collected_at = self._parse_timestamp(retrieved_at_iso)

        missing_optional_fields = [
            name
            for name, val in (
                ("brands", brand),
                ("categories_tags", category),
                ("image_url", image_url),
                ("quantity", quantity),
                ("generic_name", description),
                ("nutriscore_grade", specs.get("nutriscore_grade")),
                ("ecoscore_grade", specs.get("ecoscore_grade")),
            )
            if val is None
        ]

        product_url = f"{self.base_url}/products/{code}"
        source_url = (
            f"{self.product_api_base_url}/api/v3/product/{code}"
            if api_version == OPENFOODFACTS_API_VERSION
            else f"{self.product_api_base_url}/product/{code}"
        )

        cleaned_raw = {k: v for k, v in product_obj.items() if not str(k).startswith("_off_")}
        cleaned_raw["_competex_provenance"] = {
            "source_identifier": self.source_key,
            "source_url": source_url,
            "retrieval_timestamp": collected_at.isoformat(),
            "api_version": api_version,
            "api_environment": self.environment,
            "barcode": code,
            "api_status": product_obj.get("_off_api_status"),
            "api_warnings": product_obj.get("_off_warnings") or [],
            "api_errors": product_obj.get("_off_errors") or [],
            "completeness": product_obj.get("completeness"),
            "data_origin": "community_crowdsourced",
            "community_data_disclaimer": (
                "Open Food Facts records are community-contributed and may be incomplete or "
                "inaccurate; omitted fields represent uncollected data, never confirmed absence."
            ),
            "verified_market_price": False,
            "missing_optional_fields_not_assumed_absent": missing_optional_fields,
            "licenses": dict(OPENFOODFACTS_LICENSES),
        }

        return ExtractedProductCandidate(
            external_id=code,
            title=title,
            brand=brand,
            description=description,
            product_url=product_url,
            image_urls=[image_url] if image_url else [],
            category=category,
            gtin=code if _BARCODE_RE.match(code) else None,
            specifications=specs,
            availability=None,
            source_key=self.source_key,
            country_code=request.country_code.upper(),
            source_url=source_url,
            collected_at=collected_at,
            raw_attributes=cleaned_raw,
        )

    async def extract_prices(
        self,
        product: ExtractedProductCandidate,
        request: CollectionRequest,
        *,
        http_client: AsyncHttpCollectionClient,
        proxy: ProxyEndpoint | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> list[ExtractedPriceCandidate]:
        """Fetch historical crowdsourced price sightings from Open Prices API v1."""
        url = f"{self.base_url}/api/v1/prices"
        params: dict[str, str | int] = {
            "product_code": product.external_id,
            "order_by": "-date",
            "size": 10,
        }
        resp = await http_client.get(
            url,
            params=params,
            headers=self._request_headers(),
            proxy=proxy,
            cancel_event=cancel_event,
            timeout_override=self.timeout_seconds,
            max_retries_override=self.max_retries,
            rate_limiter=self.rate_policy.search_limiter,
            rate_limit_key=f"off:{self.environment}:search",
            circuit_breaker=self.rate_policy.circuit_breaker,
            circuit_breaker_key=urlparse(url).netloc.lower(),
        )
        payload = json.loads(resp.content.decode("utf-8"))
        prices: list[ExtractedPriceCandidate] = []
        for item in payload.get("items", []):
            candidate = self._parse_price_item(
                item,
                fallback_country=request.country_code,
                source_url=resp.url,
            )
            if candidate is not None:
                prices.append(candidate)
        return prices

    async def collect(
        self,
        request: CollectionRequest,
        *,
        http_client: AsyncHttpCollectionClient,
        browser_client: PlaywrightCollectionClient | None = None,
        proxy: ProxyEndpoint | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> SourceCollectionResult:
        """Execute discovery, product extraction, and crowdsourced price capture."""
        self.validate_configuration(request)
        discovered, evidence, errors = await self._discover_with_errors(
            request,
            http_client=http_client,
            browser_client=browser_client,
            proxy=proxy,
            cancel_event=cancel_event,
        )

        products: list[ExtractedProductCandidate] = []

        for raw_item in discovered:
            candidate = await self.extract_product(
                raw_item,
                request,
                http_client=http_client,
                browser_client=browser_client,
                proxy=proxy,
                cancel_event=cancel_event,
            )
            if candidate is None:
                continue

            inline_prices = raw_item.get("inline_prices")
            if isinstance(inline_prices, list) and inline_prices:
                for row in inline_prices:
                    parsed = self._parse_price_item(
                        row,
                        fallback_country=request.country_code,
                        source_url=candidate.product_url,
                    )
                    if parsed is not None:
                        candidate.prices.append(parsed)
                        if not candidate.competitor_name and parsed.competitor_name:
                            candidate.competitor_name = parsed.competitor_name
                            candidate.competitor_domain = parsed.competitor_domain
            else:
                try:
                    price_url = f"{self.base_url}/api/v1/prices"
                    resp = await http_client.get(
                        price_url,
                        params={
                            "product_code": candidate.external_id,
                            "order_by": "-date",
                            "size": 10,
                        },
                        headers=self._request_headers(),
                        proxy=proxy,
                        cancel_event=cancel_event,
                        timeout_override=self.timeout_seconds,
                        max_retries_override=self.max_retries,
                        rate_limiter=self.rate_policy.search_limiter,
                        rate_limit_key=f"off:{self.environment}:search",
                        circuit_breaker=self.rate_policy.circuit_breaker,
                        circuit_breaker_key=urlparse(price_url).netloc.lower(),
                    )
                    evidence.append(
                        RawEvidencePayload(
                            source_url=resp.url,
                            content=resp.content,
                            content_type=resp.content_type,
                            http_status=resp.status_code,
                            captured_at=resp.fetched_at,
                        )
                    )
                    payload = json.loads(resp.content.decode("utf-8"))
                    for row in payload.get("items", []):
                        parsed = self._parse_price_item(
                            row,
                            fallback_country=request.country_code,
                            source_url=resp.url,
                        )
                        if parsed is not None:
                            candidate.prices.append(parsed)
                            if not candidate.competitor_name and parsed.competitor_name:
                                candidate.competitor_name = parsed.competitor_name
                                candidate.competitor_domain = parsed.competitor_domain
                except HttpCollectionError as exc:
                    errors.append(
                        SourceStageError(
                            stage="extract_prices",
                            error_code=exc.code,
                            message=exc.message,
                            target_url=exc.target_url,
                            retryable=exc.retryable,
                        )
                    )

            products.append(candidate)

        return SourceCollectionResult(
            products=products,
            evidence=evidence,
            errors=errors,
            items_discovered=len(discovered),
        )

    def _parse_price_item(
        self,
        item: dict[str, Any],
        *,
        fallback_country: str,
        source_url: str,
    ) -> ExtractedPriceCandidate | None:
        raw_price = item.get("price")
        currency = item.get("currency")
        if raw_price is None or not currency:
            return None

        location = item.get("location") if isinstance(item.get("location"), dict) else {}
        country = location.get("osm_address_country_code") or fallback_country
        competitor_name = self._clean_text(location.get("osm_brand") or location.get("osm_name"))
        competitor_domain = self._clean_text(location.get("website_url"))
        observed_at = self._parse_timestamp(item.get("created") or item.get("date"))
        price_id = item.get("id")
        observation_url = (
            f"{self.base_url}/prices/{price_id}" if price_id is not None else source_url
        )

        # Open Prices records are community-contributed sightings, never live verified retail prices
        # or confirmed store checkout availability.
        return ExtractedPriceCandidate(
            raw_price=raw_price,
            raw_original_price=item.get("price_without_discount"),
            currency_code=str(currency).strip().upper(),
            country_code=str(country).strip().upper(),
            is_discounted=bool(item.get("price_is_discounted", False)),
            tax_included=None,
            shipping_info=None,
            availability=None,
            source_url=observation_url,
            observed_at=observed_at,
            competitor_name=competitor_name,
            competitor_domain=competitor_domain,
            is_verified_market_price=False,
            price_provenance="community_crowdsourced_open_prices",
        )

    @staticmethod
    def _parse_timestamp(raw_ts: Any) -> datetime:
        if isinstance(raw_ts, str) and raw_ts.strip():
            cleaned = raw_ts.strip().replace("Z", "+00:00")
            try:
                parsed = datetime.fromisoformat(cleaned)
                if parsed.tzinfo is None:
                    return parsed.replace(tzinfo=UTC)
                return parsed.astimezone(UTC)
            except ValueError:
                pass
        return datetime.now(UTC)

    @staticmethod
    def _parse_categories(raw_cats: Any) -> list[str]:
        if isinstance(raw_cats, list):
            items = [str(c) for c in raw_cats]
        elif isinstance(raw_cats, str):
            items = raw_cats.split()
        else:
            return []
        cleaned = []
        for item in items:
            label = item.split(":", 1)[-1].replace("-", " ").strip()
            if label:
                cleaned.append(label)
        return cleaned

    @staticmethod
    def _clean_text(value: Any) -> str | None:
        if value is None:
            return None
        cleaned = str(value).strip()
        return cleaned or None
