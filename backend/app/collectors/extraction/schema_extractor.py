"""Extract Schema.org JSON-LD Product/Offer and OpenGraph metadata from HTML."""

import json
import logging
from dataclasses import dataclass, field
from typing import Any

from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class ExtractedJsonLdProduct:
    """Raw structured product fields parsed from JSON-LD or HTML metadata."""

    title: str | None = None
    brand: str | None = None
    description: str | None = None
    product_url: str | None = None
    image_urls: list[str] = field(default_factory=list)
    category: str | None = None
    model_number: str | None = None
    sku: str | None = None
    gtin: str | None = None
    availability: str | None = None
    specifications: dict[str, Any] = field(default_factory=dict)
    offers: list[dict[str, Any]] = field(default_factory=list)
    raw_jsonld: dict[str, Any] = field(default_factory=dict)


class SchemaExtractor:
    """Extracts Schema.org Product/Offer JSON-LD blocks from permitted HTML pages."""

    def extract_products(self, html: str, *, page_url: str) -> list[ExtractedJsonLdProduct]:
        """Parse all Product entities from JSON-LD scripts or OpenGraph metadata."""
        soup = BeautifulSoup(html, "html.parser")
        products: list[ExtractedJsonLdProduct] = []

        for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
            raw_text = script.string or script.get_text()
            if not raw_text or not raw_text.strip():
                continue
            try:
                parsed = json.loads(raw_text)
            except json.JSONDecodeError as exc:
                logger.warning("Skipping malformed JSON-LD block on %s: %s", page_url, exc)
                continue

            for product_node in self._find_product_nodes(parsed):
                products.append(self._parse_product_node(product_node, page_url=page_url))

        if not products:
            og_product = self._extract_opengraph_fallback(soup, page_url=page_url)
            if og_product is not None:
                products.append(og_product)

        return products

    def _find_product_nodes(self, node: Any) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        if isinstance(node, list):
            for item in node:
                found.extend(self._find_product_nodes(item))
            return found

        if not isinstance(node, dict):
            return found

        if self._is_type(node.get("@type"), "Product"):
            found.append(node)

        graph = node.get("@graph")
        if graph is not None:
            found.extend(self._find_product_nodes(graph))

        for key in ("mainEntity", "itemListElement"):
            nested = node.get(key)
            if nested is not None:
                found.extend(self._find_product_nodes(nested))

        return found

    @staticmethod
    def _is_type(type_value: Any, target: str) -> bool:
        if isinstance(type_value, str):
            return type_value.rsplit("/", 1)[-1].lower() == target.lower()
        if isinstance(type_value, list):
            return any(SchemaExtractor._is_type(item, target) for item in type_value)
        return False

    def _parse_product_node(
        self,
        node: dict[str, Any],
        *,
        page_url: str,
    ) -> ExtractedJsonLdProduct:
        brand_value = node.get("brand")
        brand: str | None = None
        if isinstance(brand_value, dict):
            brand = self._clean_str(brand_value.get("name"))
        elif isinstance(brand_value, str):
            brand = self._clean_str(brand_value)

        image_urls = self._extract_images(node.get("image"))
        gtin = self._first_str(
            node.get("gtin13"),
            node.get("gtin12"),
            node.get("gtin14"),
            node.get("gtin8"),
            node.get("gtin"),
        )
        specifications = self._extract_additional_properties(node.get("additionalProperty"))
        feature_list = node.get("featureList")
        if feature_list and "features" not in specifications:
            specifications["features"] = feature_list
        warranty = node.get("warranty") or node.get("warrantyPromise")
        if warranty and "warranty" not in specifications:
            if isinstance(warranty, dict):
                w_desc = warranty.get("description") or warranty.get("name")
                dur = warranty.get("durationOfWarranty")
                if isinstance(dur, dict) and dur.get("value"):
                    specifications["warranty"] = f"{dur['value']} {dur.get('unitCode', '')}".strip()
                elif w_desc:
                    specifications["warranty"] = str(w_desc).strip()
            elif isinstance(warranty, str) and warranty.strip():
                specifications["warranty"] = warranty.strip()
        offers = self._extract_offers(node.get("offers"), fallback_url=page_url)

        availability: str | None = None
        if offers:
            availability = self._clean_str(offers[0].get("availability"))

        return ExtractedJsonLdProduct(
            title=self._clean_str(node.get("name")),
            brand=brand,
            description=self._clean_str(node.get("description")),
            product_url=self._clean_str(node.get("url")) or page_url,
            image_urls=image_urls,
            category=self._clean_str(node.get("category")),
            model_number=self._clean_str(node.get("mpn") or node.get("model")),
            sku=self._clean_str(node.get("sku")),
            gtin=gtin,
            availability=availability,
            specifications=specifications,
            offers=offers,
            raw_jsonld=node,
        )

    def _extract_offers(self, raw_offers: Any, *, fallback_url: str) -> list[dict[str, Any]]:
        if raw_offers is None:
            return []
        offer_nodes = raw_offers if isinstance(raw_offers, list) else [raw_offers]
        parsed_offers: list[dict[str, Any]] = []

        for offer in offer_nodes:
            if not isinstance(offer, dict):
                continue
            if self._is_type(offer.get("@type"), "AggregateOffer"):
                nested = offer.get("offers")
                if nested:
                    parsed_offers.extend(self._extract_offers(nested, fallback_url=fallback_url))
                    continue

            price = offer.get("price")
            if price is None:
                price = offer.get("lowPrice")
            if price is None and isinstance(offer.get("priceSpecification"), dict):
                price = offer["priceSpecification"].get("price")

            currency = self._clean_str(offer.get("priceCurrency"))
            if currency is None and isinstance(offer.get("priceSpecification"), dict):
                currency = self._clean_str(offer["priceSpecification"].get("priceCurrency"))

            seller_name: str | None = None
            seller = offer.get("seller")
            if isinstance(seller, dict):
                seller_name = self._clean_str(seller.get("name"))
            elif isinstance(seller, str):
                seller_name = self._clean_str(seller)

            shipping_info: str | None = None
            shipping = offer.get("shippingDetails")
            if isinstance(shipping, dict):
                rate = shipping.get("shippingRate")
                if isinstance(rate, dict) and rate.get("value") is not None:
                    shipping_info = f"{rate.get('value')} {rate.get('currency', '')}".strip()

            parsed_offers.append(
                {
                    "price": price,
                    "currency": currency,
                    "availability": self._clean_str(offer.get("availability")),
                    "url": self._clean_str(offer.get("url")) or fallback_url,
                    "seller_name": seller_name,
                    "shipping_info": shipping_info,
                }
            )
        return parsed_offers

    def _extract_opengraph_fallback(
        self,
        soup: BeautifulSoup,
        *,
        page_url: str,
    ) -> ExtractedJsonLdProduct | None:
        def meta(prop: str) -> str | None:
            tag = soup.find("meta", attrs={"property": prop}) or soup.find(
                "meta", attrs={"name": prop}
            )
            if tag and tag.get("content"):
                return self._clean_str(str(tag["content"]))
            return None

        title = meta("og:title")
        if not title:
            return None

        og_type = meta("og:type")
        price_amount = meta("product:price:amount")
        price_currency = meta("product:price:currency")
        if og_type != "product" and price_amount is None:
            return None

        image = meta("og:image")
        offers: list[dict[str, Any]] = []
        if price_amount is not None and price_currency is not None:
            offers.append(
                {
                    "price": price_amount,
                    "currency": price_currency,
                    "availability": meta("product:availability"),
                    "url": meta("og:url") or page_url,
                    "seller_name": meta("og:site_name"),
                    "shipping_info": None,
                }
            )

        return ExtractedJsonLdProduct(
            title=title,
            brand=meta("product:brand"),
            description=meta("og:description"),
            product_url=meta("og:url") or page_url,
            image_urls=[image] if image else [],
            offers=offers,
            raw_jsonld={"source": "opengraph"},
        )

    @staticmethod
    def _extract_images(raw_image: Any) -> list[str]:
        if isinstance(raw_image, str):
            cleaned = SchemaExtractor._clean_str(raw_image)
            return [cleaned] if cleaned else []
        if isinstance(raw_image, dict):
            url = SchemaExtractor._clean_str(raw_image.get("url") or raw_image.get("contentUrl"))
            return [url] if url else []
        if isinstance(raw_image, list):
            urls: list[str] = []
            for item in raw_image:
                urls.extend(SchemaExtractor._extract_images(item))
            return urls
        return []

    @staticmethod
    def _extract_additional_properties(raw_props: Any) -> dict[str, Any]:
        if not isinstance(raw_props, list):
            return {}
        specs: dict[str, Any] = {}
        for item in raw_props:
            if not isinstance(item, dict):
                continue
            name = SchemaExtractor._clean_str(item.get("name"))
            value = item.get("value")
            if name and value is not None:
                specs[name] = value
        return specs

    @staticmethod
    def _clean_str(value: Any) -> str | None:
        if value is None:
            return None
        cleaned = str(value).strip()
        return cleaned or None

    @staticmethod
    def _first_str(*values: Any) -> str | None:
        for val in values:
            cleaned = SchemaExtractor._clean_str(val)
            if cleaned:
                return cleaned
        return None
