"""Core Phase 8 multi-source connector contracts, lifecycle states, and provenance types."""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from app.collectors.base import ExtractedProductCandidate, RawEvidencePayload
from app.collectors.http.client import AsyncHttpCollectionClient
from app.proxy.config import ProxyEndpoint


class ConnectorCategory(StrEnum):
    """Supported functional connector categories across CompeteX Phase 8."""

    PRODUCT_CATALOG = "product_catalog"
    SEARCH_SHOPPING = "search_shopping"
    MERCHANT_FEED = "merchant_feed"
    REVIEW_INTELLIGENCE = "review_intelligence"
    CURRENCY_GEO = "currency_geo"


class ConnectorLifecycleState(StrEnum):
    """Strict operational lifecycle states; never treat unverified credentials as ACTIVE."""

    NOT_CONFIGURED = "NOT_CONFIGURED"
    CONFIGURED = "CONFIGURED"
    AUTHENTICATION_REQUIRED = "AUTHENTICATION_REQUIRED"
    PERMISSION_REQUIRED = "PERMISSION_REQUIRED"
    ACTIVE = "ACTIVE"
    DEGRADED = "DEGRADED"
    RATE_LIMITED = "RATE_LIMITED"
    DISABLED = "DISABLED"
    ERROR = "ERROR"


class MatchClassification(StrEnum):
    """Cross-source product entity equivalence classifications."""

    EXACT_MATCH = "EXACT_MATCH"
    STRONG_MATCH = "STRONG_MATCH"
    POSSIBLE_MATCH = "POSSIBLE_MATCH"
    UNVERIFIED = "UNVERIFIED"
    REJECTED = "REJECTED"


class AvailabilityState(StrEnum):
    """Honest market, product, or provider data availability classification."""

    AVAILABLE = "AVAILABLE"
    PARTIALLY_AVAILABLE = "PARTIALLY_AVAILABLE"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"
    UNAVAILABLE = "UNAVAILABLE"
    STALE = "STALE"
    PERMISSION_REQUIRED = "PERMISSION_REQUIRED"


class ProvenanceOrigin(StrEnum):
    """Explicit epistemic distinction for every datum ingested or derived."""

    DIRECTLY_OBSERVED = "directly_observed"
    PROVIDER_SUPPLIED = "provider_supplied"
    MERCHANT_SUBMITTED = "merchant_submitted"
    USER_PROVIDED = "user_provided"
    NORMALIZED = "normalized"
    CALCULATED = "calculated"
    AI_INTERPRETED = "ai_interpreted"


@dataclass(frozen=True, slots=True)
class ConnectorDescriptor:
    """Static metadata describing a registered data provider connector."""

    connector_key: str
    provider_name: str
    name: str
    category: ConnectorCategory
    base_url: str
    documentation_url: str
    supported_countries: tuple[str, ...]
    supported_data_categories: tuple[str, ...]
    auth_requirements: tuple[str, ...]
    permission_requirements: str
    rate_limit_rpm: int
    available_fields: tuple[str, ...]
    default_freshness_sla_hours: int = 24
    requires_target_url: bool = False
    supports_reviews: bool = False
    supports_individual_reviews: bool = False
    legacy_source_key: str | None = None
    domain_restrictions: str = ""
    license_notes: str = ""
    version: str = "1.0.0"

    def to_dict(self) -> dict[str, Any]:
        """Serialize connector descriptor cleanly without sensitive fields."""
        return {
            "connector_key": self.connector_key,
            "provider_name": self.provider_name,
            "name": self.name,
            "category": self.category.value,
            "base_url": self.base_url,
            "documentation_url": self.documentation_url,
            "supported_countries": list(self.supported_countries),
            "supported_data_categories": list(self.supported_data_categories),
            "auth_requirements": list(self.auth_requirements),
            "permission_requirements": self.permission_requirements,
            "rate_limit_rpm": self.rate_limit_rpm,
            "available_fields": list(self.available_fields),
            "default_freshness_sla_hours": self.default_freshness_sla_hours,
            "requires_target_url": self.requires_target_url,
            "supports_reviews": self.supports_reviews,
            "supports_individual_reviews": self.supports_individual_reviews,
            "legacy_source_key": self.legacy_source_key,
            "domain_restrictions": self.domain_restrictions,
            "license_notes": self.license_notes,
            "version": self.version,
        }


@dataclass(frozen=True, slots=True)
class ConnectorHealthResult:
    """Outcome of testing connectivity, credentials, or permission assertions."""

    lifecycle_state: ConnectorLifecycleState
    healthy: bool
    message: str
    latency_ms: int | None = None
    http_status: int | None = None
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class NormalizedReviewRecord:
    """Normalized customer review or rating aggregate preserving licensing boundaries."""

    external_review_id: str
    product_external_id: str | None
    product_title: str | None
    rating: Decimal | None
    rating_scale_max: Decimal = Decimal("5")
    review_text: str | None = None
    review_title: str | None = None
    reviewed_at: datetime | None = None
    verified_purchase: bool | None = None
    language: str | None = None
    source_url: str = ""
    text_access_permitted: bool = False
    is_aggregate_only: bool = False
    aggregate_review_count: int | None = None
    consent_metadata: dict[str, Any] = field(default_factory=dict)
    provenance_origin: ProvenanceOrigin = ProvenanceOrigin.PROVIDER_SUPPLIED
    raw_payload: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ConnectorCollectOutput:
    """Structured output returned by any Phase 8 ConnectorAdapter synchronization."""

    products: list[ExtractedProductCandidate] = field(default_factory=list)
    reviews: list[NormalizedReviewRecord] = field(default_factory=list)
    evidence: list[RawEvidencePayload] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    provider_metadata: dict[str, Any] = field(default_factory=dict)
    provenance_origin: ProvenanceOrigin = ProvenanceOrigin.PROVIDER_SUPPLIED
    rate_limited: bool = False


class ConnectorAdapter(ABC):
    """Unified Phase 8 provider adapter contract."""

    descriptor: ConnectorDescriptor

    @abstractmethod
    async def test_connection(
        self,
        *,
        settings_payload: dict[str, Any],
        credentials: dict[str, str],
        http_client: AsyncHttpCollectionClient,
    ) -> ConnectorHealthResult:
        """Actively verify connector configuration, credentials, and endpoint reachability."""

    @abstractmethod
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
        """Retrieve permitted observations, raw evidence payloads, and provenance."""
