"""Deterministic alert rule evaluation, severity scoring, grouping, and cooldown suppression."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError
from app.models.monitoring import AlertEvent, AlertRule, AlertStatus, DetectedChange
from app.monitoring.config import SEVERITY_RANK


class AlertEngine:
    """Evaluates verified DetectedChange records against organization alert rules."""

    async def evaluate_changes(
        self,
        session: AsyncSession,
        *,
        changes: list[DetectedChange],
        now: datetime | None = None,
    ) -> list[AlertEvent]:
        """Generate or cooldown-suppress AlertEvents strictly from verified changes."""
        if not changes:
            return []

        ref_now = now or datetime.now(UTC)
        org_id = changes[0].organization_id

        rules_stmt = select(AlertRule).where(
            AlertRule.organization_id == org_id,
            AlertRule.enabled.is_(True),
        )
        rules = list((await session.execute(rules_stmt)).scalars().all())
        ruled_categories = {r.change_category for r in rules}

        generated: list[AlertEvent] = []
        for change in changes:
            matching_rules = [r for r in rules if self._rule_matches_change(r, change)]
            if matching_rules:
                for rule in matching_rules:
                    ev = await self._emit_or_suppress(
                        session,
                        change=change,
                        rule=rule,
                        now=ref_now,
                    )
                    if ev is not None:
                        generated.append(ev)
            elif (
                change.change_category not in ruled_categories
                and SEVERITY_RANK.get(change.severity, 0) >= SEVERITY_RANK["high"]
            ):
                # Baseline high/critical alerting only when no custom rule governs the category
                ev = await self._emit_or_suppress(
                    session,
                    change=change,
                    rule=None,
                    now=ref_now,
                )
                if ev is not None:
                    generated.append(ev)

        await session.flush()
        return generated

    async def acknowledge_alert(
        self,
        session: AsyncSession,
        *,
        alert: AlertEvent,
        user_id: UUID,
    ) -> AlertEvent:
        if alert.status == AlertStatus.RESOLVED.value:
            raise ConflictError("Resolved alert cannot be acknowledged")
        alert.status = AlertStatus.ACKNOWLEDGED.value
        alert.acknowledged_by_id = user_id
        alert.acknowledged_at = datetime.now(UTC)
        await session.flush()
        return alert

    async def resolve_alert(
        self,
        session: AsyncSession,
        *,
        alert: AlertEvent,
        user_id: UUID,
        resolution_note: str | None = None,
    ) -> AlertEvent:
        alert.status = AlertStatus.RESOLVED.value
        alert.resolved_by_id = user_id
        alert.resolved_at = datetime.now(UTC)
        if resolution_note and resolution_note.strip():
            alert.resolution_note = resolution_note.strip()
        await session.flush()
        return alert

    async def get_alert_or_404(
        self,
        session: AsyncSession,
        *,
        organization_id: UUID,
        alert_id: UUID,
    ) -> AlertEvent:
        stmt = select(AlertEvent).where(
            AlertEvent.id == alert_id,
            AlertEvent.organization_id == organization_id,
        )
        row = (await session.execute(stmt)).scalar_one_or_none()
        if row is None:
            raise NotFoundError("Alert event not found")
        return row

    @staticmethod
    def _rule_matches_change(rule: AlertRule, change: DetectedChange) -> bool:
        if rule.monitoring_config_id and rule.monitoring_config_id != change.monitoring_config_id:
            return False
        if rule.change_category != change.change_category:
            return False
        if rule.change_type and rule.change_type != change.change_type:
            return False
        if rule.target_type and rule.target_type != change.target_type:
            return False
        if rule.target_id and rule.target_id != change.target_id:
            return False

        method = rule.comparison_method.strip().lower()
        threshold = Decimal(str(rule.threshold_value)) if rule.threshold_value is not None else None
        if method == "changed" or threshold is None:
            return True

        pct_val = (
            Decimal(str(change.percentage_diff)) if change.percentage_diff is not None else None
        )
        abs_val = Decimal(str(change.absolute_diff)) if change.absolute_diff is not None else None

        if method == "abs_pct_gte":
            return pct_val is not None and abs(pct_val) >= threshold
        if method == "pct_drop_gte":
            return pct_val is not None and pct_val <= -threshold
        if method == "pct_rise_gte":
            return pct_val is not None and pct_val >= threshold

        metric = pct_val if pct_val is not None else abs_val
        if metric is None:
            return False
        if method == "gte":
            return metric >= threshold
        if method == "lte":
            return metric <= threshold
        if method == "gt":
            return metric > threshold
        if method == "lt":
            return metric < threshold
        if method == "eq":
            return metric == threshold
        return False

    async def _emit_or_suppress(
        self,
        session: AsyncSession,
        *,
        change: DetectedChange,
        rule: AlertRule | None,
        now: datetime,
    ) -> AlertEvent | None:
        rule_part = str(rule.id) if rule is not None else "baseline"
        group_key = (
            f"{rule_part}:{change.monitoring_config_id}:{change.target_id}:{change.change_type}"
        )
        cooldown_mins = max(1, rule.cooldown_minutes) if rule is not None else 60
        cutoff = now - timedelta(minutes=cooldown_mins)

        existing_stmt = (
            select(AlertEvent)
            .where(
                AlertEvent.organization_id == change.organization_id,
                AlertEvent.alert_group_key == group_key,
                AlertEvent.status != AlertStatus.RESOLVED.value,
                AlertEvent.triggered_at >= cutoff,
            )
            .order_by(desc(AlertEvent.triggered_at))
            .limit(1)
        )
        existing = (await session.execute(existing_stmt)).scalar_one_or_none()
        if existing is not None:
            existing.suppressed_count += 1
            return None

        severity = (
            rule.severity_override
            if (rule is not None and rule.severity_override in SEVERITY_RANK)
            else change.severity
        )
        rule_prefix = f"[{rule.rule_name}] " if rule is not None else ""
        title = f"{rule_prefix}{change.change_type.replace('_', ' ').title()}"[:300]
        event = AlertEvent(
            organization_id=change.organization_id,
            alert_rule_id=rule.id if rule is not None else None,
            monitoring_config_id=change.monitoring_config_id,
            detected_change_id=change.id,
            alert_group_key=group_key,
            title=title,
            summary=change.summary,
            severity=severity,
            status=AlertStatus.OPEN.value,
            suppressed_count=0,
            triggered_at=now,
        )
        session.add(event)
        return event
