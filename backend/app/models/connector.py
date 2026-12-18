"""SQLAlchemy ORM models for Phase 8 Multi-Source Connector Ecosystem."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class ConnectorRegistryEntry(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Canonical registry entry describing a registered external/legacy connector."""

    __tablename__ = "connector_registry"

    connector_key: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    provider_name: Mapped[str] = mapped_column(String(120), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str] = mapped_column(String(48), index=True, nullable=False)
    base_url: Mapped[str] = mapped_column(String(500), nullable=False)
    documentation_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    supported_countries: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    supported_data_categories: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    capabilities: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    auth_requirements: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    permission_requirements: Mapped[str] = mapped_column(Text, nullable=False)
    rate_limit_rpm: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    freshness_sla_hours: Mapped[int] = mapped_column(Integer, default=24, nullable=False)
    is_builtin: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true"), nullable=False
    )
    version: Mapped[str] = mapped_column(String(32), default="1.0.0", nullable=False)


class ConnectorConfiguration(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Tenant-scoped connector setup retaining Fernet-encrypted credentials only."""

    __tablename__ = "connector_configurations"
    __table_args__ = (
        UniqueConstraint("organization_id", "name", name="uq_connector_cfg_org_name"),
        Index("ix_connector_cfg_org_key", "organization_id", "connector_key"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    connector_key: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("connector_registry.connector_key", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    research_source_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("research_sources.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    market_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("markets.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    name: Mapped[str] = mapped_column(String(160), nullable=False)
    enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true"), nullable=False
    )
    lifecycle_state: Mapped[str] = mapped_column(
        String(40), default="CONFIGURED", index=True, nullable=False
    )
    config_settings: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    encrypted_credentials: Mapped[str | None] = mapped_column(Text, nullable=True)
    credential_hint: Mapped[str | None] = mapped_column(String(200), nullable=True)
    allowed_domains: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    custom_rate_limit_rpm: Mapped[int | None] = mapped_column(Integer, nullable=True)
    freshness_window_hours: Mapped[int] = mapped_column(Integer, default=24, nullable=False)
    last_tested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    policy: Mapped[SourcePolicy | None] = relationship(
        back_populates="configuration",
        uselist=False,
        cascade="all, delete-orphan",
    )
    health_checks: Mapped[list[ConnectorHealthCheck]] = relationship(
        back_populates="configuration",
        cascade="all, delete-orphan",
        order_by="ConnectorHealthCheck.checked_at.desc()",
    )
    sync_runs: Mapped[list[ConnectorSyncRun]] = relationship(
        back_populates="configuration",
        cascade="all, delete-orphan",
        order_by="ConnectorSyncRun.created_at.desc()",
    )


class SourcePolicy(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Explicit governance policy controlling permissions, allowed domains, and licensing."""

    __tablename__ = "source_policies"
    __table_args__ = (
        UniqueConstraint("configuration_id", name="uq_source_policy_cfg"),
        Index("ix_source_policy_org_key", "organization_id", "connector_key"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    configuration_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("connector_configurations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    connector_key: Mapped[str] = mapped_column(String(64), nullable=False)
    permission_granted: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )
    permission_evidence_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    allowed_domains: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    allowed_countries: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    allowed_categories: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    license_type: Mapped[str | None] = mapped_column(String(120), nullable=True)
    attribution_required: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true"), nullable=False
    )
    retention_days: Mapped[int] = mapped_column(Integer, default=365, nullable=False)
    respects_robots_txt: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true"), nullable=False
    )
    proxy_allowed: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    configuration: Mapped[ConnectorConfiguration] = relationship(back_populates="policy")


class ConnectorHealthCheck(UUIDPrimaryKeyMixin, Base):
    """Timestamped connectivity and credential health check record."""

    __tablename__ = "connector_health_checks"
    __table_args__ = (Index("ix_conn_health_cfg_checked", "configuration_id", "checked_at"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    configuration_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("connector_configurations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    healthy: Mapped[bool] = mapped_column(Boolean, nullable=False)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    checked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    configuration: Mapped[ConnectorConfiguration] = relationship(back_populates="health_checks")


class ConnectorSyncRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Execution ledger for manual, scheduled, and job-backed connector synchronizations."""

    __tablename__ = "connector_sync_runs"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "idempotency_key",
            name="uq_conn_sync_org_idempotency",
        ),
        Index("ix_conn_sync_org_status", "organization_id", "status"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    configuration_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("connector_configurations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    collection_job_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("collection_jobs.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    market_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("markets.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    triggered_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    connector_key: Mapped[str] = mapped_column(String(64), nullable=False)
    trigger_type: Mapped[str] = mapped_column(String(32), default="manual", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="queued", nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    target_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    query: Mapped[str | None] = mapped_column(String(255), nullable=True)
    freshness_skipped: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )

    items_discovered: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    items_normalized: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    prices_recorded: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    reviews_recorded: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    matches_created: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    errors_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    provenance_summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    configuration: Mapped[ConnectorConfiguration] = relationship(back_populates="sync_runs")
    events: Mapped[list[ConnectorSyncEvent]] = relationship(
        back_populates="sync_run",
        cascade="all, delete-orphan",
        order_by="ConnectorSyncEvent.created_at.asc()",
    )


class ConnectorSyncEvent(UUIDPrimaryKeyMixin, Base):
    """Granular stage event recorded during a connector sync run."""

    __tablename__ = "connector_sync_events"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    sync_run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("connector_sync_runs.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    stage: Mapped[str] = mapped_column(String(48), nullable=False)
    level: Mapped[str] = mapped_column(String(24), default="info", nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    sync_run: Mapped[ConnectorSyncRun] = relationship(back_populates="events")


class MarketSourceCoverage(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Materialized per-market, per-connector coverage snapshot for fast Observatory queries."""

    __tablename__ = "market_source_coverage"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "market_id",
            "connector_key",
            name="uq_mkt_src_cov_org_mkt_conn",
        ),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    market_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("markets.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    connector_key: Mapped[str] = mapped_column(String(64), nullable=False)
    availability_state: Mapped[str] = mapped_column(String(32), nullable=False)
    product_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    price_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    review_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    fresh_ratio: Mapped[Decimal] = mapped_column(
        Numeric(5, 4), default=Decimal("0"), nullable=False
    )
    completeness_ratio: Mapped[Decimal] = mapped_column(
        Numeric(5, 4), default=Decimal("0"), nullable=False
    )
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    component_metrics: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    coverage_notes: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)


class ProductMatchReview(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Human-in-the-loop cross-source product entity resolution record preserving conflicts."""

    __tablename__ = "product_match_reviews"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "primary_product_id",
            "candidate_product_id",
            name="uq_prod_match_rev_pair",
        ),
        Index("ix_prod_match_rev_org_status", "organization_id", "review_status"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    primary_product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    candidate_product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    classification: Mapped[str] = mapped_column(String(32), nullable=False)
    review_status: Mapped[str] = mapped_column(
        String(32), default="pending_review", index=True, nullable=False
    )
    confidence_score: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    matched_identifiers: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    conflicts: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    evidence_summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    methodology: Mapped[str] = mapped_column(String(120), nullable=False)
    reviewed_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)


class ReviewObservation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Normalized permitted review or aggregate rating observation with explicit consent flags."""

    __tablename__ = "review_observations"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "source_id",
            "external_review_id",
            name="uq_review_obs_org_src_ext",
        ),
        Index("ix_review_obs_org_prod", "organization_id", "product_id"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    source_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("research_sources.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    configuration_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("connector_configurations.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    sync_run_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("connector_sync_runs.id", ondelete="SET NULL"),
        nullable=True,
    )
    evidence_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("raw_evidence_metadata.id", ondelete="SET NULL"),
        nullable=True,
    )

    external_review_id: Mapped[str] = mapped_column(String(200), nullable=False)
    rating: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    rating_scale_max: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), default=Decimal("5.00"), nullable=False
    )
    review_title: Mapped[str | None] = mapped_column(String(300), nullable=True)
    review_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verified_purchase: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    language: Mapped[str | None] = mapped_column(String(16), nullable=True)
    text_access_permitted: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )
    is_aggregate_only: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )
    aggregate_review_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_url: Mapped[str] = mapped_column(String(1000), nullable=False)
    provenance_origin: Mapped[str] = mapped_column(
        String(32), default="provider_supplied", nullable=False
    )
    consent_metadata: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
