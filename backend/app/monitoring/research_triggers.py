"""Loop-safe, quota-bounded Phase 5 -> Phase 3 automated research trigger integration."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.jobs.research_manager import ResearchExecutionManager
from app.models.agent_research import (
    ResearchDepth,
    ResearchExecution,
    ResearchExecutionStatus,
)
from app.models.monitoring import AlertEvent, DetectedChange, MonitoringConfiguration
from app.monitoring.config import SEVERITY_RANK

logger = logging.getLogger(__name__)


class AutomatedResearchTriggerService:
    """Translates qualified verified changes into bounded Phase 3 research runs."""

    def __init__(
        self,
        *,
        research_manager: ResearchExecutionManager,
        settings: Settings,
    ) -> None:
        self.research_manager = research_manager
        self.settings = settings

    async def trigger_for_alerts(
        self,
        session: AsyncSession,
        *,
        config: MonitoringConfiguration,
        alerts: list[AlertEvent],
        changes_by_id: dict[UUID, DetectedChange],
        auto_rule_ids: set[UUID],
        now: datetime | None = None,
    ) -> list[ResearchExecution]:
        """Enqueue bounded research runs for qualifying alerts without duplicate/recursive loops."""
        if not alerts:
            return []

        ref_now = now or datetime.now(UTC)
        org_id = config.organization_id
        triggered: list[ResearchExecution] = []

        # Daily organization quota check
        day_cutoff = ref_now - timedelta(hours=24)
        quota_stmt = (
            select(func.count())
            .select_from(ResearchExecution)
            .where(
                ResearchExecution.organization_id == org_id,
                ResearchExecution.trigger_source == "monitoring",
                ResearchExecution.created_at >= day_cutoff,
            )
        )
        used_today = int((await session.execute(quota_stmt)).scalar_one() or 0)
        daily_cap = max(0, int(self.settings.monitoring_max_auto_research_per_day_per_org))
        if used_today >= daily_cap:
            logger.info(
                "Automated research daily quota (%s/%s) reached for organization_id=%s",
                used_today,
                daily_cap,
                org_id,
            )
            return []

        cooldown_cutoff = ref_now - timedelta(
            minutes=max(1, int(self.settings.monitoring_auto_research_cooldown_minutes))
        )
        seen_batch_targets: set[tuple[str, str]] = set()

        for alert in alerts:
            if used_today >= daily_cap:
                break
            change = changes_by_id.get(alert.detected_change_id)
            if change is None or change.verification_status != "verified":
                continue

            rule_wants_auto = (
                alert.alert_rule_id is not None and alert.alert_rule_id in auto_rule_ids
            )
            config_wants_auto = (
                config.auto_research_enabled
                and SEVERITY_RANK.get(alert.severity, 0) >= SEVERITY_RANK["high"]
            )
            if not (rule_wants_auto or config_wants_auto):
                continue

            # Prevent duplicate execution for the exact same change ID
            dup_change_stmt = select(ResearchExecution.id).where(
                ResearchExecution.organization_id == org_id,
                ResearchExecution.trigger_change_id == change.id,
            )
            if (await session.execute(dup_change_stmt)).scalar_one_or_none() is not None:
                continue

            objective, category = _build_research_brief(change)
            batch_key = (change.target_id[:180], category)
            if batch_key in seen_batch_targets:
                continue

            # Prevent overlapping/cooldown duplicate runs on the same target & category
            active_or_recent_stmt = select(ResearchExecution.id).where(
                ResearchExecution.organization_id == org_id,
                ResearchExecution.trigger_source == "monitoring",
                ResearchExecution.brand_or_product == change.target_id[:180],
                ResearchExecution.category == category,
                (
                    ResearchExecution.status.in_(
                        [
                            ResearchExecutionStatus.QUEUED.value,
                            ResearchExecutionStatus.RUNNING.value,
                        ]
                    )
                    | (ResearchExecution.created_at >= cooldown_cutoff)
                ),
            )
            if (await session.execute(active_or_recent_stmt)).scalar_one_or_none() is not None:
                continue
            seen_batch_targets.add(batch_key)

            exec_id = uuid4()
            execution = ResearchExecution(
                id=exec_id,
                organization_id=org_id,
                project_id=None,
                created_by_id=config.created_by_id,
                objective=objective,
                category=category,
                brand_or_product=change.target_id[:180],
                target_countries=[],
                research_depth=ResearchDepth.QUICK.value,
                target_urls=[change.source_url] if change.source_url else [],
                status=ResearchExecutionStatus.QUEUED.value,
                current_node="queued",
                progress_percent=0,
                langgraph_thread_id=str(exec_id),
                checkpoint_ns="",
                max_duration_seconds=min(180, self.settings.agent_default_max_duration_seconds),
                max_iterations=8,
                max_collection_tasks=3,
                max_retries=1,
                max_tokens=min(40000, self.settings.agent_default_max_tokens),
                max_cost_usd=(
                    Decimal(str(self.settings.agent_default_max_cost_usd))
                    if self.settings.agent_default_max_cost_usd is not None
                    else None
                ),
                idempotency_key=f"mon-change-{change.id}",
                trigger_source="monitoring",
                trigger_change_id=change.id,
            )
            session.add(execution)
            await session.flush()
            alert.research_execution_id = execution.id
            await self.research_manager.enqueue_execution(session, execution)
            triggered.append(execution)
            used_today += 1

        return triggered


def _build_research_brief(change: DetectedChange) -> tuple[str, str]:
    """Map verified monitoring change into a focused non-recursive Phase 3 research brief."""
    if change.change_category == "pricing":
        return (
            f"Targeted pricing response analysis for change {change.change_type} "
            f"on target {change.target_id}",
            "Pricing Intelligence",
        )
    if change.change_type == "new_product_discovered":
        return (
            f"Product intelligence evaluation for newly discovered catalog item {change.target_id}",
            "Product Intelligence",
        )
    if change.change_category == "availability":
        return (
            f"Competitor comparison for availability shift ({change.change_type}) "
            f"on target {change.target_id}",
            "Availability & Assortment",
        )
    if change.change_category == "data_quality":
        return (
            f"Source verification & review check triggered by {change.change_type} "
            f"on target {change.target_id}",
            "Quality & Reviews",
        )
    return (
        f"Competitive follow-up analysis for {change.change_type} on target {change.target_id}",
        "Market Intelligence",
    )
