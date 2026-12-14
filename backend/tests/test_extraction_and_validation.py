"""Tests for JSON-LD extraction, normalization, currency handling, and validation."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from app.collectors.base import ExtractedPriceCandidate, ExtractedProductCandidate
from app.collectors.extraction.product_extractor import ProductExtractor
from app.collectors.extraction.schema_extractor import SchemaExtractor
from app.collectors.normalization.currency_normalizer import CurrencyNormalizer
from app.collectors.normalization.product_normalizer import ProductNormalizer
from app.collectors.validation.price_validator import PriceValidator
from app.collectors.validation.product_validator import ProductValidator
from app.models.product import DataQualityStatus


def test_schema_extractor_parses_jsonld_graph_and_ignores_malformed_blocks() -> None:
    html = """
    <html>
      <head>
        <script type="application/ld+json">{ broken json </script>
        <script type="application/ld+json">
          {
            "@context": "https://schema.org",
            "@graph": [
              { "@type": "Organization", "name": "Example Store" },
              {
                "@type": "Product",
                "name": "  Studio Headphones M50  ",
                "brand": {"@type": "Brand", "name": "AudioLab"},
                "sku": "AL-M50",
                "gtin13": "0123456789012",
                "additionalProperty": [
                  {"@type": "PropertyValue", "name": "Impedance", "value": "38 Ohm"}
                ],
                "offers": {
                  "@type": "AggregateOffer",
                  "offers": [
                    {
                      "@type": "Offer",
                      "price": "149.00",
                      "priceCurrency": "USD",
                      "availability": "https://schema.org/InStock",
                      "seller": {"@type": "Organization", "name": "AudioLab Direct"}
                    }
                  ]
                }
              }
            ]
          }
        </script>
      </head>
    </html>
    """
    extractor = SchemaExtractor()
    items = extractor.extract_products(html, page_url="https://example.com/m50")
    assert len(items) == 1
    assert items[0].sku == "AL-M50"
    assert items[0].specifications == {"Impedance": "38 Ohm"}
    assert len(items[0].offers) == 1
    assert items[0].offers[0]["currency"] == "USD"

    product_extractor = ProductExtractor(extractor)
    candidates = product_extractor.extract_from_html(
        html,
        page_url="https://example.com/m50",
        source_key="permitted_jsonld",
        country_code="US",
        collected_at=datetime.now(UTC),
    )
    assert len(candidates) == 1
    normalized = ProductNormalizer().normalize(candidates[0])
    assert normalized.title == "Studio Headphones M50"
    assert normalized.availability == "in_stock"
    assert normalized.gtin == "0123456789012"


def test_currency_normalizer_handles_locale_formats_and_no_hardcoded_fx() -> None:
    normalizer = CurrencyNormalizer(target_currency="USD")

    de_price = normalizer.normalize(
        raw_price="€ 1.299,95",
        raw_original_price=None,
        raw_currency="EUR",
        country_code="DE",
    )
    assert de_price.price_amount == Decimal("1299.9500")
    assert de_price.currency_code == "EUR"
    assert de_price.conversion_status == "unavailable"
    assert de_price.normalized_price_amount is None
    assert de_price.exchange_rate_used is None

    in_price = normalizer.normalize(
        raw_price="₹ 1,25,000.50",
        raw_original_price=None,
        raw_currency="₹",
        country_code="IN",
    )
    assert in_price.price_amount == Decimal("125000.5000")
    assert in_price.currency_code == "INR"

    us_price = normalizer.normalize(
        raw_price="$249.99",
        raw_original_price=None,
        raw_currency="USD",
        country_code="US",
    )
    assert us_price.price_amount == Decimal("249.9900")
    assert us_price.conversion_status == "native"
    assert us_price.normalized_price_amount == Decimal("249.9900")


def test_product_and_price_validators_enforce_quality_and_constraints() -> None:
    validator = ProductValidator()
    now = datetime.now(UTC)

    partial_product = ExtractedProductCandidate(
        external_id="sku-1",
        title="Stainless Kettle",
        product_url="https://example.com/kettle",
        source_key="permitted_jsonld",
        country_code="GB",
        source_url="https://example.com/kettle",
        collected_at=now,
    )
    partial_report = validator.validate(partial_product)
    assert partial_report.is_valid is True
    assert partial_report.status == DataQualityStatus.PARTIAL

    invalid_product = ExtractedProductCandidate(
        external_id="sku-2",
        title="Bad URL Item",
        product_url="not-a-url",
        source_key="permitted_jsonld",
        country_code="US",
        source_url="https://example.com/item",
        collected_at=now,
    )
    invalid_report = validator.validate(invalid_product)
    assert invalid_report.is_valid is False
    assert invalid_report.status == DataQualityStatus.INVALID

    price_validator = PriceValidator()
    bad_price = ExtractedPriceCandidate(
        raw_price="-10.00",
        currency_code="USD",
        source_url="https://example.com/item",
        observed_at=now,
        country_code="US",
    )
    bad_report, parsed = price_validator.validate_and_normalize(bad_price, expected_country="US")
    assert bad_report.is_valid is False
    assert parsed is None

    good_price = ExtractedPriceCandidate(
        raw_price="49.99",
        currency_code="GBP",
        source_url="https://example.co.uk/kettle",
        observed_at=now,
        country_code="GB",
    )
    good_report, parsed_good = price_validator.validate_and_normalize(
        good_price,
        expected_country="GB",
    )
    assert good_report.is_valid is True
    assert parsed_good is not None
    assert parsed_good.price_amount == Decimal("49.9900")

    with pytest.raises(ValueError):
        CurrencyNormalizer.parse_decimal_amount("no-digits-here")
