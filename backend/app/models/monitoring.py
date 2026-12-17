"""ORM models for Phase 5 continuous monitoring, change detection, alerts, and notifications."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class MonitoringFrequency(StrEnum):
    """Supported execution cadences for continuous competitive monitoring."""

    HOURLY = "hourly"
    EVERY_6H = "every_6h"
    EVERY_12H = "every_12h"
    DAILY = "daily"
    WEEKLY = "weekly"
    MANUAL = "manual"


class MonitoringTargetType(StrEnum):
    """Target entities covered by a monitoring configuration."""

    COMPETITOR = "competitor"
    PRODUCT = "product"
    PRODUCT_MATCH = "product_match"
    MARKET = "market"
    SOURCE_CATALOG = "source_catalog"


class MonitoringExecutionStatus(StrEnum):
    """Lifecycle states for a single monitoring run."""

    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    PARTIALLY_COMPLETED = "partially_completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ChangeCategory(StrEnum):
    """Deterministic change detection categories."""

    PRICING = "pricing"
    AVAILABILITY = "availability"
    PRODUCT = "product"
    CATALOG = "catalog"
    DATA_QUALITY = "data_quality"


class AlertSeverity(StrEnum):
    """Transparent deterministic alert severity tiers."""

    INFORMATIONAL = "informational"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class AlertStatus(StrEnum):
    """Alert triage workflow states."""

    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    RESOLVED = "resolved"


class NotificationChannel(StrEnum):
    """Supported notification channels."""

    IN_APP = "in_app"
    EMAIL = "email"


class NotificationDeliveryStatus(StrEnum):
    """Notification delivery status values."""

    PENDING = "pending"
    DELIVERED = "delivered"
    FAILED = "failed"
    UNAVAILABLE = "unavailable"
    SUPPRESSED_QUIET_HOURS = "suppressed_quiet_hours"
    DIGEST_QUEUED = "digest_queued"


class MonitoringConfiguration(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Persistent configuration and distributed schedule lock for continuous monitoring."""

    __tablename__ = "monitoring_configurations"
    __table_args__ = (
        UniqueConstraint("organization_id", "name", name="uq_monitoring_config_org_name"),
        Index("ix_mon_cfg_org_enabled_next", "organization_id", "enabled", "next_run_at"),
        Index("ix_mon_cfg_due_scan", "enabled", "status", "next_run_at"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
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
        index=True,
        nullable=True,
    )

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    target_type: Mapped[str] = mapped_column(String(32), nullable=False)
    target_identifiers: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    selected_sources: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    frequency: Mapped[str] = mapped_column(
        String(32), default=MonitoringFrequency.DAILY.value, nullable=False
    )
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False)
    auto_research_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    timeout_seconds: Mapped[int] = mapped_column(Integer, default=180, nullable=False)
    max_retries: Mapped[int] = mapped_column(Integer, default=2, nullable=False)

    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)

    lock_owner: Mapped[str | None] = mapped_column(String(128), nullable=True)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    lock_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    executions: Mapped[list[MonitoringExecution]] = relationship(
        back_populates="configuration",
        cascade="all, delete-orphan",
    )
    checkpoints: Mapped[list[MonitoringCheckpoint]] = relationship(
        back_populates="configuration",
        cascade="all, delete-orphan",
    )


