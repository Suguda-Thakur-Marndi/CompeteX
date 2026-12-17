"""Pydantic v2 request and response contracts for Phase 5 monitoring, alerts, and notifications."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.monitoring import (
    AlertSeverity,
    ChangeCategory,
    MonitoringFrequency,
    MonitoringTargetType,
)


class MonitoringConfigCreate(BaseModel):
    """Payload for creating a continuous monitoring configuration."""

    organization_id: UUID
    market_id: UUID | None = None
    name: str = Field(..., min_length=2, max_length=200)
    target_type: MonitoringTargetType
    target_identifiers: list[str] = Field(default_factory=list, max_length=50)
    selected_sources: list[str] = Field(default_factory=list, max_length=20)
    frequency: MonitoringFrequency = MonitoringFrequency.DAILY
    enabled: bool = True
    auto_research_enabled: bool = False
    timeout_seconds: int = Field(default=180, ge=15, le=900)
    max_retries: int = Field(default=2, ge=0, le=5)

    @field_validator("name")
    @classmethod
    def clean_name(cls, v: str) -> str:
        text = v.strip()
        if len(text) < 2:
            raise ValueError("Monitoring name must contain at least 2 characters")
        return text


class MonitoringConfigUpdate(BaseModel):
    """Mutable settings for an existing MonitoringConfiguration."""

    name: str | None = Field(default=None, min_length=2, max_length=200)
    market_id: UUID | None = None
    target_identifiers: list[str] | None = Field(default=None, max_length=50)
    selected_sources: list[str] | None = Field(default=None, max_length=20)
    frequency: MonitoringFrequency | None = None
    enabled: bool | None = None
    auto_research_enabled: bool | None = None
    timeout_seconds: int | None = Field(default=None, ge=15, le=900)
    max_retries: int | None = Field(default=None, ge=0, le=5)


class MonitoringConfigRead(BaseModel):
    """Public summary/detail schema for MonitoringConfiguration (no internal lock secrets)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    market_id: UUID | None = None
    created_by_id: UUID | None = None
    name: str
    target_type: str
    target_identifiers: list[str] = Field(default_factory=list)
    selected_sources: list[str] = Field(default_factory=list)
    frequency: str
    enabled: bool
    status: str
    auto_research_enabled: bool
    timeout_seconds: int
    max_retries: int
    next_run_at: datetime | None = None
    last_run_at: datetime | None = None
    last_success_at: datetime | None = None
    last_error_summary: str | None = None
    is_locked: bool = False
    created_at: datetime
    updated_at: datetime


class MonitoringExecutionRead(BaseModel):
    """Execution telemetry for a single scheduled or manual monitoring run."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    monitoring_config_id: UUID
    status: str
    trigger_mode: str
    attempts: int
    max_attempts: int
    collection_job_ids: list[str] = Field(default_factory=list)
    changes_detected_count: int
    alerts_generated_count: int
    research_triggered_count: int
    source_health: dict[str, Any] = Field(default_factory=dict)
    error_summary: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    cancelled_at: datetime | None = None
    created_at: datetime


class MonitoringCheckpointRead(BaseModel):
    """Latest verified baseline checkpoint persisted for a monitored target."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    monitoring_config_id: UUID
    target_key: str
    product_id: UUID | None = None
    last_price_amount: Decimal | None = None
    last_currency_code: str | None = None
    last_availability: str | None = None
    last_title: str | None = None
    last_source_status: str
    last_observed_at: datetime | None = None
    source_url: str | None = None
    evidence_ref: str | None = None
    updated_at: datetime


