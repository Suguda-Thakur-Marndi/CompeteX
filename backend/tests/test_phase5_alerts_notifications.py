"""Tests for Phase 5 AlertEngine thresholds/cooldowns & NotificationDispatcher channels."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from app.core.security import hash_password
from app.models.membership import OrganizationMembership, OrganizationRole
from app.models.monitoring import (
    AlertRule,
    AlertStatus,
    DetectedChange,
    MonitoringConfiguration,
    NotificationChannel,
    NotificationDelivery,
    NotificationDeliveryStatus,
    NotificationPreference,
)
from app.models.organization import Organization
from app.models.user import User
from app.monitoring.alerts.engine import AlertEngine
from app.notifications.provider import (
    BaseEmailProvider,
    DisabledEmailProvider,
    EmailPayload,
    EmailSendResult,
)
from app.notifications.service import NotificationDispatcher, is_in_quiet_hours
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


class _FlakyEmailProvider(BaseEmailProvider):
    """Test double email provider failing once before succeeding cleanly."""

    def __init__(self, *, fail_first: bool = True) -> None:
        self.calls: list[EmailPayload] = []
        self._fail_first = fail_first

    def is_configured(self) -> bool:
        return True

    def provider_name(self) -> str:
        return "test_smtp"

    async def send(self, payload: EmailPayload) -> EmailSendResult:
        self.calls.append(payload)
        if self._fail_first and len(self.calls) == 1:
            return EmailSendResult(status="failed", error="Temporary SMTP 421")
        return EmailSendResult(status="delivered")


async def _seed_alert_org(
    session: AsyncSession,
) -> tuple[Organization, User, MonitoringConfiguration]:
    user = User(
        email=f"alerts-{uuid4().hex[:8]}@competex.test",
        full_name="Alert Manager",
        password_hash=hash_password("StrongPassword!123"),
        is_active=True,
    )
    session.add(user)
    await session.flush()

    org = Organization(
        name=f"Alerts Org {uuid4().hex[:5]}",
        slug=f"alerts-org-{uuid4().hex[:8]}",
        owner_id=user.id,
    )
    session.add(org)
    await session.flush()
    session.add(
        OrganizationMembership(
            organization_id=org.id,
            user_id=user.id,
            role=OrganizationRole.OWNER,
        )
    )
    cfg = MonitoringConfiguration(
        organization_id=org.id,
        created_by_id=user.id,
        name="Rule Test Watch",
        target_type="product",
        target_identifiers=[],
        selected_sources=[],
        frequency="daily",
        enabled=True,
        status="active",
    )
    session.add(cfg)
    await session.commit()
    return org, user, cfg


@pytest.mark.asyncio
async def test_alert_thresholds_cooldown_suppression_and_triage(db_session: AsyncSession) -> None:
    org, user, cfg = await _seed_alert_org(db_session)
    rule = AlertRule(
        organization_id=org.id,
        monitoring_config_id=cfg.id,
        created_by_id=user.id,
        rule_name="Major Price Drop >= 10%",
        change_category="pricing",
        comparison_method="pct_drop_gte",
        threshold_value=Decimal("10.0000"),
        cooldown_minutes=60,
        enabled=True,
        notification_channels=["in_app", "email"],
    )
    db_session.add(rule)
    await db_session.flush()

    now = datetime(2026, 12, 14, 10, 0, tzinfo=UTC)
    small_drop = DetectedChange(
        organization_id=org.id,
        monitoring_config_id=cfg.id,
        target_id="prod-1",
        target_type="product",
        change_category="pricing",
        change_type="price_decreased",
        severity="medium",
        percentage_diff=Decimal("-5.00"),
        detected_at=now,
        confidence=Decimal("0.980"),
        verification_status="verified",
        summary="Small 5% drop",
        change_fingerprint=uuid4().hex,
    )
    major_drop_1 = DetectedChange(
        organization_id=org.id,
        monitoring_config_id=cfg.id,
        target_id="prod-1",
        target_type="product",
        change_category="pricing",
        change_type="price_decreased",
        severity="high",
        percentage_diff=Decimal("-15.00"),
        detected_at=now,
        confidence=Decimal("0.980"),
        verification_status="verified",
        summary="Major 15% drop",
        change_fingerprint=uuid4().hex,
    )
    major_drop_2_within_cooldown = DetectedChange(
        organization_id=org.id,
        monitoring_config_id=cfg.id,
        target_id="prod-1",
        target_type="product",
        change_category="pricing",
        change_type="price_decreased",
        severity="high",
        percentage_diff=Decimal("-18.00"),
        detected_at=now + timedelta(minutes=15),
        confidence=Decimal("0.980"),
        verification_status="verified",
        summary="Follow-up 18% drop inside cooldown",
        change_fingerprint=uuid4().hex,
    )
    db_session.add_all([small_drop, major_drop_1, major_drop_2_within_cooldown])
    await db_session.commit()

    engine = AlertEngine()
    # 5% drop must NOT fire
    assert await engine.evaluate_changes(db_session, changes=[small_drop], now=now) == []

    # 15% drop fires 1 alert
    alerts = await engine.evaluate_changes(db_session, changes=[major_drop_1], now=now)
    assert len(alerts) == 1
    first_alert = alerts[0]
    assert first_alert.status == AlertStatus.OPEN.value
    assert first_alert.suppressed_count == 0

    # 18% drop inside 60m cooldown must NOT create duplicate alert; increments suppressed_count!
    suppressed = await engine.evaluate_changes(
        db_session,
        changes=[major_drop_2_within_cooldown],
        now=now + timedelta(minutes=15),
    )
    assert suppressed == []
    await db_session.refresh(first_alert)
    assert first_alert.suppressed_count == 1

    # Acknowledge -> Resolve lifecycle
    await engine.acknowledge_alert(db_session, alert=first_alert, user_id=user.id)
    assert first_alert.status == AlertStatus.ACKNOWLEDGED.value
    assert first_alert.acknowledged_by_id == user.id

    await engine.resolve_alert(
        db_session,
        alert=first_alert,
        user_id=user.id,
        resolution_note="Matched competitor price",
    )
    assert first_alert.status == AlertStatus.RESOLVED.value
    assert first_alert.resolution_note == "Matched competitor price"


@pytest.mark.asyncio
async def test_notification_dispatcher_unavailable_email_retries_quiet_hours_and_digest(
    db_session: AsyncSession,
) -> None:
    org, user, cfg = await _seed_alert_org(db_session)
    pref = NotificationPreference(
        organization_id=org.id,
        user_id=user.id,
        in_app_enabled=True,
        email_enabled=True,
        min_severity="low",
        quiet_hours_start="22:00",
        quiet_hours_end="07:00",
        timezone="UTC",
        daily_digest_enabled=False,
        daily_digest_hour_utc=8,
        immediate_high_priority=True,
    )
    ch = DetectedChange(
        organization_id=org.id,
        monitoring_config_id=cfg.id,
        target_id="prod-x",
        target_type="product",
        change_category="availability",
        change_type="product_became_unavailable",
        severity="high",
        detected_at=datetime(2026, 12, 14, 12, 0, tzinfo=UTC),
        confidence=Decimal("0.980"),
        verification_status="verified",
        summary="Product out of stock",
        change_fingerprint=uuid4().hex,
    )
    db_session.add_all([pref, ch])
    await db_session.flush()

    alerts = await AlertEngine().evaluate_changes(
        db_session, changes=[ch], now=datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
    )
    assert len(alerts) == 1

    # 1. Disabled email provider must explicitly record 'unavailable' (not 'delivered')
    disabled_disp = NotificationDispatcher(email_provider=DisabledEmailProvider())
    deliveries = await disabled_disp.dispatch_alerts(
        db_session, alerts=alerts, now=datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
    )
    by_chan = {d.channel: d for d in deliveries}
    assert by_chan[NotificationChannel.IN_APP.value].delivery_status == "delivered"
    assert (
        by_chan[NotificationChannel.EMAIL.value].delivery_status
        == NotificationDeliveryStatus.UNAVAILABLE.value
    )

    # Repeating dispatch for same alert must NOT create duplicate notifications
    dup_deliveries = await disabled_disp.dispatch_alerts(
        db_session, alerts=alerts, now=datetime(2026, 12, 14, 12, 1, tzinfo=UTC)
    )
    assert dup_deliveries == []

    # 2. Retry flow with flaky email provider + quiet hours + daily digest
    assert is_in_quiet_hours(datetime(2026, 12, 14, 23, 30, tzinfo=UTC), "22:00", "07:00", "UTC")
    assert not is_in_quiet_hours(datetime(2026, 12, 14, 12, 0, tzinfo=UTC), "22:00", "07:00", "UTC")

    ch2 = DetectedChange(
        organization_id=org.id,
        monitoring_config_id=cfg.id,
        target_id="prod-y",
        target_type="product",
        change_category="availability",
        change_type="product_became_unavailable",
        severity="high",
        detected_at=datetime(2026, 12, 14, 12, 0, tzinfo=UTC),
        confidence=Decimal("0.980"),
        verification_status="verified",
        summary="Product Y stockout",
        change_fingerprint=uuid4().hex,
    )
    db_session.add(ch2)
    await db_session.flush()
    alerts2 = await AlertEngine().evaluate_changes(
        db_session, changes=[ch2], now=datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
    )
    flaky = _FlakyEmailProvider(fail_first=True)
    flaky_disp = NotificationDispatcher(email_provider=flaky, max_attempts=3)
    res2 = await flaky_disp.dispatch_alerts(
        db_session, alerts=alerts2, now=datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
    )
    email_row = next(r for r in res2 if r.channel == NotificationChannel.EMAIL.value)
    assert email_row.delivery_status == NotificationDeliveryStatus.FAILED.value
    await db_session.commit()

    retried = await flaky_disp.retry_failed_deliveries(
        db_session, now=datetime(2026, 12, 14, 12, 10, tzinfo=UTC)
    )
    assert retried == 1
    await db_session.refresh(email_row)
    assert email_row.delivery_status == NotificationDeliveryStatus.DELIVERED.value
    assert email_row.attempt_count == 2

    # 3. Daily digest batches medium alert cleanly during day & delivers once
    pref.daily_digest_enabled = True
    ch3 = DetectedChange(
        organization_id=org.id,
        monitoring_config_id=cfg.id,
        target_id="prod-z",
        target_type="product",
        change_category="product",
        change_type="product_specifications_changed",
        severity="medium",
        detected_at=datetime(2026, 12, 14, 7, 0, tzinfo=UTC),
        confidence=Decimal("0.960"),
        verification_status="verified",
        summary="Specs modified on Z",
        change_fingerprint=uuid4().hex,
    )
    db_session.add(ch3)
    await db_session.flush()
    rule_prod = AlertRule(
        organization_id=org.id,
        rule_name="Any spec edit",
        change_category="product",
        comparison_method="changed",
        cooldown_minutes=10,
        enabled=True,
        notification_channels=["email"],
    )
    db_session.add(rule_prod)
    await db_session.flush()
    alerts3 = await AlertEngine().evaluate_changes(
        db_session, changes=[ch3], now=datetime(2026, 12, 14, 7, 0, tzinfo=UTC)
    )
    queued_delivs = await flaky_disp.dispatch_alerts(
        db_session, alerts=alerts3, now=datetime(2026, 12, 14, 7, 0, tzinfo=UTC)
    )
    assert queued_delivs[0].delivery_status == NotificationDeliveryStatus.DIGEST_QUEUED.value

    sent_digests = await flaky_disp.send_due_digests(
        db_session, now=datetime(2026, 12, 14, 9, 0, tzinfo=UTC)
    )
    assert sent_digests == 1
    all_delivs = (
        await db_session.execute(
            select(NotificationDelivery).where(NotificationDelivery.id == queued_delivs[0].id)
        )
    ).scalar_one()
    assert all_delivs.delivery_status == NotificationDeliveryStatus.DELIVERED.value