class MonitoringExecution(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Execution run record tying monitoring triggers cleanly to collections and changes."""

    __tablename__ = "monitoring_executions"
    __table_args__ = (
        Index("ix_mon_exec_org_created", "organization_id", "created_at"),
        Index("ix_mon_exec_cfg_status", "monitoring_config_id", "status"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    monitoring_config_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("monitoring_configurations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(32), default=MonitoringExecutionStatus.QUEUED.value, nullable=False
    )
    trigger_mode: Mapped[str] = mapped_column(String(32), default="scheduled", nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=2, nullable=False)

    collection_job_ids: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    changes_detected_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    alerts_generated_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    research_triggered_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    source_health: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)

    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    configuration: Mapped[MonitoringConfiguration] = relationship(back_populates="executions")


class MonitoringCheckpoint(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Latest verified observation baseline per monitored target for deterministic diffing."""

    __tablename__ = "monitoring_checkpoints"
    __table_args__ = (
        UniqueConstraint(
            "monitoring_config_id",
            "target_key",
            name="uq_mon_checkpoint_cfg_target",
        ),
        Index("ix_mon_ckpt_org_cfg", "organization_id", "monitoring_config_id"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    monitoring_config_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("monitoring_configurations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    target_key: Mapped[str] = mapped_column(String(255), nullable=False)
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )

    last_price_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    last_original_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    last_currency_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    last_is_discounted: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    last_availability: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_title: Mapped[str | None] = mapped_column(String(500), nullable=True)
    last_description_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_specs_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_specs_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    last_variants_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_catalog_ids: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    last_match_confidence: Mapped[Decimal | None] = mapped_column(Numeric(4, 3), nullable=True)
    last_price_position_rank: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_source_status: Mapped[str] = mapped_column(String(32), default="ok", nullable=False)

    last_observation_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    last_observed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    source_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    evidence_ref: Mapped[str | None] = mapped_column(String(500), nullable=True)

    configuration: Mapped[MonitoringConfiguration] = relationship(back_populates="checkpoints")


class DetectedChange(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Immutable audited competitive change derived strictly from persisted evidence."""

    __tablename__ = "detected_changes"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "change_fingerprint",
            name="uq_detected_change_org_fingerprint",
        ),
        Index("ix_detected_change_org_cat_ts", "organization_id", "change_category", "detected_at"),
        Index("ix_detected_change_org_sev", "organization_id", "severity", "detected_at"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    monitoring_config_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("monitoring_configurations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    monitoring_execution_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("monitoring_executions.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )

    target_id: Mapped[str] = mapped_column(String(255), nullable=False)
    target_type: Mapped[str] = mapped_column(String(32), nullable=False)
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    competitor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("competitors.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    market_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("markets.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )

    change_category: Mapped[str] = mapped_column(String(32), nullable=False)
    change_type: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(32), nullable=False)

    previous_value: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    new_value: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    absolute_diff: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    percentage_diff: Mapped[Decimal | None] = mapped_column(Numeric(9, 2), nullable=True)
    currency_code: Mapped[str | None] = mapped_column(String(8), nullable=True)

    fx_source: Mapped[str | None] = mapped_column(String(160), nullable=True)
    exchange_rate_used: Mapped[Decimal | None] = mapped_column(Numeric(18, 8), nullable=True)
    exchange_rate_timestamp: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    exchange_rate_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    fx_rate_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    fx_provider_key: Mapped[str | None] = mapped_column(String(64), nullable=True)

    source_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    evidence_ref: Mapped[str | None] = mapped_column(String(500), nullable=True)
    observation_timestamp: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    confidence: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    verification_status: Mapped[str] = mapped_column(String(32), default="verified", nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    change_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)


class AlertRule(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Configurable tenant alert thresholds, comparison methods, and cooldown settings."""

    __tablename__ = "alert_rules"
    __table_args__ = (
        UniqueConstraint("organization_id", "rule_name", name="uq_alert_rule_org_name"),
        Index("ix_alert_rules_org_enabled_cat", "organization_id", "enabled", "change_category"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    monitoring_config_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("monitoring_configurations.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    rule_name: Mapped[str] = mapped_column(String(200), nullable=False)
    target_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    target_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    change_category: Mapped[str] = mapped_column(String(32), nullable=False)
    change_type: Mapped[str | None] = mapped_column(String(64), nullable=True)

    threshold_value: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    comparison_method: Mapped[str] = mapped_column(String(32), default="changed", nullable=False)
    severity_override: Mapped[str | None] = mapped_column(String(32), nullable=True)
    cooldown_minutes: Mapped[int] = mapped_column(Integer, default=60, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    auto_trigger_research: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    notification_channels: Mapped[list[str]] = mapped_column(
        JSON, default=lambda: ["in_app"], nullable=False
    )


class AlertEvent(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Materialized alert instance with grouping, cooldown suppression, and triage audit."""

    __tablename__ = "alert_events"
    __table_args__ = (
        Index("ix_alert_events_org_status_ts", "organization_id", "status", "triggered_at"),
        Index("ix_alert_events_org_group_ts", "organization_id", "alert_group_key", "triggered_at"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    alert_rule_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("alert_rules.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    monitoring_config_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("monitoring_configurations.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    detected_change_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("detected_changes.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    research_execution_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("research_executions.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )

    alert_group_key: Mapped[str] = mapped_column(String(255), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default=AlertStatus.OPEN.value, nullable=False)
    suppressed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    triggered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    acknowledged_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolution_note: Mapped[str | None] = mapped_column(Text, nullable=True)


class NotificationPreference(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Per-user, per-organization channel preferences, quiet hours, and digest options."""

    __tablename__ = "notification_preferences"
    __table_args__ = (
        UniqueConstraint("organization_id", "user_id", name="uq_notif_pref_org_user"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    in_app_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    email_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    min_severity: Mapped[str] = mapped_column(
        String(32), default=AlertSeverity.LOW.value, nullable=False
    )
    quiet_hours_start: Mapped[str | None] = mapped_column(String(5), nullable=True)
    quiet_hours_end: Mapped[str | None] = mapped_column(String(5), nullable=True)
    timezone: Mapped[str] = mapped_column(String(64), default="UTC", nullable=False)
    daily_digest_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    daily_digest_hour_utc: Mapped[int] = mapped_column(Integer, default=8, nullable=False)
    immediate_high_priority: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    email_address_override: Mapped[str | None] = mapped_column(String(320), nullable=True)
    last_digest_sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class NotificationDelivery(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Auditable notification dispatch, retry status, and in-app read ledger."""

    __tablename__ = "notification_deliveries"
    __table_args__ = (
        Index("ix_notif_deliv_org_user_read", "organization_id", "user_id", "is_read"),
        Index("ix_notif_deliv_retry", "delivery_status", "next_retry_at"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=True,
    )
    alert_event_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("alert_events.id", ondelete="CASCADE"),
        index=True,
        nullable=True,
    )

    channel: Mapped[str] = mapped_column(String(32), nullable=False)
    recipient: Mapped[str] = mapped_column(String(320), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(String(32), nullable=False)

    is_read: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    delivery_status: Mapped[str] = mapped_column(
        String(32), default=NotificationDeliveryStatus.PENDING.value, nullable=False
    )
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
