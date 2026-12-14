"""Pydantic schemas for data acquisition sources, jobs, products, prices, and proxies."""

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.collectors.base import CollectionMethod
from app.models.collection_job import CollectionJobStatus
from app.models.product import DataQualityStatus


class ResearchSourceRead(BaseModel):
    """Public metadata for a configured data acquisition source."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    source_key: str
    name: str
    source_type: str
    base_url: str
    supported_countries: list[str]
    supported_methods: list[str]
    requires_proxy: bool
    is_active: bool
    permissions_notes: str | None
    last_collected_at: datetime | None
    created_at: datetime
    updated_at: datetime


class CollectionJobCreate(BaseModel):
    """Payload to initiate a data collection job."""

    organization_id: UUID
    project_id: UUID | None = None
    market_id: UUID | None = None
    country_code: str | None = Field(default=None, min_length=2, max_length=2)
    source_id: UUID | None = None
    source_key: str | None = Field(default=None, min_length=2, max_length=64)
    query: str | None = Field(default=None, max_length=255)
    target_url: str | None = Field(default=None, max_length=1000)
    collection_method: CollectionMethod = CollectionMethod.API
    use_proxy: bool = False
    max_items: int = Field(default=10, ge=1, le=50)
    idempotency_key: str | None = Field(default=None, min_length=4, max_length=128)

    @field_validator("country_code")
    @classmethod
    def normalize_country_code(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().upper()
        return cleaned or None

    @field_validator("query", "target_url", "idempotency_key")
    @classmethod
    def clean_optional_strings(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class CollectionErrorRead(BaseModel):
    """Structured error recorded during a collection job."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    stage: str
    error_code: str
    message: str
    target_url: str | None
    retryable: bool
    details: dict[str, Any] | None
    occurred_at: datetime


class CollectionJobRead(BaseModel):
    """Summary representation of a collection job."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    project_id: UUID | None
    market_id: UUID | None
    source_id: UUID
    source_key: str | None = None
    market_code: str | None = None
    idempotency_key: str | None
    query: str | None
    target_url: str | None
    collection_method: str
    use_proxy: bool
    max_items: int
    status: CollectionJobStatus
    attempts: int
    max_attempts: int
    items_discovered: int
    items_extracted: int
    prices_recorded: int
    errors_count: int
    started_at: datetime | None
    completed_at: datetime | None
    cancelled_at: datetime | None
    error_summary: str | None
    created_at: datetime
    updated_at: datetime


class CollectionJobDetailRead(CollectionJobRead):
    """Detailed collection job response including persisted errors."""

    errors: list[CollectionErrorRead] = Field(default_factory=list)


class ProductVariantRead(BaseModel):
    """Product SKU or edition variant."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    sku: str | None
    gtin: str | None
    title: str
    attributes: dict[str, Any]
    availability: str | None
    variant_url: str | None


class PriceObservationRead(BaseModel):
    """Historical monetary observation preserving original currency."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    product_id: UUID
    variant_id: UUID | None
    market_id: UUID | None
    market_code: str | None = None
    source_id: UUID
    job_id: UUID | None
    price_amount: Decimal
    original_price_amount: Decimal | None
    currency_code: str
    normalized_currency_code: str | None
    normalized_price_amount: Decimal | None
    exchange_rate_used: Decimal | None
    exchange_rate_timestamp: datetime | None
    conversion_status: str
    is_discounted: bool
    tax_included: bool | None
    shipping_info: str | None
    availability: str | None
    data_quality_status: DataQualityStatus
    source_url: str
    observed_at: datetime
    created_at: datetime


class ProductRead(BaseModel):
    """Normalized product record returned in Product Intelligence lists."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    project_id: UUID | None
    competitor_id: UUID | None
    competitor_name: str | None = None
    market_id: UUID | None
    market_code: str | None = None
    source_id: UUID
    source_key: str | None = None
    external_id: str
    title: str
    brand: str | None
    description: str | None
    product_url: str
    image_urls: list[str]
    category: str | None
    model_number: str | None
    sku: str | None
    gtin: str | None
    specifications: dict[str, Any]
    availability: str | None
    data_quality_status: DataQualityStatus
    source_url: str
    collected_at: datetime
    created_at: datetime
    latest_price: PriceObservationRead | None = None


class ProductDetailRead(ProductRead):
    """Full product intelligence detail including variants and raw source fields."""

    variants: list[ProductVariantRead] = Field(default_factory=list)
    raw_attributes: dict[str, Any] = Field(default_factory=dict)


class ProxyHealthProbeResult(BaseModel):
    """Outcome of a bounded proxy connectivity check."""

    reachable: bool
    country_code: str | None
    latency_ms: float | None
    status_code: int | None
    error: str | None


class ProxyUsageRead(BaseModel):
    """Sanitized proxy usage counters."""

    requests_total: int
    requests_succeeded: int
    requests_failed: int
    last_error: str | None
    last_checked_at: str | None


class ProxyHealthResponse(BaseModel):
    """Credential-free proxy configuration and health status response."""

    provider: str
    enabled: bool
    configured: bool
    protocol: str
    gateway_host: str
    rotating_port: int
    sticky_port_range: list[int]
    allowed_countries: list[str]
    timeout_seconds: float
    max_retries: int
    max_concurrency: int
    health_status: str
    probe_executed: bool
    checked_at: str
    probe_result: ProxyHealthProbeResult | None
    usage: ProxyUsageRead
