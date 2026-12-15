"""Versioned Phase 4 Competitive Intelligence and Analytics endpoints."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Query, status

from app.api.deps import CurrentUser, DbSession, RedisClient
from app.core.config import get_settings
from app.database.session import get_session_factory
from app.schemas.analytics import (
    AnalyticsInsightsResponse,
    AnalyticsRefreshAccepted,
    CompetitorBenchmarkResponse,
    DataQualityResponse,
    MarketOpportunitiesResponse,
    PricingAnalyticsResponse,
    PricingHistoryResponse,
    ProductComparisonResponse,
    ReviewAnalyticsResponse,
)
from app.services.analytics import AnalyticsService, run_background_analytics_refresh

router = APIRouter(prefix="/analytics", tags=["Analytics"])


@router.get(
    "/pricing",
    response_model=PricingAnalyticsResponse,
    summary="Get competitive pricing analytics and match differentials",
)
async def get_pricing_analytics(
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
    country_code: str | None = Query(default=None),
    target_currency: str | None = Query(default=None),
    competitor_id: UUID | None = Query(default=None),
    product_id: UUID | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> PricingAnalyticsResponse:
    return await AnalyticsService(
        session, settings=get_settings(), redis_client=redis_client
    ).get_pricing_analytics(
        current_user,
        organization_id=organization_id,
        country_code=country_code,
        target_currency=target_currency,
        competitor_id=competitor_id,
        product_id=product_id,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/pricing/history",
    response_model=PricingHistoryResponse,
    summary="Get historical price observations and normalized pricing index",
)
async def get_pricing_history(
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
    product_id: UUID | None = Query(default=None),
    country_code: str | None = Query(default=None),
    target_currency: str | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> PricingHistoryResponse:
    return await AnalyticsService(
        session, settings=get_settings(), redis_client=redis_client
    ).get_pricing_history(
        current_user,
        organization_id=organization_id,
        product_id=product_id,
        country_code=country_code,
        target_currency=target_currency,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/competitors",
    response_model=CompetitorBenchmarkResponse,
    summary="Get deterministic competitor benchmarking comparisons",
)
async def get_competitor_benchmarks(
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
    country_code: str | None = Query(default=None),
    target_currency: str | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> CompetitorBenchmarkResponse:
    return await AnalyticsService(
        session, settings=get_settings(), redis_client=redis_client
    ).get_competitor_benchmarks(
        current_user,
        organization_id=organization_id,
        country_code=country_code,
        target_currency=target_currency,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/reviews",
    response_model=ReviewAnalyticsResponse,
    summary="Get review sentiment distribution, topic classification, and trends",
)
async def get_review_analytics(
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
    country_code: str | None = Query(default=None),
    competitor_id: UUID | None = Query(default=None),
    product_id: UUID | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> ReviewAnalyticsResponse:
    return await AnalyticsService(
        session, settings=get_settings(), redis_client=redis_client
    ).get_review_analytics(
        current_user,
        organization_id=organization_id,
        country_code=country_code,
        competitor_id=competitor_id,
        product_id=product_id,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/product-comparison",
    response_model=ProductComparisonResponse,
    summary="Get side-by-side structured product feature comparison",
)
async def get_product_comparison(
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
    product_ids: list[UUID] | None = Query(default=None),
    country_code: str | None = Query(default=None),
    target_currency: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> ProductComparisonResponse:
    return await AnalyticsService(
        session, settings=get_settings(), redis_client=redis_client
    ).get_product_comparisons(
        current_user,
        organization_id=organization_id,
        product_ids=product_ids,
        country_code=country_code,
        target_currency=target_currency,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/opportunities",
    response_model=MarketOpportunitiesResponse,
    summary="Get deterministic market gap and product opportunities",
)
async def get_opportunities(
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
    country_code: str | None = Query(default=None),
    opportunity_type: str | None = Query(default=None),
    target_currency: str | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> MarketOpportunitiesResponse:
    return await AnalyticsService(
        session, settings=get_settings(), redis_client=redis_client
    ).get_opportunities(
        current_user,
        organization_id=organization_id,
        country_code=country_code,
        opportunity_type=opportunity_type,
        target_currency=target_currency,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/insights",
    response_model=AnalyticsInsightsResponse,
    summary="List evidence-backed competitive intelligence insights",
)
async def get_insights(
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
    insight_type: str | None = Query(default=None),
    country_code: str | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> AnalyticsInsightsResponse:
    return await AnalyticsService(
        session, settings=get_settings(), redis_client=redis_client
    ).get_insights(
        current_user,
        organization_id=organization_id,
        insight_type=insight_type,
        country_code=country_code,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/data-quality",
    response_model=DataQualityResponse,
    summary="Get intelligence quality trust score and missing/stale/conflict audit",
)
async def get_data_quality(
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
) -> DataQualityResponse:
    return await AnalyticsService(
        session, settings=get_settings(), redis_client=redis_client
    ).get_data_quality(
        current_user,
        organization_id=organization_id,
        date_from=date_from,
        date_to=date_to,
    )


@router.post(
    "/refresh",
    response_model=AnalyticsRefreshAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Schedule background analytics materialization for an organization",
)
async def refresh_analytics_snapshots(
    background_tasks: BackgroundTasks,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID = Query(...),
    target_currency: str | None = Query(default=None),
) -> AnalyticsRefreshAccepted:
    settings = get_settings()
    org_id = await AnalyticsService(
        session, settings=settings, redis_client=redis_client
    ).authorize_refresh(current_user, organization_id=organization_id)
    background_tasks.add_task(
        run_background_analytics_refresh,
        session_factory=get_session_factory(),
        settings=settings,
        redis_client=redis_client,
        organization_id=org_id,
        target_currency=target_currency,
    )
    return AnalyticsRefreshAccepted(
        organization_id=org_id,
        status="scheduled",
        message="Analytics snapshot materialization scheduled cleanly in background.",
    )