class DetectedChangeRead(BaseModel):
    """Serialized immutable DetectedChange event with full provenance."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    monitoring_config_id: UUID
    monitoring_execution_id: UUID | None = None
    target_id: str
    target_type: str
    product_id: UUID | None = None
    competitor_id: UUID | None = None
    market_id: UUID | None = None
    change_category: str
    change_type: str
    severity: str
    previous_value: dict[str, Any] | None = None
    new_value: dict[str, Any] | None = None
    absolute_diff: Decimal | None = None
    percentage_diff: Decimal | None = None
    currency_code: str | None = None
    fx_source: str | None = None
    exchange_rate_used: Decimal | None = None
    exchange_rate_timestamp: datetime | None = None
    exchange_rate_date: date | None = None
    fx_rate_type: str | None = None
    fx_provider_key: str | None = None
    source_url: str | None = None
    evidence_ref: str | None = None
    observation_timestamp: datetime | None = None
    detected_at: datetime
    confidence: Decimal
    verification_status: str
    summary: str
    created_at: datetime


class DetectedChangeListResponse(BaseModel):
    """Paginated DetectedChange query response."""

    organization_id: UUID | None = None
    total_count: int
    limit: int
    offset: int
    changes: list[DetectedChangeRead] = Field(default_factory=list)


class MonitoringDetailRead(BaseModel):
    """Full MonitoringConfiguration view paired with runs, checkpoints, and recent changes."""

    configuration: MonitoringConfigRead
    recent_executions: list[MonitoringExecutionRead] = Field(default_factory=list)
    checkpoints: list[MonitoringCheckpointRead] = Field(default_factory=list)
    recent_changes: list[DetectedChangeRead] = Field(default_factory=list)


class MonitoringHistoryRead(BaseModel):
    """Paginated execution & change timeline for a single monitoring configuration."""

    monitoring_config_id: UUID
    executions: list[MonitoringExecutionRead] = Field(default_factory=list)
    changes: list[DetectedChangeRead] = Field(default_factory=list)


class AlertRuleCreate(BaseModel):
    """Configurable tenant alert threshold & notification rule."""

    organization_id: UUID
    monitoring_config_id: UUID | None = None
    rule_name: str = Field(..., min_length=2, max_length=200)
    target_type: MonitoringTargetType | None = None
    target_id: str | None = Field(default=None, max_length=255)
    change_category: ChangeCategory
    change_type: str | None = Field(default=None, max_length=64)
    threshold_value: Decimal | None = None
    comparison_method: str = Field(default="changed", max_length=32)
    severity_override: AlertSeverity | None = None
    cooldown_minutes: int = Field(default=60, ge=1, le=10080)
    enabled: bool = True
    auto_trigger_research: bool = False
    notification_channels: list[str] = Field(default_factory=lambda: ["in_app"])


class AlertRuleUpdate(BaseModel):
    """Partial update for an existing AlertRule."""

    rule_name: str | None = Field(default=None, min_length=2, max_length=200)
    threshold_value: Decimal | None = None
    comparison_method: str | None = Field(default=None, max_length=32)
    severity_override: AlertSeverity | None = None
    cooldown_minutes: int | None = Field(default=None, ge=1, le=10080)
    enabled: bool | None = None
    auto_trigger_research: bool | None = None
    notification_channels: list[str] | None = None


class AlertRuleRead(BaseModel):
    """Serialized AlertRule configuration."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    monitoring_config_id: UUID | None = None
    rule_name: str
    target_type: str | None = None
    target_id: str | None = None
    change_category: str
    change_type: str | None = None
    threshold_value: Decimal | None = None
    comparison_method: str
    severity_override: str | None = None
    cooldown_minutes: int
    enabled: bool
    auto_trigger_research: bool
    notification_channels: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class AlertEventRead(BaseModel):
    """Materialized AlertEvent record with triage and research trigger provenance."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    alert_rule_id: UUID | None = None
    monitoring_config_id: UUID | None = None
    detected_change_id: UUID
    research_execution_id: UUID | None = None
    alert_group_key: str
    title: str
    summary: str
    severity: str
    status: str
    suppressed_count: int
    triggered_at: datetime
    acknowledged_by_id: UUID | None = None
    acknowledged_at: datetime | None = None
    resolved_by_id: UUID | None = None
    resolved_at: datetime | None = None
    resolution_note: str | None = None


class AlertListResponse(BaseModel):
    """Paginated AlertEvent response."""

    organization_id: UUID | None = None
    total_count: int
    limit: int
    offset: int
    alerts: list[AlertEventRead] = Field(default_factory=list)


class AlertResolveRequest(BaseModel):
    """Optional audit note supplied when resolving an AlertEvent."""

    resolution_note: str | None = Field(default=None, max_length=1000)


class NotificationDeliveryRead(BaseModel):
    """In-app or email notification delivery audit record."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    user_id: UUID | None = None
    alert_event_id: UUID | None = None
    channel: str
    recipient: str
    title: str
    message: str
    severity: str
    is_read: bool
    read_at: datetime | None = None
    delivery_status: str
    attempt_count: int
    max_attempts: int
    next_retry_at: datetime | None = None
    last_error: str | None = None
    delivered_at: datetime | None = None
    created_at: datetime


class NotificationPreferenceRead(BaseModel):
    """Per-user notification preference paired with sanitized email provider status."""

    organization_id: UUID
    user_id: UUID
    in_app_enabled: bool
    email_enabled: bool
    min_severity: str
    quiet_hours_start: str | None = None
    quiet_hours_end: str | None = None
    timezone: str
    daily_digest_enabled: bool
    daily_digest_hour_utc: int
    immediate_high_priority: bool
    email_address_override: str | None = None
    email_provider_configured: bool
    email_provider_name: str
    last_digest_sent_at: datetime | None = None


class NotificationPreferenceUpdate(BaseModel):
    """Update schema for per-user organization notification settings."""

    organization_id: UUID
    in_app_enabled: bool | None = None
    email_enabled: bool | None = None
    min_severity: AlertSeverity | None = None
    quiet_hours_start: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    quiet_hours_end: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    timezone: str | None = Field(default=None, max_length=64)
    daily_digest_enabled: bool | None = None
    daily_digest_hour_utc: int | None = Field(default=None, ge=0, le=23)
    immediate_high_priority: bool | None = None
    email_address_override: str | None = Field(default=None, max_length=320)


class NotificationListResponse(BaseModel):
    """Paginated notification deliveries with unread count & channel availability status."""

    organization_id: UUID | None = None
    total_count: int
    unread_count: int
    limit: int
    offset: int
    email_provider_configured: bool
    email_provider_name: str
    notifications: list[NotificationDeliveryRead] = Field(default_factory=list)


class NotificationReadAllResponse(BaseModel):
    """Response confirming how many notifications were marked read."""

    marked_read_count: int
