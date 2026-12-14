"""Open Food Facts & Open Prices public ODbL REST API source connector."""

import asyncio
import json
import logging
import re
from datetime import UTC, datetime
from typing import Any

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
from app.collectors.sources.base_source import BaseSource, SourceConfigurationError
from app.proxy.config import ProxyEndpoint

logger = logging.getLogger(__name__)

_BARCODE_RE = re.compile(r"^\d{8,14}$")


class OpenFoodFactsSource(BaseSource):
    """Connector for the public Open Food Facts & Open Prices APIs (ODbL)."""

    source_key = "open_food_facts"
    source_name = "Open Food Facts & Open Prices API"
    source_type = "api"
    base_url = "https://prices.openfoodfacts.org"
    product_api_base_url = "https://world.openfoodfacts.org"
    supported_markets = ("IN", "US", "GB", "DE")
    supported_methods = (CollectionMethod.API,)
    requires_proxy = False
    permissions_notes = (
        "Public ODbL open-data APIs (prices.openfoodfacts.org + world.openfoodfacts.org). "
        "Requires descriptive User-Agent header and polite request pacing."
    )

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

    async def discover_products(
        self,
        request: CollectionRequest,
        *,
        http_client: AsyncHttpCollectionClient,
        browser_client: PlaywrightCollectionClient | None = None,
        proxy: ProxyEndpoint | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> tuple[list[dict[str, Any]], list[RawEvidencePayload]]:
        """Discover products via Open Prices barcode, keyword search, or currency feed."""
        _ = browser_client
        evidence_items: list[RawEvidencePayload] = []
        query = (request.query or "").strip()

        if query and _BARCODE_RE.match(query):
            items, ev = await self._discover_by_barcode(
                query,
                http_client=http_client,
                proxy=proxy,
                cancel_event=cancel_event,
            )
            evidence_items.extend(ev)
            return items, evidence_items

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
                proxy=proxy,
                cancel_event=cancel_event,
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
            return raw_items[: request.max_items], evidence_items

        # No query supplied: pull latest price-backed products in the target market currency.
        url = f"{self.base_url}/api/v1/prices"
        params = {
            "currency": request.currency_code.upper(),
            "size": request.max_items,
            "order_by": "-date",
        }
        resp = await http_client.get(
            url,
            params=params,
            proxy=proxy,
            cancel_event=cancel_event,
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
                },
            )
            entry["inline_prices"].append(price_row)
        return list(discovered_by_code.values())[: request.max_items], evidence_items

    async def _discover_by_barcode(
        self,
        barcode: str,
        *,
        http_client: AsyncHttpCollectionClient,
        proxy: ProxyEndpoint | None,
        cancel_event: asyncio.Event | None,
    ) -> tuple[list[dict[str, Any]], list[RawEvidencePayload]]:
        evidence: list[RawEvidencePayload] = []
        off_url = f"{self.product_api_base_url}/api/v2/product/{barcode}.json"
        params = {
            "fields": "code,product_name,brands,categories_tags,image_url,quantity,generic_name"
        }
        resp = await http_client.get(
            off_url,
            params=params,
            proxy=proxy,
            cancel_event=cancel_event,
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
        product_data = payload.get("product")
        if not isinstance(product_data, dict):
            return [], evidence
        product_data.setdefault("code", payload.get("code") or barcode)
        return [product_data], evidence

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

        product_url = f"{self.base_url}/products/{code}"
        source_url = f"{self.product_api_base_url}/product/{code}"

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
            collected_at=datetime.now(UTC),
            raw_attributes=dict(product_obj),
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
        """Fetch historical and recent price observations from Open Prices API."""
        url = f"{self.base_url}/api/v1/prices"
        params: dict[str, str | int] = {
            "product_code": product.external_id,
            "order_by": "-date",
            "size": 10,
        }
        resp = await http_client.get(
            url,
            params=params,
            proxy=proxy,
            cancel_event=cancel_event,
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
        """Execute discovery, product normalization prep, and historical price capture."""
        self.validate_configuration(request)
        discovered, evidence = await self.discover_products(
            request,
            http_client=http_client,
            browser_client=browser_client,
            proxy=proxy,
            cancel_event=cancel_event,
        )

        products: list[ExtractedProductCandidate] = []
        errors: list[SourceStageError] = []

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
                        proxy=proxy,
                        cancel_event=cancel_event,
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

        return ExtractedPriceCandidate(
            raw_price=raw_price,
            raw_original_price=item.get("price_without_discount"),
            currency_code=str(currency).strip().upper(),
            country_code=str(country).strip().upper(),
            is_discounted=bool(item.get("price_is_discounted", False)),
            tax_included=None,
            shipping_info=None,
            availability="in_stock",
            source_url=observation_url,
            observed_at=observed_at,
            competitor_name=competitor_name,
            competitor_domain=competitor_domain,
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
