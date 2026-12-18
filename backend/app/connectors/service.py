"""Service facade for Phase 8 Connector Registry, Configs, Syncs, Coverage, and Matches."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.collectors.http.client import AsyncHttpCollectionClient
from app.collectors.storage.evidence_storage import EvidenceStorage
from app.connectors.contracts import ConnectorLifecycleState
from app.connectors.entity_resolution import CrossSourceEntityResolver
from app.connectors.governance import PermissionGovernanceError, SourceGovernanceEngine
from app.connectors.quality import GlobalDataQualityService
from app.connectors.registry import UnifiedConnectorRegistry, build_unified_connector_registry
from app.connectors.schemas import (
    ConnectorConfigurationCreateRequest,
    ConnectorConfigurationOut,
    ConnectorConfigurationUpdateRequest,
    ConnectorHealthCheckOut,
    ConnectorRegistryOut,
    ConnectorSyncEventOut,
    ConnectorSyncRunOut,
    ConnectorSyncTriggerRequest,
    ProductMatchEvaluateRequest,
    ProductMatchReviewActionRequest,
    ProductMatchReviewOut,
    ProductSummaryBriefOut,
    SourcePolicyOut,
    SourcePolicyPayload,
)
from app.connectors.security import SecretVault, validate_external_url
from app.connectors.sync_service import ConnectorSyncOrchestrator
from app.core.config import Settings
from app.core.exceptions import AppError, ConflictError, NotFoundError
from app.jobs.tasks import CANCEL_KEY_PREFIX
from app.models.connector import (
    ConnectorConfiguration,
    ConnectorHealthCheck,
    ConnectorRegistryEntry,
    ConnectorSyncRun,
    ProductMatchReview,
    SourcePolicy,
)
from app.models.market import Market
from app.models.membership import OrganizationRole
from app.models.monitoring import AlertEvent, AlertSeverity, AlertStatus
from app.models.product import Product
from app.models.user import User
from app.notifications.provider import build_email_provider
from app.notifications.service import NotificationDispatcher
from app.proxy.manager import ProxyManager
from app.repositories.collection import resolve_market_by_country_code
from app.services.common import require_organization_membership

logger = logging.getLogger(__name__)

WRITE_ROLES = {OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MEMBER}


class ConnectorEcosystemService:
    """Tenant-isolated service managing connectors, governance, coverage, and matching."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        settings: Settings,
        redis_client: Any = None,
        http_client: AsyncHttpCollectionClient | None = None,
        registry: UnifiedConnectorRegistry | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.redis_client = redis_client
        self.registry = registry or build_unified_connector_registry(settings)
        self.vault = SecretVault(settings)
        self.governance = SourceGovernanceEngine()
        self.quality = GlobalDataQualityService(stale_days=settings.analytics_stale_days)
        self.resolver = CrossSourceEntityResolver()
        self._http_client = http_client or AsyncHttpCollectionClient(
            user_agent=settings.collection_user_agent,
            timeout_seconds=settings.connector_default_timeout_seconds,
            max_concurrency=settings.collection_max_concurrency,
            max_retries=settings.collection_max_retries,
            min_request_interval_seconds=settings.collection_rate_limit_seconds,
        )
        self._orchestrator = ConnectorSyncOrchestrator(
            settings=settings,
            vault=self.vault,
            governance=self.governance,
            proxy_manager=ProxyManager(settings),
            evidence_storage=EvidenceStorage(settings.evidence_storage_dir),
        )

    async def _resolve_org_id(
        self,
        user: User,
        organization_id: UUID | None,
        *,
        write: bool = False,
    ) -> UUID:
        org_id = organization_id or user.default_organization_id
        if org_id is None:
            raise AppError(
                "Organization context is required.",
                code="ORG_CONTEXT_REQUIRED",
                status_code=400,
            )
        await require_organization_membership(
            self.session,
            organization_id=org_id,
            user_id=user.id,
            allowed_roles=WRITE_ROLES if write else None,
        )
        return org_id

    async def _sync_registry_table(self) -> None:
        """Upsert static connector descriptors into `connector_registry` without losing state."""
        existing_rows = {
            row.connector_key: row
            for row in (await self.session.execute(select(ConnectorRegistryEntry))).scalars().all()
        }
        for adapter in self.registry.list_adapters():
            desc_data = adapter.descriptor
            row = existing_rows.get(desc_data.connector_key)
            if row is None:
                self.session.add(
                    ConnectorRegistryEntry(
                        connector_key=desc_data.connector_key,
                        provider_name=desc_data.provider_name,
                        name=desc_data.name,
                        category=desc_data.category.value,
                        base_url=desc_data.base_url,
                        documentation_url=desc_data.documentation_url,
                        supported_countries=list(desc_data.supported_countries),
                        supported_data_categories=list(desc_data.supported_data_categories),
                        capabilities=desc_data.to_dict(),
                        auth_requirements=list(desc_data.auth_requirements),
                        permission_requirements=desc_data.permission_requirements,
                        rate_limit_rpm=desc_data.rate_limit_rpm,
                        freshness_sla_hours=desc_data.default_freshness_sla_hours,
                        is_builtin=True,
                        version=desc_data.version,
                    )
                )
            else:
                row.provider_name = desc_data.provider_name
                row.name = desc_data.name
                row.category = desc_data.category.value
                row.base_url = desc_data.base_url
                row.documentation_url = desc_data.documentation_url
                row.supported_countries = list(desc_data.supported_countries)
                row.supported_data_categories = list(desc_data.supported_data_categories)
                row.capabilities = desc_data.to_dict()
                row.auth_requirements = list(desc_data.auth_requirements)
                row.permission_requirements = desc_data.permission_requirements
                row.rate_limit_rpm = desc_data.rate_limit_rpm
                row.freshness_sla_hours = desc_data.default_freshness_sla_hours
                row.version = desc_data.version
        await self.session.flush()

    def _to_config_out(self, cfg: ConnectorConfiguration) -> ConnectorConfigurationOut:
        pol_out: SourcePolicyOut | None = None
        if cfg.policy is not None:
            pol_out = SourcePolicyOut(
                id=cfg.policy.id,
                connector_key=cfg.policy.connector_key,
                permission_granted=cfg.policy.permission_granted,
                permission_evidence_note=cfg.policy.permission_evidence_note,
                allowed_domains=list(cfg.policy.allowed_domains or []),
                allowed_countries=list(cfg.policy.allowed_countries or []),
                allowed_categories=list(cfg.policy.allowed_categories or []),
                license_type=cfg.policy.license_type,
                attribution_required=cfg.policy.attribution_required,
                retention_days=cfg.policy.retention_days,
                respects_robots_txt=cfg.policy.respects_robots_txt,
                proxy_allowed=cfg.policy.proxy_allowed,
                updated_at=cfg.policy.updated_at,
            )
        return ConnectorConfigurationOut(
            id=cfg.id,
            organization_id=cfg.organization_id,
            connector_key=cfg.connector_key,
            research_source_id=cfg.research_source_id,
            market_id=cfg.market_id,
            name=cfg.name,
            enabled=cfg.enabled,
            lifecycle_state=ConnectorLifecycleState(cfg.lifecycle_state),
            config_settings=dict(cfg.config_settings or {}),
            has_credentials=bool(cfg.encrypted_credentials),
            credential_hint=cfg.credential_hint,
            allowed_domains=list(cfg.allowed_domains or []),
            custom_rate_limit_rpm=cfg.custom_rate_limit_rpm,
            freshness_window_hours=cfg.freshness_window_hours,
            last_tested_at=cfg.last_tested_at,
            last_synced_at=cfg.last_synced_at,
            last_error=cfg.last_error,
            policy=pol_out,
            created_at=cfg.created_at,
            updated_at=cfg.updated_at,
        )

    @staticmethod
    def _to_sync_out(run: ConnectorSyncRun, *, include_events: bool = True) -> ConnectorSyncRunOut:
        events = (
            [
                ConnectorSyncEventOut(
                    id=ev.id,
                    stage=ev.stage,
                    level=ev.level,
                    message=ev.message,
                    details=dict(ev.details or {}),
                    created_at=ev.created_at,
                )
                for ev in (run.events or [])
            ]
            if include_events
            else []
        )
        return ConnectorSyncRunOut(
            id=run.id,
            organization_id=run.organization_id,
            configuration_id=run.configuration_id,
            collection_job_id=run.collection_job_id,
            market_id=run.market_id,
            connector_key=run.connector_key,
            trigger_type=run.trigger_type,
            status=run.status,
            idempotency_key=run.idempotency_key,
            target_url=run.target_url,
            query=run.query,
            freshness_skipped=run.freshness_skipped,
            items_discovered=run.items_discovered,
            items_normalized=run.items_normalized,
            prices_recorded=run.prices_recorded,
            reviews_recorded=run.reviews_recorded,
            matches_created=run.matches_created,
            errors_count=run.errors_count,
            error_summary=run.error_summary,
            provenance_summary=dict(run.provenance_summary or {}),
            started_at=run.started_at,
            completed_at=run.completed_at,
            cancelled_at=run.cancelled_at,
            created_at=run.created_at,
            events=events,
        )

    async def _emit_connector_alert(
        self,
        *,
        organization_id: UUID,
        connector_key: str,
        title: str,
        message: str,
    ) -> None:
        """Record an in-app Phase 5 alert signal when a connector enters error/degraded state."""
        try:
            alert = AlertEvent(
                organization_id=organization_id,
                change_category="source_health",
                severity=AlertSeverity.HIGH.value,
                status=AlertStatus.OPEN.value,
                title=title[:200],
                message=message[:1000],
                dedup_key=f"connector-health:{organization_id}:{connector_key}",
                evidence_metadata={"connector_key": connector_key},
            )
            self.session.add(alert)
            await self.session.flush()
            dispatcher = NotificationDispatcher(
                email_provider=build_email_provider(self.settings),
                max_attempts=1,
            )
            await dispatcher.dispatch_alerts(self.session, alerts=[alert])
        except Exception as exc:
            logger.warning("Non-fatal connector health alert emission skipped (%s)", exc)

    # ------------------------------------------------------------------ Registry
    async def list_registry(
        self, user: User, *, organization_id: UUID | None = None
    ) -> list[ConnectorRegistryOut]:
        org_id = await self._resolve_org_id(user, organization_id)
        await self._sync_registry_table()
        cfgs = list(
            (
                await self.session.execute(
                    select(ConnectorConfiguration)
                    .options(selectinload(ConnectorConfiguration.policy))
                    .where(ConnectorConfiguration.organization_id == org_id)
                )
            )
            .scalars()
            .all()
        )
        by_key: dict[str, list[ConnectorConfiguration]] = {}
        for c in cfgs:
            by_key.setdefault(c.connector_key, []).append(c)

        out: list[ConnectorRegistryOut] = []
        for adapter in self.registry.list_adapters():
            d = adapter.descriptor
            org_cfgs = by_key.get(d.connector_key, [])
            if not org_cfgs:
                state = ConnectorLifecycleState.NOT_CONFIGURED
            else:
                states = [ConnectorLifecycleState(c.lifecycle_state) for c in org_cfgs]
                if ConnectorLifecycleState.ACTIVE in states:
                    state = ConnectorLifecycleState.ACTIVE
                elif ConnectorLifecycleState.CONFIGURED in states:
                    state = ConnectorLifecycleState.CONFIGURED
                else:
                    state = states[0]
            out.append(
                ConnectorRegistryOut(
                    connector_key=d.connector_key,
                    provider_name=d.provider_name,
                    name=d.name,
                    category=d.category,
                    base_url=d.base_url,
                    documentation_url=d.documentation_url,
                    supported_countries=list(d.supported_countries),
                    supported_data_categories=list(d.supported_data_categories),
                    capabilities=d.to_dict(),
                    auth_requirements=list(d.auth_requirements),
                    permission_requirements=d.permission_requirements,
                    rate_limit_rpm=d.rate_limit_rpm,
                    freshness_sla_hours=d.default_freshness_sla_hours,
                    requires_target_url=d.requires_target_url,
                    supports_reviews=d.supports_reviews,
                    supports_individual_reviews=d.supports_individual_reviews,
                    license_notes=d.license_notes,
                    version=d.version,
                    org_lifecycle_state=state,
                    configured_count=len(org_cfgs),
                )
            )
        await self.session.commit()
        return out

    async def get_registry_connector(
        self, user: User, *, connector_key: str, organization_id: UUID | None = None
    ) -> ConnectorRegistryOut:
        all_items = await self.list_registry(user, organization_id=organization_id)
        target = connector_key.strip().lower()
        for item in all_items:
            if item.connector_key == target:
                return item
        raise NotFoundError(f"Connector '{connector_key}' is not registered")

    # ------------------------------------------------------------------ Configurations
    async def create_configuration(
        self, user: User, payload: ConnectorConfigurationCreateRequest
    ) -> ConnectorConfigurationOut:
        org_id = await self._resolve_org_id(user, payload.organization_id, write=True)
        await self._sync_registry_table()
        adapter = self.registry.get(payload.connector_key)

        dup = (
            await self.session.execute(
                select(ConnectorConfiguration).where(
                    ConnectorConfiguration.organization_id == org_id,
                    ConnectorConfiguration.name == payload.name.strip(),
                )
            )
        ).scalar_one_or_none()
        if dup is not None:
            raise ConflictError(f"Connector configuration named '{payload.name}' already exists.")

        # Validate SSRF immediately when target_url is configured in settings
        cfg_url = str((payload.config_settings or {}).get("target_url") or "").strip()
        if cfg_url:
            await validate_external_url(
                cfg_url,
                allowed_domains=payload.allowed_domains,
                resolve_dns=True,
            )

        encrypted = self.vault.encrypt_credentials(payload.credentials)
        hint = SecretVault.build_hint(payload.credentials)
        pol_in = payload.policy or SourcePolicyPayload(permission_granted=False)

        lifecycle = self.registry.resolve_lifecycle_state(
            adapter,
            is_configured=True,
            enabled=payload.enabled,
            permission_granted=pol_in.permission_granted,
            credentials=payload.credentials,
            last_health_passed=None,  # NEVER ACTIVE prior to verified health test
            target_url_present=bool(cfg_url),
        )

        cfg = ConnectorConfiguration(
            organization_id=org_id,
            connector_key=adapter.descriptor.connector_key,
            market_id=payload.market_id,
            created_by_id=user.id,
            name=payload.name.strip(),
            enabled=payload.enabled,
            lifecycle_state=lifecycle.value,
            config_settings=dict(payload.config_settings or {}),
            encrypted_credentials=encrypted or None,
            credential_hint=hint,
            allowed_domains=list(payload.allowed_domains or []),
            custom_rate_limit_rpm=payload.custom_rate_limit_rpm,
            freshness_window_hours=payload.freshness_window_hours,
        )
        self.session.add(cfg)
        await self.session.flush()

        policy_row = SourcePolicy(
            organization_id=org_id,
            configuration_id=cfg.id,
            connector_key=adapter.descriptor.connector_key,
            permission_granted=pol_in.permission_granted,
            permission_evidence_note=pol_in.permission_evidence_note,
            allowed_domains=list(pol_in.allowed_domains or payload.allowed_domains),
            allowed_countries=[c.upper() for c in pol_in.allowed_countries],
            allowed_categories=[c.lower() for c in pol_in.allowed_categories],
            license_type=pol_in.license_type or adapter.descriptor.license_notes[:120] or None,
            attribution_required=pol_in.attribution_required,
            retention_days=pol_in.retention_days,
            respects_robots_txt=pol_in.respects_robots_txt,
            proxy_allowed=pol_in.proxy_allowed,
            updated_by_id=user.id,
        )
        self.session.add(policy_row)
        await self.session.commit()
        return await self.get_configuration(user, configuration_id=cfg.id, organization_id=org_id)

    async def list_configurations(
        self, user: User, *, organization_id: UUID | None = None
    ) -> list[ConnectorConfigurationOut]:
        org_id = await self._resolve_org_id(user, organization_id)
        stmt = (
            select(ConnectorConfiguration)
            .options(selectinload(ConnectorConfiguration.policy))
            .where(ConnectorConfiguration.organization_id == org_id)
            .order_by(ConnectorConfiguration.created_at.desc())
        )
        rows = list((await self.session.execute(stmt)).scalars().all())
        return [self._to_config_out(r) for r in rows]

    async def _load_cfg(
        self,
        user: User,
        *,
        configuration_id: UUID,
        organization_id: UUID | None,
        write: bool = False,
    ) -> ConnectorConfiguration:
        cfg = (
            await self.session.execute(
                select(ConnectorConfiguration)
                .options(selectinload(ConnectorConfiguration.policy))
                .where(ConnectorConfiguration.id == configuration_id)
            )
        ).scalar_one_or_none()
        if cfg is None:
            raise NotFoundError("Connector configuration not found")
        if organization_id is not None and organization_id != cfg.organization_id:
            await require_organization_membership(
                self.session, organization_id=organization_id, user_id=user.id
            )
            raise NotFoundError("Connector configuration not found")
        await require_organization_membership(
            self.session,
            organization_id=cfg.organization_id,
            user_id=user.id,
            allowed_roles=WRITE_ROLES if write else None,
        )
        return cfg

    async def get_configuration(
        self, user: User, *, configuration_id: UUID, organization_id: UUID | None = None
    ) -> ConnectorConfigurationOut:
        cfg = await self._load_cfg(
            user, configuration_id=configuration_id, organization_id=organization_id
        )
        return self._to_config_out(cfg)

    async def update_configuration(
        self,
        user: User,
        *,
        configuration_id: UUID,
        payload: ConnectorConfigurationUpdateRequest,
    ) -> ConnectorConfigurationOut:
        cfg = await self._load_cfg(
            user,
            configuration_id=configuration_id,
            organization_id=payload.organization_id,
            write=True,
        )
        adapter = self.registry.get(cfg.connector_key)
        if payload.name is not None:
            cfg.name = payload.name.strip()
        if payload.market_id is not None:
            cfg.market_id = payload.market_id
        if payload.enabled is not None:
            cfg.enabled = payload.enabled
        if payload.allowed_domains is not None:
            cfg.allowed_domains = list(payload.allowed_domains)
        if payload.config_settings is not None:
            merged = dict(cfg.config_settings or {})
            merged.update(payload.config_settings)
            cfg_url = str(merged.get("target_url") or "").strip()
            if cfg_url:
                await validate_external_url(
                    cfg_url,
                    allowed_domains=cfg.allowed_domains,
                    resolve_dns=True,
                )
            cfg.config_settings = merged
        if payload.clear_credentials:
            cfg.encrypted_credentials = None
            cfg.credential_hint = None
        elif payload.credentials is not None:
            merged_creds = self.vault.decrypt_credentials(cfg.encrypted_credentials)
            merged_creds.update(payload.credentials)
            cfg.encrypted_credentials = self.vault.encrypt_credentials(merged_creds) or None
            cfg.credential_hint = SecretVault.build_hint(merged_creds)
        if payload.custom_rate_limit_rpm is not None:
            cfg.custom_rate_limit_rpm = payload.custom_rate_limit_rpm
        if payload.freshness_window_hours is not None:
            cfg.freshness_window_hours = payload.freshness_window_hours
        if payload.policy is not None:
            if cfg.policy is None:
                cfg.policy = SourcePolicy(
                    organization_id=cfg.organization_id,
                    configuration_id=cfg.id,
                    connector_key=cfg.connector_key,
                )
                self.session.add(cfg.policy)
            cfg.policy.permission_granted = payload.policy.permission_granted
            cfg.policy.permission_evidence_note = payload.policy.permission_evidence_note
            cfg.policy.allowed_domains = list(payload.policy.allowed_domains)
            cfg.policy.allowed_countries = [c.upper() for c in payload.policy.allowed_countries]
            cfg.policy.allowed_categories = [c.lower() for c in payload.policy.allowed_categories]
            cfg.policy.license_type = payload.policy.license_type
            cfg.policy.attribution_required = payload.policy.attribution_required
            cfg.policy.retention_days = payload.policy.retention_days
            cfg.policy.respects_robots_txt = payload.policy.respects_robots_txt
            cfg.policy.proxy_allowed = payload.policy.proxy_allowed
            cfg.policy.updated_by_id = user.id

        creds_now = self.vault.decrypt_credentials(cfg.encrypted_credentials)
        # Re-evaluating lifecycle: modifying credentials/policy resets health until re-tested!
        reset_health = payload.credentials is not None or payload.clear_credentials
        cfg_url_now = str((cfg.config_settings or {}).get("target_url") or "").strip()
        cfg.lifecycle_state = self.registry.resolve_lifecycle_state(
            adapter,
            is_configured=True,
            enabled=cfg.enabled,
            permission_granted=bool(cfg.policy and cfg.policy.permission_granted),
            credentials=creds_now,
            last_health_passed=(
                None if reset_health else (True if cfg.lifecycle_state == "ACTIVE" else None)
            ),
            target_url_present=bool(cfg_url_now),
        ).value
        await self.session.commit()
        return await self.get_configuration(
            user, configuration_id=cfg.id, organization_id=cfg.organization_id
        )

    async def delete_configuration(
        self, user: User, *, configuration_id: UUID, organization_id: UUID | None = None
    ) -> None:
        cfg = await self._load_cfg(
            user, configuration_id=configuration_id, organization_id=organization_id, write=True
        )
        await self.session.delete(cfg)
        await self.session.commit()

    # ------------------------------------------------------------------ Health Checks
    async def test_connection(
        self, user: User, *, configuration_id: UUID, organization_id: UUID | None = None
    ) -> ConnectorHealthCheckOut:
        cfg = await self._load_cfg(
            user, configuration_id=configuration_id, organization_id=organization_id, write=True
        )
        adapter = self.registry.get(cfg.connector_key)
        creds = self.vault.decrypt_credentials(cfg.encrypted_credentials)
        policy = cfg.policy
        cfg_url = str((cfg.config_settings or {}).get("target_url") or "").strip() or None
        decision = await self.governance.evaluate(
            descriptor=adapter.descriptor,
            enabled=cfg.enabled,
            permission_granted=bool(policy and policy.permission_granted),
            credentials=creds,
            allowed_domains=list(
                (policy.allowed_domains if policy and policy.allowed_domains else None)
                or cfg.allowed_domains
                or []
            ),
            allowed_countries=list(policy.allowed_countries) if policy else [],
            allowed_categories=list(policy.allowed_categories) if policy else [],
            target_url=cfg_url,
            settings_payload=cfg.config_settings,
            validate_dns=True,
        )
        now = datetime.now(UTC)
        if not decision.allowed:
            cfg.lifecycle_state = decision.lifecycle_state.value
            cfg.last_tested_at = now
            cfg.last_error = decision.reason
            hc = ConnectorHealthCheck(
                organization_id=cfg.organization_id,
                configuration_id=cfg.id,
                status=decision.lifecycle_state.value,
                healthy=False,
                message=decision.reason or "Source governance policy rejected connection test.",
                checked_at=now,
            )
            self.session.add(hc)
            await self.session.commit()
            return ConnectorHealthCheckOut(
                id=hc.id,
                configuration_id=cfg.id,
                status=hc.status,
                healthy=hc.healthy,
                message=hc.message,
                details=hc.details,
                checked_at=hc.checked_at,
            )

        res = await adapter.test_connection(
            settings_payload=cfg.config_settings,
            credentials=creds,
            http_client=self._http_client,
        )
        cfg.lifecycle_state = res.lifecycle_state.value
        cfg.last_tested_at = now
        cfg.last_error = None if res.healthy else res.message

        hc = ConnectorHealthCheck(
            organization_id=cfg.organization_id,
            configuration_id=cfg.id,
            status=res.lifecycle_state.value,
            healthy=res.healthy,
            latency_ms=res.latency_ms,
            http_status=res.http_status,
            message=res.message,
            details=res.details,
            checked_at=now,
        )
        self.session.add(hc)
        if not res.healthy:
            await self._emit_connector_alert(
                organization_id=cfg.organization_id,
                connector_key=cfg.connector_key,
                title=f"Connector health check failed: {cfg.name}",
                message=res.message,
            )
        await self.session.commit()
        return ConnectorHealthCheckOut(
            id=hc.id,
            configuration_id=cfg.id,
            status=hc.status,
            healthy=hc.healthy,
            latency_ms=hc.latency_ms,
            http_status=hc.http_status,
            message=hc.message,
            details=hc.details,
            checked_at=hc.checked_at,
        )

    async def get_health_history(
        self, user: User, *, configuration_id: UUID, organization_id: UUID | None = None
    ) -> list[ConnectorHealthCheckOut]:
        cfg = await self._load_cfg(
            user, configuration_id=configuration_id, organization_id=organization_id
        )
        rows = list(
            (
                await self.session.execute(
                    select(ConnectorHealthCheck)
                    .where(ConnectorHealthCheck.configuration_id == cfg.id)
                    .order_by(desc(ConnectorHealthCheck.checked_at))
                    .limit(25)
                )
            )
            .scalars()
            .all()
        )
        return [
            ConnectorHealthCheckOut(
                id=r.id,
                configuration_id=r.configuration_id,
                status=r.status,
                healthy=r.healthy,
                latency_ms=r.latency_ms,
                http_status=r.http_status,
                message=r.message,
                details=dict(r.details or {}),
                checked_at=r.checked_at,
            )
            for r in rows
        ]

    # ------------------------------------------------------------------ Synchronizations
    async def trigger_sync(
        self,
        user: User,
        *,
        configuration_id: UUID,
        payload: ConnectorSyncTriggerRequest,
    ) -> ConnectorSyncRunOut:
        cfg = await self._load_cfg(
            user,
            configuration_id=configuration_id,
            organization_id=payload.organization_id,
            write=True,
        )
        adapter = self.registry.get(cfg.connector_key)

        if payload.idempotency_key:
            existing = (
                await self.session.execute(
                    select(ConnectorSyncRun)
                    .options(selectinload(ConnectorSyncRun.events))
                    .where(
                        ConnectorSyncRun.organization_id == cfg.organization_id,
                        ConnectorSyncRun.idempotency_key == payload.idempotency_key,
                    )
                )
            ).scalar_one_or_none()
            if existing is not None:
                return self._to_sync_out(existing)

        market: Market | None = None
        if payload.market_id is not None:
            market = (
                await self.session.execute(select(Market).where(Market.id == payload.market_id))
            ).scalar_one_or_none()
        elif payload.country_code:
            market = await resolve_market_by_country_code(self.session, payload.country_code)
        elif cfg.market_id is not None:
            market = (
                await self.session.execute(select(Market).where(Market.id == cfg.market_id))
            ).scalar_one_or_none()

        country_code = (
            payload.country_code
            or (market.country_code if market else None)
            or (
                adapter.descriptor.supported_countries[0]
                if adapter.descriptor.supported_countries
                else "US"
            )
        ).upper()
        currency_code = (
            market.currency_code
            if market
            else {"IN": "INR", "US": "USD", "GB": "GBP", "DE": "EUR"}.get(country_code, "USD")
        ).upper()
        target_url = (
            payload.target_url
            or str((cfg.config_settings or {}).get("target_url") or "").strip()
            or None
        )
        query = (
            payload.query
            or str((cfg.config_settings or {}).get("default_query") or "").strip()
            or None
        )

        sync_run = ConnectorSyncRun(
            organization_id=cfg.organization_id,
            configuration_id=cfg.id,
            market_id=market.id if market else cfg.market_id,
            triggered_by_id=user.id,
            connector_key=cfg.connector_key,
            trigger_type="manual",
            status="queued",
            idempotency_key=payload.idempotency_key,
            target_url=target_url,
            query=query,
        )
        self.session.add(sync_run)
        await self.session.flush()

        try:
            completed_run = await self._orchestrator.execute_sync(
                self.session,
                adapter=adapter,
                config=cfg,
                sync_run=sync_run,
                http_client=self._http_client,
                redis_client=self.redis_client,
                market=market,
                country_code=country_code,
                currency_code=currency_code,
                query=query,
                target_url=target_url,
                max_items=payload.max_items,
                force_refresh=payload.force_refresh,
                use_proxy=payload.use_proxy,
            )
        except PermissionGovernanceError:
            raise

        if completed_run.status == "failed":
            await self._emit_connector_alert(
                organization_id=cfg.organization_id,
                connector_key=cfg.connector_key,
                title=f"Connector sync failed: {cfg.name}",
                message=completed_run.error_summary or "Collection execution error",
            )
            await self.session.commit()

        reloaded = (
            await self.session.execute(
                select(ConnectorSyncRun)
                .options(selectinload(ConnectorSyncRun.events))
                .where(ConnectorSyncRun.id == completed_run.id)
            )
        ).scalar_one()
        return self._to_sync_out(reloaded)

    async def list_sync_runs(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
        configuration_id: UUID | None = None,
        limit: int = 50,
    ) -> list[ConnectorSyncRunOut]:
        org_id = await self._resolve_org_id(user, organization_id)
        stmt = (
            select(ConnectorSyncRun)
            .options(selectinload(ConnectorSyncRun.events))
            .where(ConnectorSyncRun.organization_id == org_id)
            .order_by(desc(ConnectorSyncRun.created_at))
            .limit(limit)
        )
        if configuration_id is not None:
            stmt = stmt.where(ConnectorSyncRun.configuration_id == configuration_id)
        rows = list((await self.session.execute(stmt)).scalars().all())
        return [self._to_sync_out(r) for r in rows]

    async def get_sync_run(
        self, user: User, *, run_id: UUID, organization_id: UUID | None = None
    ) -> ConnectorSyncRunOut:
        run = (
            await self.session.execute(
                select(ConnectorSyncRun)
                .options(selectinload(ConnectorSyncRun.events))
                .where(ConnectorSyncRun.id == run_id)
            )
        ).scalar_one_or_none()
        if run is None:
            raise NotFoundError("Connector sync run not found")
        if organization_id is not None and organization_id != run.organization_id:
            await require_organization_membership(
                self.session, organization_id=organization_id, user_id=user.id
            )
            raise NotFoundError("Connector sync run not found")
        await require_organization_membership(
            self.session, organization_id=run.organization_id, user_id=user.id
        )
        return self._to_sync_out(run)

    async def cancel_sync_run(
        self, user: User, *, run_id: UUID, organization_id: UUID | None = None
    ) -> ConnectorSyncRunOut:
        run = (
            await self.session.execute(
                select(ConnectorSyncRun)
                .options(selectinload(ConnectorSyncRun.events))
                .where(ConnectorSyncRun.id == run_id)
            )
        ).scalar_one_or_none()
        if run is None:
            raise NotFoundError("Connector sync run not found")
        if organization_id is not None and organization_id != run.organization_id:
            await require_organization_membership(
                self.session, organization_id=organization_id, user_id=user.id
            )
            raise NotFoundError("Connector sync run not found")
        await require_organization_membership(
            self.session,
            organization_id=run.organization_id,
            user_id=user.id,
            allowed_roles=WRITE_ROLES,
        )
        if run.status in ("completed", "failed", "cancelled"):
            raise ConflictError(f"Sync run already in terminal status '{run.status}'.")
        if self.redis_client is not None:
            try:
                await self.redis_client.set(f"{CANCEL_KEY_PREFIX}{run.id}", "1", ex=3600)
            except Exception as exc:
                logger.warning("Redis cancel key write failed (%s)", exc)
        now = datetime.now(UTC)
        run.status = "cancelled"
        run.cancelled_at = now
        run.completed_at = now
        await self.session.commit()
        return await self.get_sync_run(user, run_id=run.id, organization_id=run.organization_id)

    # ------------------------------------------------------------------ Coverage Intelligence
    async def get_coverage(
        self, user: User, *, organization_id: UUID | None = None
    ) -> dict[str, Any]:
        org_id = await self._resolve_org_id(user, organization_id)
        return await self.quality.evaluate_coverage(self.session, organization_id=org_id)

    # ------------------------------------------------------------------ Product Entity Matching
    async def evaluate_product_matches(
        self, user: User, *, payload: ProductMatchEvaluateRequest
    ) -> list[ProductMatchReviewOut]:
        org_id = await self._resolve_org_id(user, payload.organization_id, write=True)
        prods = list(
            (
                await self.session.execute(
                    select(Product)
                    .where(Product.organization_id == org_id)
                    .order_by(desc(Product.collected_at))
                    .limit(120)
                )
            )
            .scalars()
            .all()
        )
        for cand in self.resolver.discover_candidates(prods, limit=payload.limit):
            a_id, b_id = sorted([cand.primary_product_id, cand.candidate_product_id], key=str)
            existing = (
                await self.session.execute(
                    select(ProductMatchReview).where(
                        ProductMatchReview.organization_id == org_id,
                        ProductMatchReview.primary_product_id == a_id,
                        ProductMatchReview.candidate_product_id == b_id,
                    )
                )
            ).scalar_one_or_none()
            if existing is None:
                self.session.add(
                    ProductMatchReview(
                        organization_id=org_id,
                        primary_product_id=a_id,
                        candidate_product_id=b_id,
                        classification=cand.classification.value,
                        review_status="pending_review",
                        confidence_score=cand.confidence_score,
                        matched_identifiers=cand.matched_identifiers,
                        conflicts=cand.conflicts,
                        evidence_summary=cand.evidence_summary,
                        methodology=cand.methodology,
                    )
                )
        await self.session.commit()
        return await self.list_product_matches(user, organization_id=org_id, limit=payload.limit)

    async def list_product_matches(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
        review_status: str | None = None,
        limit: int = 50,
    ) -> list[ProductMatchReviewOut]:
        org_id = await self._resolve_org_id(user, organization_id)
        stmt = (
            select(ProductMatchReview)
            .where(ProductMatchReview.organization_id == org_id)
            .order_by(
                desc(ProductMatchReview.confidence_score), desc(ProductMatchReview.created_at)
            )
            .limit(limit)
        )
        if review_status:
            stmt = stmt.where(ProductMatchReview.review_status == review_status)
        rows = list((await self.session.execute(stmt)).scalars().all())
        if not rows:
            return []

        prod_ids = {r.primary_product_id for r in rows} | {r.candidate_product_id for r in rows}
        prods = {
            p.id: p
            for p in (await self.session.execute(select(Product).where(Product.id.in_(prod_ids))))
            .scalars()
            .all()
        }
        return [self._to_match_out(r, prods) for r in rows]

    async def get_product_match(
        self, user: User, *, match_id: UUID, organization_id: UUID | None = None
    ) -> ProductMatchReviewOut:
        row = (
            await self.session.execute(
                select(ProductMatchReview).where(ProductMatchReview.id == match_id)
            )
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundError("Product match review record not found")
        if organization_id is not None and organization_id != row.organization_id:
            await require_organization_membership(
                self.session, organization_id=organization_id, user_id=user.id
            )
            raise NotFoundError("Product match review record not found")
        await require_organization_membership(
            self.session, organization_id=row.organization_id, user_id=user.id
        )
        prods = {
            p.id: p
            for p in (
                await self.session.execute(
                    select(Product).where(
                        Product.id.in_([row.primary_product_id, row.candidate_product_id])
                    )
                )
            )
            .scalars()
            .all()
        }
        return self._to_match_out(row, prods)

    async def review_product_match(
        self,
        user: User,
        *,
        match_id: UUID,
        payload: ProductMatchReviewActionRequest,
    ) -> ProductMatchReviewOut:
        row = (
            await self.session.execute(
                select(ProductMatchReview).where(ProductMatchReview.id == match_id)
            )
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundError("Product match review record not found")
        if payload.organization_id is not None and payload.organization_id != row.organization_id:
            await require_organization_membership(
                self.session, organization_id=payload.organization_id, user_id=user.id
            )
            raise NotFoundError("Product match review record not found")
        await require_organization_membership(
            self.session,
            organization_id=row.organization_id,
            user_id=user.id,
            allowed_roles=WRITE_ROLES,
        )
        row.review_status = payload.review_status
        if payload.classification is not None:
            row.classification = payload.classification.value
        elif payload.review_status == "rejected":
            row.classification = "REJECTED"
        row.reviewed_by_id = user.id
        row.reviewed_at = datetime.now(UTC)
        row.review_note = payload.review_note
        await self.session.commit()
        return await self.get_product_match(
            user, match_id=row.id, organization_id=row.organization_id
        )

    @staticmethod
    def _to_match_out(row: ProductMatchReview, prods: dict[UUID, Product]) -> ProductMatchReviewOut:
        def _brief(pid: UUID) -> ProductSummaryBriefOut | None:
            p = prods.get(pid)
            if p is None:
                return None
            return ProductSummaryBriefOut(
                id=p.id,
                title=p.title,
                brand=p.brand,
                gtin=p.gtin,
                sku=p.sku,
                model_number=p.model_number,
                source_id=p.source_id,
                product_url=p.product_url,
            )

        return ProductMatchReviewOut(
            id=row.id,
            organization_id=row.organization_id,
            primary_product_id=row.primary_product_id,
            candidate_product_id=row.candidate_product_id,
            classification=row.classification,
            review_status=row.review_status,
            confidence_score=float(row.confidence_score),
            matched_identifiers=list(row.matched_identifiers or []),
            conflicts=list(row.conflicts or []),
            evidence_summary=dict(row.evidence_summary or {}),
            methodology=row.methodology,
            reviewed_by_id=row.reviewed_by_id,
            reviewed_at=row.reviewed_at,
            review_note=row.review_note,
            primary_product=_brief(row.primary_product_id),
            candidate_product=_brief(row.candidate_product_id),
            created_at=row.created_at,
            updated_at=row.updated_at,
        )
