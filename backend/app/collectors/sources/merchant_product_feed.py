"""Google Merchant Center RSS/Atom XML & Schema.org DataFeed connector."""

from __future__ import annotations

import asyncio
import json
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from typing import Any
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
from app.collectors.extraction.schema_extractor import SchemaExtractor
from app.collectors.http.client import AsyncHttpCollectionClient
from app.collectors.sources.base_source import BaseSource, SourceConfigurationError
from app.collectors.validation.product_validator import is_valid_http_url
from app.proxy.config import ProxyEndpoint

_G_NS = "http://base.google.com/ns/1.0"
_ATOM_NS = "http://www.w3.org/2005/Atom"


class MerchantProductFeedSource(BaseSource):
    """Collects structured merchant product feeds (Google Merchant XML or Schema.org DataFeed JSON).

    Operates strictly on explicitly permitted caller-supplied feed URLs. Supports general
    e-commerce categories (electronics, apparel, home, appliances, beauty, sports, etc.).
    """

    source_key = "merchant_product_feed"
    source_name = "Merchant Product Feed (XML / Schema.org DataFeed)"
    source_type = "feed"
    base_url = "https://support.google.com/merchants/answer/7052112"
    supported_markets = ("IN", "US", "GB", "DE")
    supported_methods = (CollectionMethod.HTTP,)
    requires_proxy = False
    permissions_notes = (
        "Executes strictly on explicit caller-supplied merchant product feed URLs "
        "(Google Merchant RSS/Atom XML or Schema.org DataFeed JSON). Respects published feed "
        "endpoints without bypassing authentication or access controls. Customer reviews are not "
        "carried in standard Merchant Product Feeds unless embedded in DataFeed JSON-LD."
    )

    def validate_configuration(self, request: CollectionRequest) -> None:
        if request.collection_method not in self.supported_methods:
            raise SourceConfigurationError(
                f"Source '{self.source_key}' requires collection_method 'http'"
            )
        if not is_valid_http_url(request.target_url):
            raise SourceConfigurationError(
                f"Source '{self.source_key}' requires a valid http/https feed target_url"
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
        _ = browser_client
        target_url = request.target_url or ""
        resp = await http_client.get(target_url, proxy=proxy, cancel_event=cancel_event)
        evidence = RawEvidencePayload(
            source_url=resp.url,
            content=resp.content,
            content_type=resp.content_type,
            http_status=resp.status_code,
            captured_at=resp.fetched_at,
        )
        raw_text = resp.content.decode("utf-8", errors="replace").strip()
        parsed_domain = urlparse(resp.url).netloc.lower() or None

        items: list[dict[str, Any]] = []
        if raw_text.startswith("{") or raw_text.startswith("["):
            items = self._parse_json_feed(
                raw_text,
                feed_url=resp.url,
                feed_domain=parsed_domain,
                captured_at=resp.fetched_at,
            )
        else:
            items = self._parse_xml_feed(
                raw_text,
                feed_url=resp.url,
                feed_domain=parsed_domain,
                captured_at=resp.fetched_at,
            )

        query = (request.query or "").strip().lower()
        if query:
            items = [
                it
                for it in items
                if query in str(it.get("title") or "").lower()
                or query in str(it.get("brand") or "").lower()
                or query in str(it.get("category") or "").lower()
            ]
        return items[: request.max_items], [evidence]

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
        external_id = _clean(raw_item.get("external_id"))
        product_url = _clean(raw_item.get("product_url")) or (request.target_url or "")
        if not title or not external_id or not is_valid_http_url(product_url):
            return None

        candidate = ExtractedProductCandidate(
            external_id=external_id,
            title=title,
            product_url=product_url,
            source_key=self.source_key,
            country_code=request.country_code.upper(),
            source_url=str(raw_item.get("feed_url") or request.target_url or product_url),
            collected_at=raw_item.get("captured_at") or datetime.now(UTC),
            brand=_clean(raw_item.get("brand")),
            description=_clean(raw_item.get("description")),
            image_urls=list(raw_item.get("image_urls") or []),
            category=_clean(raw_item.get("category")),
            model_number=_clean(raw_item.get("model_number")),
            sku=_clean(raw_item.get("sku")),
            gtin=_clean(raw_item.get("gtin")),
            specifications=dict(raw_item.get("specifications") or {}),
            availability=_clean(raw_item.get("availability")),
            competitor_name=_clean(raw_item.get("brand")) or _clean(raw_item.get("feed_domain")),
            competitor_domain=_clean(raw_item.get("feed_domain")),
            raw_attributes=dict(raw_item.get("raw_attributes") or {}),
        )
        candidate.prices = await self.extract_prices(
            candidate,
            request,
            http_client=http_client,
        )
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
        raw = product.raw_attributes if isinstance(product.raw_attributes, dict) else {}
        price_val = raw.get("_parsed_price")
        curr_val = raw.get("_parsed_currency") or request.currency_code
        if price_val is None:
            return []

        orig_val = raw.get("_parsed_original_price")
        is_disc = orig_val is not None and str(orig_val) != str(price_val)
        return [
            ExtractedPriceCandidate(
                raw_price=price_val,
                raw_original_price=orig_val,
                currency_code=str(curr_val),
                country_code=request.country_code.upper(),
                is_discounted=is_disc,
                shipping_info=_clean(raw.get("_parsed_shipping")),
                availability=product.availability,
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
        errors: list[SourceStageError] = []

        for raw_item in discovered:
            if cancel_event is not None and cancel_event.is_set():
                break
            candidate = await self.extract_product(
                raw_item,
                request,
                http_client=http_client,
                browser_client=browser_client,
                proxy=proxy,
                cancel_event=cancel_event,
            )
            if candidate is None:
                errors.append(
                    SourceStageError(
                        stage="extract_product",
                        error_code="FEED_ITEM_INCOMPLETE",
                        message=(
                            "Skipped merchant feed entry missing id, title, or valid product URL"
                        ),
                        retryable=False,
                    )
                )
                continue
            products.append(candidate)

        return SourceCollectionResult(
            products=products,
            evidence=evidence,
            errors=errors,
            items_discovered=len(discovered),
        )

    def _parse_xml_feed(
        self,
        xml_text: str,
        *,
        feed_url: str,
        feed_domain: str | None,
        captured_at: datetime,
    ) -> list[dict[str, Any]]:
        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError:
            return []

        entries = root.findall(".//item") or root.findall(f".//{{{_ATOM_NS}}}entry")
        parsed: list[dict[str, Any]] = []
        for idx, entry in enumerate(entries):
            ext_id = _g_text(entry, "id") or f"{feed_url}#item-{idx}"
            title = _g_text(entry, "title") or _tag_text(entry, "title")
            link = _g_text(entry, "link") or _atom_link(entry) or _tag_text(entry, "link")
            price_str = _g_text(entry, "price")
            sale_str = _g_text(entry, "sale_price")
            eff_price, eff_curr = _split_price_currency(sale_str or price_str)
            orig_price, _ = _split_price_currency(price_str) if sale_str else (None, None)

            specs: dict[str, Any] = {}
            for key in ("condition", "color", "size", "material", "age_group", "gender"):
                val = _g_text(entry, key)
                if val:
                    specs[key] = val

            warranty = _g_text(entry, "warranty")
            if warranty:
                specs["warranty"] = warranty

            imgs: list[str] = []
            main_img = _g_text(entry, "image_link")
            if main_img:
                imgs.append(main_img)
            for add_img in entry.findall(f"{{{_G_NS}}}additional_image_link"):
                if add_img.text and add_img.text.strip():
                    imgs.append(add_img.text.strip())

            shipping_el = entry.find(f"{{{_G_NS}}}shipping")
            shipping_info = None
            if shipping_el is not None:
                ship_p = _g_text(shipping_el, "price")
                ship_s = _g_text(shipping_el, "service")
                shipping_info = " ".join(p for p in (ship_s, ship_p) if p) or None

            parsed.append(
                {
                    "external_id": ext_id,
                    "title": title,
                    "product_url": link or feed_url,
                    "feed_url": feed_url,
                    "feed_domain": feed_domain,
                    "captured_at": captured_at,
                    "brand": _g_text(entry, "brand"),
                    "description": _g_text(entry, "description") or _tag_text(entry, "description"),
                    "category": _g_text(entry, "google_product_category")
                    or _g_text(entry, "product_type"),
                    "gtin": _g_text(entry, "gtin"),
                    "model_number": _g_text(entry, "mpn"),
                    "sku": _g_text(entry, "sku") or ext_id,
                    "availability": _g_text(entry, "availability"),
                    "image_urls": imgs,
                    "specifications": specs,
                    "raw_attributes": {
                        "feed_format": "google_merchant_xml",
                        "_parsed_price": eff_price,
                        "_parsed_original_price": orig_price,
                        "_parsed_currency": eff_curr,
                        "_parsed_shipping": shipping_info,
                    },
                }
            )
        return parsed

    def _parse_json_feed(
        self,
        json_text: str,
        *,
        feed_url: str,
        feed_domain: str | None,
        captured_at: datetime,
    ) -> list[dict[str, Any]]:
        try:
            payload = json.loads(json_text)
        except json.JSONDecodeError:
            return []

        raw_elements: list[Any] = []
        if isinstance(payload, list):
            raw_elements = payload
        elif isinstance(payload, dict):
            if isinstance(payload.get("dataFeedElement"), list):
                raw_elements = payload["dataFeedElement"]
            elif isinstance(payload.get("items"), list):
                raw_elements = payload["items"]
            elif isinstance(payload.get("products"), list):
                raw_elements = payload["products"]
            else:
                raw_elements = [payload]

        extractor = SchemaExtractor()
        results: list[dict[str, Any]] = []
        for idx, elem in enumerate(raw_elements):
            if not isinstance(elem, dict):
                continue
            node = elem.get("item") if isinstance(elem.get("item"), dict) else elem
            if not isinstance(node, dict):
                continue
            parsed_prod = extractor._parse_product_node(node, page_url=feed_url)
            offer = parsed_prod.offers[0] if parsed_prod.offers else {}
            results.append(
                {
                    "external_id": (
                        parsed_prod.gtin
                        or parsed_prod.sku
                        or _clean(node.get("id"))
                        or f"{feed_url}#df-{idx}"
                    ),
                    "title": parsed_prod.title,
                    "product_url": parsed_prod.product_url or feed_url,
                    "feed_url": feed_url,
                    "feed_domain": feed_domain,
                    "captured_at": captured_at,
                    "brand": parsed_prod.brand,
                    "description": parsed_prod.description,
                    "category": parsed_prod.category,
                    "gtin": parsed_prod.gtin,
                    "model_number": parsed_prod.model_number,
                    "sku": parsed_prod.sku,
                    "availability": parsed_prod.availability,
                    "image_urls": parsed_prod.image_urls,
                    "specifications": parsed_prod.specifications,
                    "raw_attributes": {
                        **(parsed_prod.raw_jsonld or {}),
                        "feed_format": "schema_datafeed_json",
                        "_parsed_price": offer.get("price"),
                        "_parsed_currency": offer.get("currency"),
                        "_parsed_shipping": offer.get("shipping_info"),
                    },
                }
            )
        return results


def _tag_text(elem: ET.Element, tag: str) -> str | None:
    child = elem.find(tag)
    if child is None:
        child = elem.find(f"{{{_ATOM_NS}}}{tag}")
    if child is not None and child.text:
        return child.text.strip() or None
    return None


def _g_text(elem: ET.Element, name: str) -> str | None:
    child = elem.find(f"{{{_G_NS}}}{name}")
    if child is not None and child.text:
        return child.text.strip() or None
    return None


def _atom_link(elem: ET.Element) -> str | None:
    link = elem.find(f"{{{_ATOM_NS}}}link")
    if link is not None:
        href = link.get("href")
        if href and href.strip():
            return href.strip()
        if link.text and link.text.strip():
            return link.text.strip()
    return None


def _split_price_currency(raw: str | None) -> tuple[str | None, str | None]:
    if not raw:
        return None, None
    parts = raw.strip().split()
    if len(parts) == 2:
        if len(parts[1]) == 3 and parts[1].isalpha():
            return parts[0], parts[1].upper()
        if len(parts[0]) == 3 and parts[0].isalpha():
            return parts[1], parts[0].upper()
    return parts[0], None


def _clean(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None
