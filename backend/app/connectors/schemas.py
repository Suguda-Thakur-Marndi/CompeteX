"""Pydantic v2 request and response DTOs for Phase 8 Connector Ecosystem APIs."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.connectors.contracts import ConnectorCategory, ConnectorLifecycleState, MatchClassification


class ConnectorRegistryOut(BaseModel):
    """Registered external/legacy connector descriptor & tenant lifecycle rollup."""

    connector_key: str
    provider_name: str
    name: str
    category: ConnectorCategory
    base_url: str
    documentation_url: str | None = None
    supported_countries: list[str] = Field(default_factory=list)
    supported_data_categories: list[str] = Field(default_factory=list)
    capabilities: dict[str, Any] = Field(default_factory=dict)
    auth_requirements: list[str] = Field(default_factory=list)
    permission_requirements: str
    rate_limit_rpm: int
    freshness_sla_hours: int
    requires_target_url: bool = False
    supports_reviews: bool = False
    supports_individual_reviews: bool = False
    license_notes: str = ""
    version: str = "1.0.0"
    org_lifecycle_state: ConnectorLifecycleState = ConnectorLifecycleState.NOT_CONFIGURED
    configured_count: int = 0


class SourcePolicyPayload(BaseModel):
    """Governance policy settings controlling source permission, domains, and retention."""

    permission_granted: bool = False
    permission_evidence_note: str | None = Field(default=None, max_length=1000)
    allowed_domains: list[str] = Field(default_factory=list)
    allowed_countries: list[str] = Field(default_factory=list)
    allowed_categories: list[str] = Field(default_factory=list)
    license_type: str | None = Field(default=None, max_length=120)
    attribution_required: bool = True
    retention_days: int = Field(default=365, ge=1, le=3650)
    respects_robots_txt: bool = True
    proxy_allowed: bool = False


class SourcePolicyOut(SourcePolicyPayload):
    """Persisted governance policy metadata."""

    id: UUID
    connector_key: str
    updated_at: datetime


class ConnectorConfigurationCreateRequest(BaseModel):
    """Create a tenant-scoped connector configuration with encrypted credentials."""

    organization_id: UUID | None = None
    connector_key: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=2, max_length=160)
    market_id: UUID | None = None
    enabled: bool = True
    config_settings: dict[str, Any] = Field(default_factory=dict)
    credentials: dict[str, str] = Field(default_factory=dict)
    allowed_domains: list[str] = Field(default_factory=list)
    custom_rate_limit_rpm: int | None = Field(default=None, ge=1, le=600)
    freshness_window_hours: int = Field(default=24, ge=1, le=720)
    policy: SourcePolicyPayload | None = None


class ConnectorConfigurationUpdateRequest(BaseModel):
    """Partial update of connector configuration, encrypted credentials, or policy."""

    organization_id: UUID | None = None
    name: str | None = Field(default=None, min_length=2, max_length=160)
    market_id: UUID | None = None
    enabled: bool | None = None
    config_settings: dict[str, Any] | None = None
    credentials: dict[str, str] | None = None
    clear_credentials: bool = False
    allowed_domains: list[str] | None = None
    custom_rate_limit_rpm: int | None = Field(default=None, ge=1, le=600)
    freshness_window_hours: int | None = Field(default=None, ge=1, le=720)
    policy: SourcePolicyPayload | None = None


class ConnectorConfigurationOut(BaseModel):
    """Tenant connector configuration summary; never returns plaintext secrets."""

    id: UUID
    organization_id: UUID
    connector_key: str
    research_source_id: UUID | None = None
    market_id: UUID | None = None
    name: str
    enabled: bool
    lifecycle_state: ConnectorLifecycleState
    config_settings: dict[str, Any] = Field(default_factory=dict)
    has_credentials: bool = False
    credential_hint: str | None = None
    allowed_domains: list[str] = Field(default_factory=list)
    custom_rate_limit_rpm: int | None = None
    freshness_window_hours: int
    last_tested_at: datetime | None = None
    last_synced_at: datetime | None = None
    last_error: str | None = None
    policy: SourcePolicyOut | None = None
    created_at: datetime
    updated_at: datetime


class ConnectorHealthCheckOut(BaseModel):
    """Timestamped connectivity and credential verification log entry."""

    id: UUID
    configuration_id: UUID
    status: str
    healthy: bool
    latency_ms: int | None = None
    http_status: int | None = None
    message: str
    details: dict[str, Any] = Field(default_factory=dict)
    checked_at: datetime


class ConnectorSyncTriggerRequest(BaseModel):
    """Trigger a governed manual synchronization against a connector configuration."""

    organization_id: UUID | None = None
    market_id: UUID | None = None
    country_code: str | None = Field(default=None, min_length=2, max_length=8)
    query: str | None = Field(default=None, max_length=255)
    target_url: str | None = Field(default=None, max_length=1000)
    max_items: int = Field(default=20, ge=1, le=100)
    force_refresh: bool = False
    use_proxy: bool = False
    idempotency_key: str | None = Field(default=None, min_length=4, max_length=128)


class ConnectorSyncEventOut(BaseModel):
    """Stage event entry recorded during a connector sync run."""

    id: UUID
    stage: str
    level: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class ConnectorSyncRunOut(BaseModel):
    """Synchronization execution summary with counters and provenance."""

    id: UUID
    organization_id: UUID
    configuration_id: UUID
    collection_job_id: UUID | None = None
    market_id: UUID | None = None
    connector_key: str
    trigger_type: str
    status: str
    idempotency_key: str | None = None
    target_url: str | None = None
    query: str | None = None
    freshness_skipped: bool = False
    items_discovered: int = 0
    items_normalized: int = 0
    prices_recorded: int = 0
    reviews_recorded: int = 0
    matches_created: int = 0
    errors_count: int = 0
    error_summary: str | None = None
    provenance_summary: dict[str, Any] = Field(default_factory=dict)
    started_at: datetime | None = None
    completed_at: datetime | None = None
    cancelled_at: datetime | None = None
    created_at: datetime
    events: list[ConnectorSyncEventOut] = Field(default_factory=list)


class ProductMatchEvaluateRequest(BaseModel):
    """Request to discover candidate cross-source entity matches across organization products."""

    organization_id: UUID | None = None
    limit: int = Field(default=50, ge=1, le=200)


class ProductMatchReviewActionRequest(BaseModel):
    """Human review approval or rejection of a candidate cross-source product match."""

    organization_id: UUID | None = None
    review_status: str = Field(pattern="^(approved|rejected|pending_review)$")
    classification: MatchClassification | None = None
    review_note: str | None = Field(default=None, max_length=1000)


class ProductSummaryBriefOut(BaseModel):
    """Non-sensitive product attributes surfaced inside candidate match review cards."""

    id: UUID
    title: str
    brand: str | None = None
    gtin: str | None = None
    sku: str | None = None
    model_number: str | None = None
    source_id: UUID
    product_url: str


class ProductMatchReviewOut(BaseModel):
    """Cross-source product entity match review record with conflict evidence."""

    id: UUID
    organization_id: UUID
    primary_product_id: UUID
    candidate_product_id: UUID
    classification: str
    review_status: str
    confidence_score: float
    matched_identifiers: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)
    evidence_summary: dict[str, Any] = Field(default_factory=dict)
    methodology: str
    reviewed_by_id: UUID | None = None
    reviewed_at: datetime | None = None
    review_note: str | None = None
    primary_product: ProductSummaryBriefOut | None = None
    candidate_product: ProductSummaryBriefOut | None = None
    created_at: datetime
    updated_at: datetime
