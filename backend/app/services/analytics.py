"""Tenant-authorized application service orchestrating Phase 4 analytics modules."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from redis.asyncio import Redis
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.analytics.benchmarking import CompetitorBenchmarkingService
from app.analytics.common import ensure_utc
from app.analytics.comparison import ProductComparisonService
from app.analytics.data_quality import DataQualityFramework
from app.analytics.fx_provider import BaseExchangeRateProvider, build_exchange_rate_provider
from app.analytics.materializer import AnalyticsMaterializer
from app.analytics.opportunities import OpportunityDetectionEngine
from app.analytics.pricing import PricingAnalyticsService
from app.analytics.reviews import ReviewAnalyticsService
from app.core.config import Settings
from app.core.exceptions import AppError
from app.database.session import get_session_factory
from app.models.agent_research import MarketInsight
from app.models.analytics import IntelligenceInsight
from app.models.membership import OrganizationRole
from app.models.user import User
from app.repositories.organization import OrganizationRepository
from app.schemas.analytics import (
    AnalyticsInsightsResponse,
    CompetitorBenchmarkResponse,
    DataQualityResponse,
    MarketOpportunitiesResponse,
    PricingAnalyticsResponse,
    PricingHistoryResponse,
    ProductComparisonResponse,
    ReviewAnalyticsResponse,
)
from app.services.common import require_organization_membership

WRITE_ROLES = {OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MEMBER}


class AnalyticsService:
    """Enforces multi-tenant organization authorization for all Phase 4 analytics queries."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        settings: Settings,
        redis_client: Redis | None = None,
        fx_provider: BaseExchangeRateProvider | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.redis_client = redis_client
        self.fx_provider = fx_provider or build_exchange_rate_provider(
            settings,
            redis_client=redis_client,
            session_factory=get_session_factory(),
        )
        self.org_repo = OrganizationRepository(session)
        self.stale_days = settings.analytics_stale_days

    @staticmethod
    def _validate_date_range(
        date_from: datetime | None,
        date_to: datetime | None,
    ) -> None:
        dt_from = ensure_utc(date_from)
        dt_to = ensure_utc(date_to)
        if dt_from is not None and dt_to is not None and dt_from > dt_to:
            raise AppError(
                "date_from must be less than or equal to date_to",
                code="INVALID_DATE_RANGE",
                status_code=422,
            )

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

    async def get_pricing_analytics(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
        country_code: str | None = None,
        target_currency: str | None = None,
        competitor_id: UUID | None = None,
        product_id: UUID | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> PricingAnalyticsResponse:
        self._validate_date_range(date_from, date_to)
        org_id = await self._resolve_org(user, organization_id)
        if org_id is None:
            return PricingAnalyticsResponse(
                organization_id=None,
                total_count=0,
                limit=limit,
                offset=offset,
                target_currency=target_currency,
                zero_price_observations_count=0,
                missing_price_products_count=0,
                methodology="No active organization workspace selected.",
            )
        svc = PricingAnalyticsService(
            fx_provider=self.fx_provider,
            stale_days=self.stale_days,
            fallback_policy=self.settings.fx_historical_fallback_policy,
        )
        data = await svc.compute_pricing_analytics(
            self.session,
            organization_id=org_id,
            country_code=country_code,
            target_currency=target_currency,
            competitor_id=competitor_id,
            product_id=product_id,
            date_from=date_from,
            date_to=date_to,
            limit=limit,
            offset=offset,
        )
        return PricingAnalyticsResponse(organization_id=org_id, **data)

    async def get_pricing_history(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
        product_id: UUID | None = None,
        country_code: str | None = None,
        target_currency: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        limit: int = 200,
        offset: int = 0,
    ) -> PricingHistoryResponse:
        self._validate_date_range(date_from, date_to)
        org_id = await self._resolve_org(user, organization_id)
        if org_id is None:
            return PricingHistoryResponse(
                organization_id=None,
                total_count=0,
                limit=limit,
                offset=offset,
                target_currency=target_currency,
                methodology="No active organization workspace selected.",
            )
        svc = PricingAnalyticsService(
            fx_provider=self.fx_provider,
            stale_days=self.stale_days,
            fallback_policy=self.settings.fx_historical_fallback_policy,
        )
        data = await svc.compute_pricing_history(
            self.session,
            organization_id=org_id,
            product_id=product_id,
            country_code=country_code,
            target_currency=target_currency,
            date_from=date_from,
            date_to=date_to,
            limit=limit,
            offset=offset,
        )
        return PricingHistoryResponse(organization_id=org_id, **data)

    async def get_competitor_benchmarks(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
        country_code: str | None = None,
        target_currency: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> CompetitorBenchmarkResponse:
        self._validate_date_range(date_from, date_to)
        org_id = await self._resolve_org(user, organization_id)
        if org_id is None:
            return CompetitorBenchmarkResponse(
                organization_id=None,
                total_count=0,
                limit=limit,
                offset=offset,
                target_currency=target_currency,
                methodology="No active organization workspace selected.",
            )
        svc = CompetitorBenchmarkingService(
            fx_provider=self.fx_provider, stale_days=self.stale_days
        )
        data = await svc.compute_benchmarks(
            self.session,
            organization_id=org_id,
            country_code=country_code,
            target_currency=target_currency,
            date_from=date_from,
            date_to=date_to,
            limit=limit,
            offset=offset,
        )
        return CompetitorBenchmarkResponse(organization_id=org_id, **data)

    async def get_review_analytics(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
        country_code: str | None = None,
        competitor_id: UUID | None = None,
        product_id: UUID | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> ReviewAnalyticsResponse:
        self._validate_date_range(date_from, date_to)
        org_id = await self._resolve_org(user, organization_id)
        if org_id is None:
            return ReviewAnalyticsResponse(
                organization_id=None,
                availability_status="unavailable",
                unavailable_reason="No active organization workspace selected.",
                total_reviews=0,
                limit=limit,
                offset=offset,
                methodology="No active organization workspace selected.",
            )
        svc = ReviewAnalyticsService()
        data = await svc.compute_review_analytics(
            self.session,
            organization_id=org_id,
            country_code=country_code,
            competitor_id=competitor_id,
            product_id=product_id,
            date_from=date_from,
            date_to=date_to,
            limit=limit,
            offset=offset,
        )
        return ReviewAnalyticsResponse(organization_id=org_id, **data)

    async def get_product_comparisons(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
        product_ids: list[UUID] | None = None,
        country_code: str | None = None,
        target_currency: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> ProductComparisonResponse:
        org_id = await self._resolve_org(user, organization_id)
        if org_id is None:
            return ProductComparisonResponse(
                organization_id=None,
                total_count=0,
                limit=limit,
                offset=offset,
                methodology="No active organization workspace selected.",
            )
        svc = ProductComparisonService(fx_provider=self.fx_provider)
        data = await svc.compute_comparisons(
            self.session,
            organization_id=org_id,
            product_ids=product_ids,
            country_code=country_code,
            target_currency=target_currency,
            limit=limit,
            offset=offset,
        )
        return ProductComparisonResponse(organization_id=org_id, **data)

    async def get_opportunities(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
        country_code: str | None = None,
        opportunity_type: str | None = None,
        target_currency: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> MarketOpportunitiesResponse:
        self._validate_date_range(date_from, date_to)
        org_id = await self._resolve_org(user, organization_id)
        if org_id is None:
            return MarketOpportunitiesResponse(
                organization_id=None,
                total_count=0,
                limit=limit,
                offset=offset,
                methodology="No active organization workspace selected.",
            )
        engine = OpportunityDetectionEngine(
            fx_provider=self.fx_provider, stale_days=self.stale_days
        )
        data = await engine.detect_opportunities(
            self.session,
            organization_id=org_id,
            country_code=country_code,
            opportunity_type=opportunity_type,
            target_currency=target_currency,
            date_from=date_from,
            date_to=date_to,
            limit=limit,
            offset=offset,
        )
        return MarketOpportunitiesResponse(organization_id=org_id, **data)

    async def get_insights(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
        insight_type: str | None = None,
        country_code: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> AnalyticsInsightsResponse:
        self._validate_date_range(date_from, date_to)
        org_id = await self._resolve_org(user, organization_id)
        if org_id is None:
            return AnalyticsInsightsResponse(
                organization_id=None,
                total_count=0,
                limit=limit,
                offset=offset,
                insights=[],
            )
        norm_type = insight_type.strip().lower() if insight_type else None
        norm_country = country_code.strip().upper() if country_code else None
        dt_from = ensure_utc(date_from)
        dt_to = ensure_utc(date_to)

        # Combine persisted Agent MarketInsights and materialized IntelligenceInsights
        agent_stmt = (
            select(MarketInsight)
            .where(MarketInsight.organization_id == org_id)
            .order_by(desc(MarketInsight.created_at))
        )
        intel_stmt = (
            select(IntelligenceInsight)
            .where(IntelligenceInsight.organization_id == org_id)
            .order_by(desc(IntelligenceInsight.generated_at))
        )
        agent_rows = list((await self.session.execute(agent_stmt)).scalars().all())
        intel_rows = list((await self.session.execute(intel_stmt)).scalars().all())

        merged: list[dict[str, Any]] = []
        for row in agent_rows:
            gen_at = ensure_utc(row.generated_at or row.created_at)
            merged.append(
                {
                    "id": str(row.id),
                    "source_layer": "market_analysis_agent",
                    "execution_id": str(row.execution_id),
                    "insight_type": row.insight_type,
                    "title": row.title,
                    "summary": row.summary,
                    "measured_facts": list(row.measured_facts or []),
                    "interpretations": list(row.interpretations or []),
                    "supporting_evidence_refs": [
                        *([{"product_id": pid} for pid in (row.supporting_product_ids or [])]),
                        *(
                            [
                                {"price_observation_id": pid}
                                for pid in (row.supporting_price_ids or [])
                            ]
                        ),
                        *([{"url": u} for u in (row.evidence_urls or [])]),
                    ],
                    "confidence_score": str(Decimal(str(row.confidence_score))),
                    "quality_status": row.qa_status,
                    "data_limitations": list(row.data_limitations or []),
                    "countries_covered": list(row.countries_covered or []),
                    "generated_at": gen_at.isoformat() if gen_at else None,
                }
            )

        for row in intel_rows:
            gen_at = ensure_utc(row.generated_at)
            merged.append(
                {
                    "id": str(row.id),
                    "source_layer": "deterministic_analytics",
                    "execution_id": str(row.execution_id) if row.execution_id else None,
                    "insight_type": row.insight_type,
                    "title": row.title,
                    "summary": row.summary,
                    "measured_facts": list(row.measured_facts or []),
                    "interpretations": list(row.interpretations or []),
                    "supporting_evidence_refs": list(row.supporting_evidence_refs or []),
                    "confidence_score": str(Decimal(str(row.confidence_score))),
                    "quality_status": row.quality_status,
                    "data_limitations": list(row.data_limitations or []),
                    "countries_covered": list(row.countries_covered or []),
                    "generated_at": gen_at.isoformat() if gen_at else None,
                }
            )

        filtered = [
            ins
            for ins in merged
            if (norm_type is None or ins["insight_type"] == norm_type)
            and (
                norm_country is None
                or not ins["countries_covered"]
                or norm_country in [c.upper() for c in ins["countries_covered"]]
            )
            and (
                dt_from is None
                or (
                    ins["generated_at"] is not None
                    and datetime.fromisoformat(ins["generated_at"]) >= dt_from
                )
            )
            and (
                dt_to is None
                or (
                    ins["generated_at"] is not None
                    and datetime.fromisoformat(ins["generated_at"]) <= dt_to
                )
            )
        ]
        filtered.sort(key=lambda x: x["generated_at"] or "", reverse=True)
        return AnalyticsInsightsResponse(
            organization_id=org_id,
            total_count=len(filtered),
            limit=limit,
            offset=offset,
            insights=filtered[offset : offset + limit],
        )

    async def get_data_quality(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
    ) -> DataQualityResponse:
        self._validate_date_range(date_from, date_to)
        org_id = await self._resolve_org(user, organization_id)
        if org_id is None:
            return DataQualityResponse(
                organization_id=None,
                overall_trust_score="0.0000",
                trust_tier="insufficient_data",
                components={},
                observation_counts={},
                freshness_breakdown={},
                missing_information={},
                conflicting_sources={},
                methodology="No active organization workspace selected.",
            )
        fw = DataQualityFramework(stale_days=self.stale_days)
        data = await fw.evaluate(
            self.session,
            organization_id=org_id,
            date_from=date_from,
            date_to=date_to,
        )
        return DataQualityResponse(organization_id=org_id, **data)

    async def authorize_refresh(
        self,
        user: User,
        *,
        organization_id: UUID,
    ) -> UUID:
        org_id = await self._resolve_org(
            user,
            organization_id,
            allowed_roles=WRITE_ROLES,
        )
        assert org_id is not None
        return org_id


async def run_background_analytics_refresh(
    *,
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
    redis_client: Redis | None,
    organization_id: UUID,
    target_currency: str | None = None,
) -> None:
    """Execute expensive Phase 4 snapshot materialization in an isolated session."""
    fx_provider = build_exchange_rate_provider(settings, redis_client=redis_client)
    materializer = AnalyticsMaterializer(
        fx_provider=fx_provider,
        stale_days=settings.analytics_stale_days,
    )
    async with session_factory() as session:
        await materializer.refresh_for_organization(
            session,
            organization_id=organization_id,
            target_currency=target_currency,
        )
