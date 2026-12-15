"""Multi-channel notification service handling preferences, quiet hours, retries, and digests."""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analytics.common import ensure_utc
from app.models.membership import OrganizationMembership
from app.models.monitoring import (
    AlertEvent,
    AlertRule,
    NotificationChannel,
    NotificationDelivery,
    NotificationDeliveryStatus,
    NotificationPreference,
)
from app.models.user import User
from app.monitoring.config import SEVERITY_RANK
from app.notifications.provider import BaseEmailProvider, EmailPayload


class NotificationDispatcher:
    """Routes alert events to in-app and email channels with preference and retry enforcement."""

    def __init__(
        self,
        *,
        email_provider: BaseEmailProvider,
        max_attempts: int = 3,
    ) -> None:
        self.email_provider = email_provider
        self.max_attempts = max(1, max_attempts)

    async def dispatch_alerts(
        self,
        session: AsyncSession,
        *,
        alerts: list[AlertEvent],
        now: datetime | None = None,
    ) -> list[NotificationDelivery]:
        """Deliver alert notifications to eligible organization users cleanly."""
        if not alerts:
            return []

        ref_now = now or datetime.now(UTC)
        org_id = alerts[0].organization_id

        # Load organization members & their user records
        member_stmt = (
            select(OrganizationMembership, User)
            .join(User, User.id == OrganizationMembership.user_id)
            .where(OrganizationMembership.organization_id == org_id, User.is_active.is_(True))
        )
        member_rows = list((await session.execute(member_stmt)).all())
        if not member_rows:
            return []

        pref_stmt = select(NotificationPreference).where(
            NotificationPreference.organization_id == org_id
        )
        prefs_by_user = {
            row.user_id: row for row in (await session.execute(pref_stmt)).scalars().all()
        }

        rule_ids = [a.alert_rule_id for a in alerts if a.alert_rule_id is not None]
        rules_by_id: dict[UUID, AlertRule] = {}
        if rule_ids:
            rule_stmt = select(AlertRule).where(AlertRule.id.in_(rule_ids))
            rules_by_id = {r.id: r for r in (await session.execute(rule_stmt)).scalars().all()}

        deliveries: list[NotificationDelivery] = []
        for alert in alerts:
            rule = rules_by_id.get(alert.alert_rule_id) if alert.alert_rule_id else None
            allowed_channels = (
                list(rule.notification_channels)
                if rule is not None and rule.notification_channels
                else [NotificationChannel.IN_APP.value, NotificationChannel.EMAIL.value]
            )

            for _, user in member_rows:
                pref = prefs_by_user.get(user.id)
                min_sev = pref.min_severity if pref is not None else "low"
                if SEVERITY_RANK.get(alert.severity, 0) < SEVERITY_RANK.get(min_sev, 1):
                    continue

                in_quiet = (
                    is_in_quiet_hours(
                        ref_now,
                        pref.quiet_hours_start,
                        pref.quiet_hours_end,
                        pref.timezone,
                    )
                    if pref is not None
                    else False
                )
                is_high_bypass = (
                    pref.immediate_high_priority if pref is not None else True
                ) and SEVERITY_RANK.get(alert.severity, 0) >= SEVERITY_RANK["high"]
                digest_only = bool(
                    pref is not None and pref.daily_digest_enabled and not is_high_bypass
                )

                # 1. In-App Channel
                in_app_ok = (pref is None or pref.in_app_enabled) and (
                    NotificationChannel.IN_APP.value in allowed_channels
                )
                if in_app_ok and not await self._already_sent(
                    session,
                    alert_event_id=alert.id,
                    channel=NotificationChannel.IN_APP.value,
                    recipient=str(user.id),
                ):
                    status = (
                        NotificationDeliveryStatus.SUPPRESSED_QUIET_HOURS.value
                        if (in_quiet and not is_high_bypass)
                        else NotificationDeliveryStatus.DELIVERED.value
                    )
                    deliv = NotificationDelivery(
                        organization_id=org_id,
                        user_id=user.id,
                        alert_event_id=alert.id,
                        channel=NotificationChannel.IN_APP.value,
                        recipient=str(user.id),
                        title=alert.title,
                        message=alert.summary,
                        severity=alert.severity,
                        is_read=False,
                        delivery_status=status,
                        attempt_count=1,
                        max_attempts=self.max_attempts,
                        delivered_at=ref_now
                        if status == NotificationDeliveryStatus.DELIVERED.value
                        else None,
                    )
                    session.add(deliv)
                    deliveries.append(deliv)

                # 2. Email Channel
                email_ok = bool(pref is not None and pref.email_enabled) and (
                    NotificationChannel.EMAIL.value in allowed_channels
                )
                if email_ok:
                    target_email = (pref.email_address_override or user.email).strip()  # type: ignore[union-attr]
                    if await self._already_sent(
                        session,
                        alert_event_id=alert.id,
                        channel=NotificationChannel.EMAIL.value,
                        recipient=target_email,
                    ):
                        continue

                    if in_quiet and not is_high_bypass:
                        email_deliv = NotificationDelivery(
                            organization_id=org_id,
                            user_id=user.id,
                            alert_event_id=alert.id,
                            channel=NotificationChannel.EMAIL.value,
                            recipient=target_email,
                            title=alert.title,
                            message=alert.summary,
                            severity=alert.severity,
                            is_read=False,
                            delivery_status=(
                                NotificationDeliveryStatus.DIGEST_QUEUED.value
                                if digest_only
                                else NotificationDeliveryStatus.SUPPRESSED_QUIET_HOURS.value
                            ),
                            attempt_count=0,
                            max_attempts=self.max_attempts,
                        )
                        session.add(email_deliv)
                        deliveries.append(email_deliv)
                    elif digest_only:
                        email_deliv = NotificationDelivery(
                            organization_id=org_id,
                            user_id=user.id,
                            alert_event_id=alert.id,
                            channel=NotificationChannel.EMAIL.value,
                            recipient=target_email,
                            title=alert.title,
                            message=alert.summary,
                            severity=alert.severity,
                            is_read=False,
                            delivery_status=NotificationDeliveryStatus.DIGEST_QUEUED.value,
                            attempt_count=0,
                            max_attempts=self.max_attempts,
                        )
                        session.add(email_deliv)
                        deliveries.append(email_deliv)
                    else:
                        res = await self.email_provider.send(
                            EmailPayload(
                                to_email=target_email,
                                subject=(
                                    f"[CompeteX Alert · {alert.severity.upper()}] {alert.title}"
                                ),
                                body_text=(
                                    f"{alert.summary}\n\n"
                                    f"Severity: {alert.severity}\nStatus: {alert.status}"
                                ),
                            )
                        )
                        next_retry = (
                            ref_now + timedelta(minutes=5) if res.status == "failed" else None
                        )
                        email_deliv = NotificationDelivery(
                            organization_id=org_id,
                            user_id=user.id,
                            alert_event_id=alert.id,
                            channel=NotificationChannel.EMAIL.value,
                            recipient=target_email,
                            title=alert.title,
                            message=alert.summary,
                            severity=alert.severity,
                            is_read=False,
                            delivery_status=res.status,
                            attempt_count=1 if res.status != "unavailable" else 0,
                            max_attempts=self.max_attempts,
                            next_retry_at=next_retry,
                            last_error=res.error,
                            delivered_at=ref_now if res.status == "delivered" else None,
                        )
                        session.add(email_deliv)
                        deliveries.append(email_deliv)

        await session.flush()
        return deliveries

    async def retry_failed_deliveries(
        self,
        session: AsyncSession,
        *,
        now: datetime | None = None,
    ) -> int:
        """Retry transient failed email deliveries whose retry backoff elapsed."""
        ref_now = now or datetime.now(UTC)
        stmt = (
            select(NotificationDelivery)
            .where(
                NotificationDelivery.channel == NotificationChannel.EMAIL.value,
                NotificationDelivery.delivery_status == NotificationDeliveryStatus.FAILED.value,
                NotificationDelivery.attempt_count < NotificationDelivery.max_attempts,
                NotificationDelivery.next_retry_at <= ref_now,
            )
            .limit(50)
        )
        rows = list((await session.execute(stmt)).scalars().all())
        retried = 0
        for row in rows:
            res = await self.email_provider.send(
                EmailPayload(
                    to_email=row.recipient,
                    subject=f"[CompeteX Retry · {row.severity.upper()}] {row.title}",
                    body_text=row.message,
                )
            )
            row.attempt_count += 1
            row.delivery_status = res.status
            row.last_error = res.error
            if res.status == "delivered":
                row.delivered_at = ref_now
                row.next_retry_at = None
            elif row.attempt_count < row.max_attempts:
                row.next_retry_at = ref_now + timedelta(minutes=5 * row.attempt_count)
            else:
                row.next_retry_at = None
            retried += 1
        await session.flush()
        return retried

    async def send_due_digests(
        self,
        session: AsyncSession,
        *,
        now: datetime | None = None,
    ) -> int:
        """Deliver due daily notification digests aggregating queued alerts cleanly."""
        ref_now = now or datetime.now(UTC)
        pref_stmt = select(NotificationPreference).where(
            NotificationPreference.daily_digest_enabled.is_(True),
            NotificationPreference.email_enabled.is_(True),
        )
        prefs = list((await session.execute(pref_stmt)).scalars().all())
        sent_count = 0
        for pref in prefs:
            if ref_now.hour < pref.daily_digest_hour_utc:
                continue
            last_sent = ensure_utc(pref.last_digest_sent_at)
            if last_sent is not None and last_sent.date() >= ref_now.date():
                continue

            queued_stmt = (
                select(NotificationDelivery)
                .where(
                    NotificationDelivery.organization_id == pref.organization_id,
                    NotificationDelivery.user_id == pref.user_id,
                    NotificationDelivery.delivery_status
                    == NotificationDeliveryStatus.DIGEST_QUEUED.value,
                )
                .order_by(desc(NotificationDelivery.created_at))
                .limit(50)
            )
            queued = list((await session.execute(queued_stmt)).scalars().all())
            if not queued:
                continue

            user = await session.get(User, pref.user_id)
            target_email = (pref.email_address_override or (user.email if user else "")).strip()
            if not target_email:
                continue

            lines = [f"- [{q.severity.upper()}] {q.title}: {q.message}" for q in queued]
            res = await self.email_provider.send(
                EmailPayload(
                    to_email=target_email,
                    subject=f"[CompeteX Daily Digest] {len(queued)} Competitive Alert(s)",
                    body_text="\n".join(lines),
                )
            )
            for item in queued:
                item.delivery_status = res.status
                item.last_error = res.error
                if res.status == "delivered":
                    item.delivered_at = ref_now
            if res.status == "delivered":
                pref.last_digest_sent_at = ref_now
                sent_count += 1
        await session.flush()
        return sent_count

    @staticmethod
    async def _already_sent(
        session: AsyncSession,
        *,
        alert_event_id: UUID,
        channel: str,
        recipient: str,
    ) -> bool:
        stmt = select(NotificationDelivery.id).where(
            NotificationDelivery.alert_event_id == alert_event_id,
            NotificationDelivery.channel == channel,
            NotificationDelivery.recipient == recipient,
        )
        return (await session.execute(stmt)).scalar_one_or_none() is not None


def is_in_quiet_hours(
    now_utc: datetime,
    start_hhmm: str | None,
    end_hhmm: str | None,
    timezone_name: str = "UTC",
) -> bool:
    """Return True if local time falls inside configured quiet window (supports overnight)."""
    if not start_hhmm or not end_hhmm:
        return False
    start_t = _parse_hhmm(start_hhmm)
    end_t = _parse_hhmm(end_hhmm)
    if start_t is None or end_t is None or start_t == end_t:
        return False

    try:
        tz = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError:
        tz = ZoneInfo("UTC")

    local_t = now_utc.astimezone(tz).time().replace(second=0, microsecond=0)
    if start_t < end_t:
        return start_t <= local_t < end_t
    return local_t >= start_t or local_t < end_t


def _parse_hhmm(raw: str) -> time | None:
    try:
        parts = raw.strip().split(":")
        if len(parts) != 2:
            return None
        return time(hour=int(parts[0]), minute=int(parts[1]))
    except (ValueError, TypeError):
        return None
