"""Shared data structures and enumerations for the collection pipeline."""

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any
from uuid import UUID

from app.models.product import DataQualityStatus


class CollectionMethod(StrEnum):
    """Supported transport methods for source data acquisition."""

    API = "api"
    HTTP = "http"
    BROWSER = "browser"


@dataclass(slots=True)
class CollectionRequest:
    """Normalized parameters passed to a source connector."""

    organization_id: UUID
    job_id: UUID
    country_code: str
    currency_code: str
    collection_method: CollectionMethod = CollectionMethod.API
    query: str | None = None
    target_url: str | None = None
    max_items: int = 10
    use_proxy: bool = False
    session_id: str | None = None


@dataclass(slots=True)
class RawEvidencePayload:
    """Raw HTTP or browser response payload destined for external evidence storage."""

    source_url: str
    content: bytes
    content_type: str
    http_status: int | None
    captured_at: datetime
    extraction_status: str = "captured"


@dataclass(slots=True)
class ExtractedVariantCandidate:
    """Intermediate product variant record extracted from a source."""

    title: str
    sku: str | None = None
    gtin: str | None = None
    attributes: dict[str, Any] = field(default_factory=dict)
    availability: str | None = None
    variant_url: str | None = None


@dataclass(slots=True)
class ExtractedPriceCandidate:
    """Intermediate price observation preserving original currency and source timestamp."""

    raw_price: Decimal | str | float | int
    currency_code: str
    source_url: str
    observed_at: datetime
    country_code: str | None = None
    raw_original_price: Decimal | str | float | int | None = None
    is_discounted: bool = False
    tax_included: bool | None = None
    shipping_info: str | None = None
    availability: str | None = None
    competitor_name: str | None = None
    competitor_domain: str | None = None
    is_verified_market_price: bool = True
    price_provenance: str | None = None


@dataclass(slots=True)
class ExtractedProductCandidate:
    """Intermediate product record emitted by a source connector before normalization."""

    external_id: str
    title: str
    product_url: str
    source_key: str
    country_code: str
    source_url: str
    collected_at: datetime
    brand: str | None = None
    description: str | None = None
    image_urls: list[str] = field(default_factory=list)
    category: str | None = None
    model_number: str | None = None
    sku: str | None = None
    gtin: str | None = None
    variants: list[ExtractedVariantCandidate] = field(default_factory=list)
    specifications: dict[str, Any] = field(default_factory=dict)
    availability: str | None = None
    prices: list[ExtractedPriceCandidate] = field(default_factory=list)
    competitor_name: str | None = None
    competitor_domain: str | None = None
    raw_attributes: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class SourceStageError:
    """Recoverable or non-fatal stage error captured during source collection."""

    stage: str
    error_code: str
    message: str
    target_url: str | None = None
    retryable: bool = False
    details: dict[str, Any] | None = None


@dataclass(slots=True)
class SourceCollectionResult:
    """Structured result returned by a source connector execution."""

    products: list[ExtractedProductCandidate] = field(default_factory=list)
    evidence: list[RawEvidencePayload] = field(default_factory=list)
    errors: list[SourceStageError] = field(default_factory=list)
    items_discovered: int = 0


@dataclass(slots=True)
class ValidationReport:
    """Outcome of product or price validation."""

    status: DataQualityStatus
    is_valid: bool
    issues: list[str] = field(default_factory=list)
