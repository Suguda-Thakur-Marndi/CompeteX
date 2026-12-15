"""Tenant-authorized service for Phase 5 monitoring, changes, alerts, and notifications."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import desc, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.analytics.common import ensure_utc
from app.core.config import Settings
from app.core.exceptions import AppError, ConflictError, NotFoundError
from app.models.market import Market
from app.models.membership import OrganizationRole
from app.models.monitoring import (
    AlertEvent,
    AlertRule,
    DetectedChange,
    MonitoringCheckpoint,
    MonitoringConfiguration,
    MonitoringExecution,
    MonitoringFrequency,
    NotificationDelivery,
    NotificationPreference,
)
from app.models.research_source import ResearchSource
from app.models.user import User
from app.monitoring.alerts.engine import AlertEngine
from app.monitoring.config import compute_next_run_at, normalize_frequency
from app.monitoring.manager import MonitoringManager
from app.notifications.provider import build_email_provider
from app.repositories.organization import OrganizationRepository
from app.schemas.monitoring import (
    AlertEventRead,
    AlertListResponse,
    AlertRuleCreate,
    AlertRuleRead,
    AlertRuleUpdate,
    DetectedChangeListResponse,
    DetectedChangeRead,
    MonitoringCheckpointRead,
    MonitoringConfigCreate,
    MonitoringConfigRead,
    MonitoringConfigUpdate,
    MonitoringDetailRead,
    MonitoringExecutionRead,
    MonitoringHistoryRead,
    NotificationDeliveryRead,
    NotificationListResponse,
    NotificationPreferenceRead,
    NotificationPreferenceUpdate,
    NotificationReadAllResponse,
)
from app.services.common import require_organization_membership

WRITE_ROLES = {OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MEMBER}
_DISALLOWED_SOURCE_KEYS = {"dataimpulse", "foxyproxy"}
_ALLOWED_CHANNELS = {"in_app", "email"}
_ALLOWED_COMPARISONS = {
    "gte",
    "lte",
    "gt",
    "lt",
    "eq",
    "changed",
    "abs_pct_gte",
    "pct_drop_gte",
    "pct_rise_gte",
}


class MonitoringService:
    """Enforces multi-tenant RBAC, validation, and quotas over Phase 5 resources."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        settings: Settings,
        monitoring_manager: MonitoringManager,
    ) -> None:
        self.session = session
        self.settings = settings
        self.monitoring_manager = monitoring_manager
        self.org_repo = OrganizationRepository(session)
        self.alert_engine = AlertEngine()

    async def _resolve_org(
        self,
        user: User,
        organization_id: UUID | None,
        *,
        allowed_roles: set[OrganizationRole] | None = None,
    ) -> UUID | None:
        if organization_id is not None:
            await require_organization_membership(
                self.session,
                organization_id=organization_id,
                user_id=user.id,
                allowed_roles=allowed_roles,
            )
            return organization_id

        rows = await self.org_repo.list_for_user(user.id)
        if not rows:
            return None
        first_org, membership = rows[0]
        if allowed_roles is not None and membership.role not in allowed_roles:
            await require_organization_membership(
                self.session,
                organization_id=first_org.id,
                user_id=user.id,
                allowed_roles=allowed_roles,
            )
        return first_org.id

    async def _validate_sources_and_market(
        self,
        *,
        market_id: UUID | None,
        selected_sources: list[str],
    ) -> list[str]:
        if market_id is not None:
            mkt = await self.session.get(Market, market_id)
            if mkt is None:
                raise NotFoundError("Target market not found")

        cleaned: list[str] = []
        for raw in selected_sources:
            key = raw.strip().lower()
            if not key:
                continue
            if key in _DISALLOWED_SOURCE_KEYS:
                raise AppError(
                    f"Proxy provider '{key}' cannot be configured as a data source",
                    code="INVALID_MONITOR_SOURCE",
                    status_code=422,
                )
            if key not in cleaned:
                cleaned.append(key)

        if cleaned:
            stmt = select(ResearchSource.source_key).where(
                ResearchSource.source_key.in_(cleaned),
                ResearchSource.is_active.is_(True),
            )
            known = set((await self.session.execute(stmt)).scalars().all())
            unknown = [s for s in cleaned if s not in known]
            if unknown:
                raise AppError(
                    f"Unknown or inactive research source(s): {', '.join(unknown)}",
                    code="UNKNOWN_SOURCE",
                    status_code=422,
                )
        return cleaned

    @staticmethod
    def _to_config_read(cfg: MonitoringConfiguration) -> MonitoringConfigRead:
        now = datetime.now(UTC)
        locked = bool(
            cfg.lock_owner and cfg.lock_expires_at and ensure_utc(cfg.lock_expires_at) > now  # type: ignore[operator]
        )
        return MonitoringConfigRead(
            id=cfg.id,
            organization_id=cfg.organization_id,
            market_id=cfg.market_id,
            created_by_id=cfg.created_by_id,
            name=cfg.name,
            target_type=cfg.target_type,
            target_identifiers=list(cfg.target_identifiers or []),
            selected_sources=list(cfg.selected_sources or []),
            frequency=cfg.frequency,
            enabled=cfg.enabled,
            status=cfg.status,
            auto_research_enabled=cfg.auto_research_enabled,
            timeout_seconds=cfg.timeout_seconds,
            max_retries=cfg.max_retries,
            next_run_at=cfg.next_run_at,
            last_run_at=cfg.last_run_at,
            last_success_at=cfg.last_success_at,
            last_error_summary=cfg.last_error_summary,
            is_locked=locked,
            created_at=cfg.created_at,
            updated_at=cfg.updated_at,
        )

    async def _get_config_checked(
        self,
        user: User,
        monitoring_id: UUID,
        *,
        allowed_roles: set[OrganizationRole] | None = None,
    ) -> MonitoringConfiguration:
        cfg = await self.session.get(MonitoringConfiguration, monitoring_id)
        if cfg is None:
            raise NotFoundError("Monitoring configuration not found")
        await require_organization_membership(
            self.session,
            organization_id=cfg.organization_id,
            user_id=user.id,
            allowed_roles=allowed_roles,
        )
        return cfg

    # ---- Monitoring Configuration CRUD & Controls ----

    async def create_configuration(
        self,
        user: User,
        payload: MonitoringConfigCreate,
    ) -> MonitoringConfigRead:
        await require_organization_membership(
            self.session,
            organization_id=payload.organization_id,
            user_id=user.id,
            allowed_roles=WRITE_ROLES,
        )

        count_stmt = (
            select(func.count())
            .select_from(MonitoringConfiguration)
            .where(MonitoringConfiguration.organization_id == payload.organization_id)
        )
        existing_count = int((await self.session.execute(count_stmt)).scalar_one() or 0)
        if existing_count >= self.settings.monitoring_max_monitors_per_org:
            raise ConflictError("Organization monitoring configuration quota reached")

        dup_stmt = select(MonitoringConfiguration.id).where(
            MonitoringConfiguration.organization_id == payload.organization_id,
            MonitoringConfiguration.name == payload.name,
        )
        if (await self.session.execute(dup_stmt)).scalar_one_or_none() is not None:
            raise ConflictError(f"Monitoring configuration '{payload.name}' already exists")

        clean_sources = await self._validate_sources_and_market(
            market_id=payload.market_id,
            selected_sources=payload.selected_sources,
        )
        freq = normalize_frequency(payload.frequency.value)
        next_run = (
            compute_next_run_at(
                freq,
                min_interval_minutes=self.settings.monitoring_min_interval_minutes,
            )
            if payload.enabled
            else None
        )

        cfg = MonitoringConfiguration(
            organization_id=payload.organization_id,
            market_id=payload.market_id,
            created_by_id=user.id,
            name=payload.name,
            target_type=payload.target_type.value,
            target_identifiers=[t.strip() for t in payload.target_identifiers if t.strip()],
            selected_sources=clean_sources,
            frequency=freq,
            enabled=payload.enabled,
            status="active" if payload.enabled else "paused",
            auto_research_enabled=payload.auto_research_enabled,
            timeout_seconds=payload.timeout_seconds,
            max_retries=payload.max_retries,
            next_run_at=next_run,
        )
        self.session.add(cfg)
        await self.session.commit()
        await self.session.refresh(cfg)
        return self._to_config_read(cfg)

    async def list_configurations(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
        status_filter: str | None = None,
    ) -> list[MonitoringConfigRead]:
        org_id = await self._resolve_org(user, organization_id)
        if org_id is None:
            return []
        stmt = (
            select(MonitoringConfiguration)
            .where(MonitoringConfiguration.organization_id == org_id)
            .order_by(desc(MonitoringConfiguration.created_at))
        )
        if status_filter:
            stmt = stmt.where(MonitoringConfiguration.status == status_filter.strip().lower())
        rows = list((await self.session.execute(stmt)).scalars().all())
        return [self._to_config_read(r) for r in rows]

    async def get_configuration_detail(
        self,
        user: User,
        monitoring_id: UUID,
    ) -> MonitoringDetailRead:
        cfg = await self._get_config_checked(user, monitoring_id)
        execs = list(
            (
                await self.session.execute(
                    select(MonitoringExecution)
                    .where(MonitoringExecution.monitoring_config_id == cfg.id)
                    .order_by(desc(MonitoringExecution.created_at))
                    .limit(20)
                )
            )
            .scalars()
            .all()
        )
        ckpts = list(
            (
                await self.session.execute(
                    select(MonitoringCheckpoint)
                    .where(MonitoringCheckpoint.monitoring_config_id == cfg.id)
                    .order_by(desc(MonitoringCheckpoint.updated_at))
                    .limit(100)
                )
            )
            .scalars()
            .all()
        )
        changes = list(
            (
                await self.session.execute(
                    select(DetectedChange)
                    .where(DetectedChange.monitoring_config_id == cfg.id)
                    .order_by(desc(DetectedChange.detected_at))
                    .limit(50)
                )
            )
            .scalars()
            .all()
        )
        return MonitoringDetailRead(
            configuration=self._to_config_read(cfg),
            recent_executions=[MonitoringExecutionRead.model_validate(e) for e in execs],
            checkpoints=[MonitoringCheckpointRead.model_validate(c) for c in ckpts],
            recent_changes=[DetectedChangeRead.model_validate(ch) for ch in changes],
        )

    async def update_configuration(
        self,
        user: User,
        monitoring_id: UUID,
        payload: MonitoringConfigUpdate,
    ) -> MonitoringConfigRead:
        cfg = await self._get_config_checked(user, monitoring_id, allowed_roles=WRITE_ROLES)
        if payload.name is not None:
            cfg.name = payload.name.strip()
        if payload.market_id is not None or payload.selected_sources is not None:
            eff_market = payload.market_id if payload.market_id is not None else cfg.market_id
            eff_sources = (
                payload.selected_sources
                if payload.selected_sources is not None
                else list(cfg.selected_sources or [])
            )
            cfg.selected_sources = await self._validate_sources_and_market(
                market_id=eff_market, selected_sources=eff_sources
            )
            if payload.market_id is not None:
                cfg.market_id = payload.market_id
        if payload.target_identifiers is not None:
            cfg.target_identifiers = [t.strip() for t in payload.target_identifiers if t.strip()]
        if payload.frequency is not None:
            cfg.frequency = normalize_frequency(payload.frequency.value)
        if payload.enabled is not None:
            cfg.enabled = payload.enabled
            cfg.status = "active" if payload.enabled else "paused"
        if payload.auto_research_enabled is not None:
            cfg.auto_research_enabled = payload.auto_research_enabled
        if payload.timeout_seconds is not None:
            cfg.timeout_seconds = payload.timeout_seconds
        if payload.max_retries is not None:
            cfg.max_retries = payload.max_retries

        if cfg.enabled and cfg.frequency != MonitoringFrequency.MANUAL.value:
            cfg.next_run_at = compute_next_run_at(
                cfg.frequency,
                min_interval_minutes=self.settings.monitoring_min_interval_minutes,
            )
        elif not cfg.enabled or cfg.frequency == MonitoringFrequency.MANUAL.value:
            cfg.next_run_at = None

        await self.session.commit()
        await self.session.refresh(cfg)
        return self._to_config_read(cfg)

    async def delete_configuration(self, user: User, monitoring_id: UUID) -> None:
        cfg = await self._get_config_checked(user, monitoring_id, allowed_roles=WRITE_ROLES)
        await self.session.delete(cfg)
        await self.session.commit()

    async def trigger_manual_run(
        self,
        user: User,
        monitoring_id: UUID,
    ) -> MonitoringExecutionRead:
        cfg = await self._get_config_checked(user, monitoring_id, allowed_roles=WRITE_ROLES)
        exec_row = await self.monitoring_manager.enqueue_manual_run(self.session, cfg)
        return MonitoringExecutionRead.model_validate(exec_row)

    async def pause_configuration(self, user: User, monitoring_id: UUID) -> MonitoringConfigRead:
        cfg = await self._get_config_checked(user, monitoring_id, allowed_roles=WRITE_ROLES)
        cfg.enabled = False
        cfg.status = "paused"
        cfg.next_run_at = None
        await self.session.commit()
        await self.session.refresh(cfg)
        return self._to_config_read(cfg)

    async def resume_configuration(self, user: User, monitoring_id: UUID) -> MonitoringConfigRead:
        cfg = await self._get_config_checked(user, monitoring_id, allowed_roles=WRITE_ROLES)
        cfg.enabled = True
        cfg.status = "active"
        cfg.next_run_at = compute_next_run_at(
            cfg.frequency,
            min_interval_minutes=self.settings.monitoring_min_interval_minutes,
        )
        await self.session.commit()
        await self.session.refresh(cfg)
        return self._to_config_read(cfg)

    async def get_monitoring_history(
        self,
        user: User,
        monitoring_id: UUID,
        *,
        limit: int = 50,
    ) -> MonitoringHistoryRead:
        cfg = await self._get_config_checked(user, monitoring_id)
        execs = list(
            (
                await self.session.execute(
                    select(MonitoringExecution)
                    .where(MonitoringExecution.monitoring_config_id == cfg.id)
                    .order_by(desc(MonitoringExecution.created_at))
                    .limit(limit)
                )
            )
            .scalars()
            .all()
        )
        changes = list(
            (
                await self.session.execute(
                    select(DetectedChange)
                    .where(DetectedChange.monitoring_config_id == cfg.id)
                    .order_by(desc(DetectedChange.detected_at))
                    .limit(limit)
                )
            )
            .scalars()
            .all()
        )
        return MonitoringHistoryRead(
            monitoring_config_id=cfg.id,
            executions=[MonitoringExecutionRead.model_validate(e) for e in execs],
            changes=[DetectedChangeRead.model_validate(c) for c in changes],
        )

    # ---- Detected Changes ----

    async def list_changes(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
        monitoring_config_id: UUID | None = None,
        competitor_id: UUID | None = None,
        product_id: UUID | None = None,
        market_id: UUID | None = None,
        change_category: str | None = None,
        change_type: str | None = None,
        severity: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> DetectedChangeListResponse:
        dt_from = ensure_utc(date_from)
        dt_to = ensure_utc(date_to)
        if dt_from and dt_to and dt_from > dt_to:
            raise AppError(
                "date_from must be less than or equal to date_to",
                code="INVALID_DATE_RANGE",
                status_code=422,
            )

        org_id = await self._resolve_org(user, organization_id)
        if org_id is None:
            return DetectedChangeListResponse(
                organization_id=None, total_count=0, limit=limit, offset=offset, changes=[]
            )

        stmt = select(DetectedChange).where(DetectedChange.organization_id == org_id)
        if monitoring_config_id is not None:
            stmt = stmt.where(DetectedChange.monitoring_config_id == monitoring_config_id)
        if competitor_id is not None:
            stmt = stmt.where(DetectedChange.competitor_id == competitor_id)
        if product_id is not None:
            stmt = stmt.where(DetectedChange.product_id == product_id)
        if market_id is not None:
            stmt = stmt.where(DetectedChange.market_id == market_id)
        if change_category:
            stmt = stmt.where(DetectedChange.change_category == change_category.strip().lower())
        if change_type:
            stmt = stmt.where(DetectedChange.change_type == change_type.strip().lower())
        if severity:
            stmt = stmt.where(DetectedChange.severity == severity.strip().lower())
        if dt_from is not None:
            stmt = stmt.where(DetectedChange.detected_at >= dt_from)
        if dt_to is not None:
            stmt = stmt.where(DetectedChange.detected_at <= dt_to)

        all_rows = list(
            (await self.session.execute(stmt.order_by(desc(DetectedChange.detected_at))))
            .scalars()
            .all()
        )
        paged = all_rows[offset : offset + limit]
        return DetectedChangeListResponse(
            organization_id=org_id,
            total_count=len(all_rows),
            limit=limit,
            offset=offset,
            changes=[DetectedChangeRead.model_validate(r) for r in paged],
        )

    async def get_change(self, user: User, change_id: UUID) -> DetectedChangeRead:
        row = await self.session.get(DetectedChange, change_id)
        if row is None:
            raise NotFoundError("Detected change not found")
        await require_organization_membership(
            self.session,
            organization_id=row.organization_id,
            user_id=user.id,
        )
        return DetectedChangeRead.model_validate(row)

    # ---- Alerts & Alert Rules ----

    async def list_alerts(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
        status_filter: str | None = None,
        severity: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> AlertListResponse:
        org_id = await self._resolve_org(user, organization_id)
        if org_id is None:
            return AlertListResponse(
                organization_id=None, total_count=0, limit=limit, offset=offset, alerts=[]
            )

        stmt = select(AlertEvent).where(AlertEvent.organization_id == org_id)
        if status_filter:
            stmt = stmt.where(AlertEvent.status == status_filter.strip().lower())
        if severity:
            stmt = stmt.where(AlertEvent.severity == severity.strip().lower())

        all_rows = list(
            (await self.session.execute(stmt.order_by(desc(AlertEvent.triggered_at))))
            .scalars()
            .all()
        )
        return AlertListResponse(
            organization_id=org_id,
            total_count=len(all_rows),
            limit=limit,
            offset=offset,
            alerts=[AlertEventRead.model_validate(a) for a in all_rows[offset : offset + limit]],
        )

    async def get_alert(self, user: User, alert_id: UUID) -> AlertEventRead:
        row = await self.session.get(AlertEvent, alert_id)
        if row is None:
            raise NotFoundError("Alert event not found")
        await require_organization_membership(
            self.session,
            organization_id=row.organization_id,
            user_id=user.id,
        )
        return AlertEventRead.model_validate(row)

    async def acknowledge_alert(self, user: User, alert_id: UUID) -> AlertEventRead:
        row = await self.session.get(AlertEvent, alert_id)
        if row is None:
            raise NotFoundError("Alert event not found")
        await require_organization_membership(
            self.session,
            organization_id=row.organization_id,
            user_id=user.id,
            allowed_roles=WRITE_ROLES,
        )
        updated = await self.alert_engine.acknowledge_alert(
            self.session, alert=row, user_id=user.id
        )
        await self.session.commit()
        await self.session.refresh(updated)
        return AlertEventRead.model_validate(updated)

    async def resolve_alert(
        self,
        user: User,
        alert_id: UUID,
        *,
        resolution_note: str | None = None,
    ) -> AlertEventRead:
        row = await self.session.get(AlertEvent, alert_id)
        if row is None:
            raise NotFoundError("Alert event not found")
        await require_organization_membership(
            self.session,
            organization_id=row.organization_id,
            user_id=user.id,
            allowed_roles=WRITE_ROLES,
        )
        updated = await self.alert_engine.resolve_alert(
            self.session, alert=row, user_id=user.id, resolution_note=resolution_note
        )
        await self.session.commit()
        await self.session.refresh(updated)
        return AlertEventRead.model_validate(updated)

    async def list_alert_rules(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
    ) -> list[AlertRuleRead]:
        org_id = await self._resolve_org(user, organization_id)
        if org_id is None:
            return []
        stmt = (
            select(AlertRule)
            .where(AlertRule.organization_id == org_id)
            .order_by(desc(AlertRule.created_at))
        )
        rows = list((await self.session.execute(stmt)).scalars().all())
        return [AlertRuleRead.model_validate(r) for r in rows]

    async def create_alert_rule(self, user: User, payload: AlertRuleCreate) -> AlertRuleRead:
        await require_organization_membership(
            self.session,
            organization_id=payload.organization_id,
            user_id=user.id,
            allowed_roles=WRITE_ROLES,
        )
        method = payload.comparison_method.strip().lower()
        if method not in _ALLOWED_COMPARISONS:
            raise AppError(
                f"Unsupported comparison_method '{payload.comparison_method}'",
                code="INVALID_COMPARISON_METHOD",
                status_code=422,
            )
        channels = [
            c.strip().lower()
            for c in payload.notification_channels
            if c.strip().lower() in _ALLOWED_CHANNELS
        ]
        if not channels:
            channels = ["in_app"]

        if payload.monitoring_config_id is not None:
            cfg = await self.session.get(MonitoringConfiguration, payload.monitoring_config_id)
            if cfg is None or cfg.organization_id != payload.organization_id:
                raise NotFoundError("Monitoring configuration not found in organization")

        dup = await self.session.execute(
            select(AlertRule.id).where(
                AlertRule.organization_id == payload.organization_id,
                AlertRule.rule_name == payload.rule_name.strip(),
            )
        )
        if dup.scalar_one_or_none() is not None:
            raise ConflictError(f"Alert rule '{payload.rule_name}' already exists")

        rule = AlertRule(
            organization_id=payload.organization_id,
            monitoring_config_id=payload.monitoring_config_id,
            created_by_id=user.id,
            rule_name=payload.rule_name.strip(),
            target_type=payload.target_type.value if payload.target_type else None,
            target_id=payload.target_id.strip() if payload.target_id else None,
            change_category=payload.change_category.value,
            change_type=payload.change_type.strip().lower() if payload.change_type else None,
            threshold_value=payload.threshold_value,
            comparison_method=method,
            severity_override=(
                payload.severity_override.value if payload.severity_override else None
            ),
            cooldown_minutes=payload.cooldown_minutes,
            enabled=payload.enabled,
            auto_trigger_research=payload.auto_trigger_research,
            notification_channels=channels,
        )
        self.session.add(rule)
        await self.session.commit()
        await self.session.refresh(rule)
        return AlertRuleRead.model_validate(rule)

    async def update_alert_rule(
        self,
        user: User,
        rule_id: UUID,
        payload: AlertRuleUpdate,
    ) -> AlertRuleRead:
        rule = await self.session.get(AlertRule, rule_id)
        if rule is None:
            raise NotFoundError("Alert rule not found")
        await require_organization_membership(
            self.session,
            organization_id=rule.organization_id,
            user_id=user.id,
            allowed_roles=WRITE_ROLES,
        )
        if payload.rule_name is not None:
            rule.rule_name = payload.rule_name.strip()
        if payload.threshold_value is not None:
            rule.threshold_value = payload.threshold_value
        if payload.comparison_method is not None:
            method = payload.comparison_method.strip().lower()
            if method not in _ALLOWED_COMPARISONS:
                raise AppError(
                    "Invalid comparison_method", code="INVALID_COMPARISON", status_code=422
                )
            rule.comparison_method = method
        if payload.severity_override is not None:
            rule.severity_override = payload.severity_override.value
        if payload.cooldown_minutes is not None:
            rule.cooldown_minutes = payload.cooldown_minutes
        if payload.enabled is not None:
            rule.enabled = payload.enabled
        if payload.auto_trigger_research is not None:
            rule.auto_trigger_research = payload.auto_trigger_research
        if payload.notification_channels is not None:
            channels = [
                c.strip().lower()
                for c in payload.notification_channels
                if c.strip().lower() in _ALLOWED_CHANNELS
            ]
            rule.notification_channels = channels or ["in_app"]

        await self.session.commit()
        await self.session.refresh(rule)
        return AlertRuleRead.model_validate(rule)

    async def delete_alert_rule(self, user: User, rule_id: UUID) -> None:
        rule = await self.session.get(AlertRule, rule_id)
        if rule is None:
            raise NotFoundError("Alert rule not found")
        await require_organization_membership(
            self.session,
            organization_id=rule.organization_id,
            user_id=user.id,
            allowed_roles=WRITE_ROLES,
        )
        await self.session.delete(rule)
        await self.session.commit()

    # ---- Notifications & Preferences ----

    async def list_notifications(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
        unread_only: bool = False,
        channel: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> NotificationListResponse:
        email_provider = build_email_provider(self.settings)
        org_id = await self._resolve_org(user, organization_id)
        if org_id is None:
            return NotificationListResponse(
                organization_id=None,
                total_count=0,
                unread_count=0,
                limit=limit,
                offset=offset,
                email_provider_configured=email_provider.is_configured(),
                email_provider_name=email_provider.provider_name(),
                notifications=[],
            )

        base_stmt = select(NotificationDelivery).where(
            NotificationDelivery.organization_id == org_id,
            (NotificationDelivery.user_id == user.id) | (NotificationDelivery.user_id.is_(None)),
        )
        if channel:
            base_stmt = base_stmt.where(NotificationDelivery.channel == channel.strip().lower())
        if unread_only:
            base_stmt = base_stmt.where(NotificationDelivery.is_read.is_(False))

        all_rows = list(
            (await self.session.execute(base_stmt.order_by(desc(NotificationDelivery.created_at))))
            .scalars()
            .all()
        )
        unread_count = sum(1 for r in all_rows if not r.is_read)
        return NotificationListResponse(
            organization_id=org_id,
            total_count=len(all_rows),
            unread_count=unread_count,
            limit=limit,
            offset=offset,
            email_provider_configured=email_provider.is_configured(),
            email_provider_name=email_provider.provider_name(),
            notifications=[
                NotificationDeliveryRead.model_validate(r)
                for r in all_rows[offset : offset + limit]
            ],
        )

    async def get_preferences(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
    ) -> NotificationPreferenceRead:
        org_id = await self._resolve_org(user, organization_id)
        if org_id is None:
            raise NotFoundError("No organization workspace found")
        pref = await self._get_or_create_pref(user=user, organization_id=org_id)
        await self.session.commit()
        email_provider = build_email_provider(self.settings)
        return NotificationPreferenceRead(
            organization_id=pref.organization_id,
            user_id=pref.user_id,
            in_app_enabled=pref.in_app_enabled,
            email_enabled=pref.email_enabled,
            min_severity=pref.min_severity,
            quiet_hours_start=pref.quiet_hours_start,
            quiet_hours_end=pref.quiet_hours_end,
            timezone=pref.timezone,
            daily_digest_enabled=pref.daily_digest_enabled,
            daily_digest_hour_utc=pref.daily_digest_hour_utc,
            immediate_high_priority=pref.immediate_high_priority,
            email_address_override=pref.email_address_override,
            email_provider_configured=email_provider.is_configured(),
            email_provider_name=email_provider.provider_name(),
            last_digest_sent_at=pref.last_digest_sent_at,
        )

    async def update_preferences(
        self,
        user: User,
        payload: NotificationPreferenceUpdate,
    ) -> NotificationPreferenceRead:
        await require_organization_membership(
            self.session,
            organization_id=payload.organization_id,
            user_id=user.id,
        )
        pref = await self._get_or_create_pref(user=user, organization_id=payload.organization_id)
        if payload.in_app_enabled is not None:
            pref.in_app_enabled = payload.in_app_enabled
        if payload.email_enabled is not None:
            pref.email_enabled = payload.email_enabled
        if payload.min_severity is not None:
            pref.min_severity = payload.min_severity.value
        if payload.quiet_hours_start is not None:
            pref.quiet_hours_start = payload.quiet_hours_start
        if payload.quiet_hours_end is not None:
            pref.quiet_hours_end = payload.quiet_hours_end
        if payload.timezone is not None:
            tz_name = payload.timezone.strip()
            try:
                ZoneInfo(tz_name)
            except ZoneInfoNotFoundError as exc:
                raise AppError(
                    f"Unknown IANA timezone '{tz_name}'",
                    code="INVALID_TIMEZONE",
                    status_code=422,
                ) from exc
            pref.timezone = tz_name
        if payload.daily_digest_enabled is not None:
            pref.daily_digest_enabled = payload.daily_digest_enabled
        if payload.daily_digest_hour_utc is not None:
            pref.daily_digest_hour_utc = payload.daily_digest_hour_utc
        if payload.immediate_high_priority is not None:
            pref.immediate_high_priority = payload.immediate_high_priority
        if payload.email_address_override is not None:
            pref.email_address_override = payload.email_address_override.strip() or None

        await self.session.commit()
        await self.session.refresh(pref)
        email_provider = build_email_provider(self.settings)
        return NotificationPreferenceRead(
            organization_id=pref.organization_id,
            user_id=pref.user_id,
            in_app_enabled=pref.in_app_enabled,
            email_enabled=pref.email_enabled,
            min_severity=pref.min_severity,
            quiet_hours_start=pref.quiet_hours_start,
            quiet_hours_end=pref.quiet_hours_end,
            timezone=pref.timezone,
            daily_digest_enabled=pref.daily_digest_enabled,
            daily_digest_hour_utc=pref.daily_digest_hour_utc,
            immediate_high_priority=pref.immediate_high_priority,
            email_address_override=pref.email_address_override,
            email_provider_configured=email_provider.is_configured(),
            email_provider_name=email_provider.provider_name(),
            last_digest_sent_at=pref.last_digest_sent_at,
        )

    async def mark_notification_read(
        self,
        user: User,
        notification_id: UUID,
    ) -> NotificationDeliveryRead:
        row = await self.session.get(NotificationDelivery, notification_id)
        if row is None:
            raise NotFoundError("Notification not found")
        await require_organization_membership(
            self.session,
            organization_id=row.organization_id,
            user_id=user.id,
        )
        if row.user_id is not None and row.user_id != user.id:
            raise NotFoundError("Notification not found")
        row.is_read = True
        row.read_at = datetime.now(UTC)
        await self.session.commit()
        await self.session.refresh(row)
        return NotificationDeliveryRead.model_validate(row)

    async def mark_all_notifications_read(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
    ) -> NotificationReadAllResponse:
        org_id = await self._resolve_org(user, organization_id)
        if org_id is None:
            return NotificationReadAllResponse(marked_read_count=0)
        now = datetime.now(UTC)
        stmt = (
            update(NotificationDelivery)
            .where(
                NotificationDelivery.organization_id == org_id,
                NotificationDelivery.is_read.is_(False),
                (NotificationDelivery.user_id == user.id)
                | (NotificationDelivery.user_id.is_(None)),
            )
            .values(is_read=True, read_at=now)
            .returning(NotificationDelivery.id)
        )
        updated_ids = list((await self.session.execute(stmt)).scalars().all())
        await self.session.commit()
        return NotificationReadAllResponse(marked_read_count=len(updated_ids))

    async def _get_or_create_pref(
        self,
        *,
        user: User,
        organization_id: UUID,
    ) -> NotificationPreference:
        stmt = select(NotificationPreference).where(
            NotificationPreference.organization_id == organization_id,
            NotificationPreference.user_id == user.id,
        )
        row = (await self.session.execute(stmt)).scalar_one_or_none()
        if row is None:
            row = NotificationPreference(
                organization_id=organization_id,
                user_id=user.id,
                in_app_enabled=True,
                email_enabled=False,
                min_severity="low",
                timezone="UTC",
                daily_digest_enabled=False,
                daily_digest_hour_utc=8,
                immediate_high_priority=True,
            )
            self.session.add(row)
            await self.session.flush()
        return row
