"""Versioned Phase 9 Predictive Market Intelligence & Forecasting API routes."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Query, status

from app.api.deps import CurrentUser, DbSession, RedisClient
from app.core.config import get_settings
from app.forecasting.schemas import (
    AnomalyStatusUpdateRequest,
    BacktestCreateRequest,
    BacktestRunOut,
    EligibilityProductOut,
    EligibilitySummaryOut,
    ForecastCreateRequest,
    ForecastEvaluationOut,
    ForecastModelOut,
    ForecastPredictionOut,
    ForecastRunOut,
    MarketAnomalyOut,
    OverviewForecastDashboardOut,
)
from app.forecasting.service import ForecastingService

router = APIRouter(prefix="/forecasting", tags=["Predictive Forecasting & Anomalies"])


def _svc(session: DbSession, redis_client: RedisClient) -> ForecastingService:
    return ForecastingService(session, settings=get_settings(), redis_client=redis_client)


@router.get(
    "/overview",
    response_model=OverviewForecastDashboardOut,
    summary="Get persisted forecasting overview, sufficiency summary, and recent anomalies",
)
async def get_overview(
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
) -> OverviewForecastDashboardOut:
    return await _svc(session, redis_client).get_overview(
        current_user, organization_id=organization_id
    )


@router.get(
    "/eligibility",
    response_model=EligibilitySummaryOut,
    summary="Assess historical time-series forecasting eligibility across products",
)
async def list_eligibility(
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
) -> EligibilitySummaryOut:
    return await _svc(session, redis_client).list_eligibility(
        current_user, organization_id=organization_id, limit=limit, offset=offset
    )


@router.get(
    "/eligibility/{product_id}",
    response_model=EligibilityProductOut,
    summary="Inspect single product forecasting eligibility and per-model readiness",
)
async def get_product_eligibility(
    product_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
    window_days: int = Query(default=180, ge=7, le=365),
    target_currency: str | None = Query(default=None, max_length=8),
    training_cutoff: datetime | None = Query(default=None),
) -> EligibilityProductOut:
    return await _svc(session, redis_client).get_product_eligibility(
        current_user,
        product_id=product_id,
        organization_id=organization_id,
        window_days=window_days,
        target_currency=target_currency,
        training_cutoff=training_cutoff,
    )


@router.post(
    "/forecasts",
    response_model=ForecastRunOut,
    status_code=status.HTTP_201_CREATED,
    summary="Execute or queue a cutoff-strict deterministic price forecast",
)
async def create_forecast(
    payload: ForecastCreateRequest,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
) -> ForecastRunOut:
    return await _svc(session, redis_client).create_forecast(current_user, payload)


@router.get(
    "/forecasts",
    response_model=list[ForecastRunOut],
    summary="List persisted forecasting runs scoped to organization",
)
async def list_forecasts(
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
    product_id: UUID | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> list[ForecastRunOut]:
    return await _svc(session, redis_client).list_forecasts(
        current_user,
        organization_id=organization_id,
        product_id=product_id,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/forecasts/{forecast_id}",
    response_model=ForecastRunOut,
    summary="Get persisted forecast run details, metrics, and confidence decomposition",
)
async def get_forecast(
    forecast_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
) -> ForecastRunOut:
    return await _svc(session, redis_client).get_forecast(
        current_user, forecast_id=forecast_id, organization_id=organization_id
    )


@router.get(
    "/forecasts/{forecast_id}/predictions",
    response_model=list[ForecastPredictionOut],
    summary="Get prediction horizon intervals for a persisted forecast run",
)
async def get_forecast_predictions(
    forecast_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
) -> list[ForecastPredictionOut]:
    return await _svc(session, redis_client).get_forecast_predictions(
        current_user, forecast_id=forecast_id, organization_id=organization_id
    )


@router.post(
    "/forecasts/{forecast_id}/cancel",
    response_model=ForecastRunOut,
    summary="Cancel a queued or running forecast job",
)
async def cancel_forecast(
    forecast_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
) -> ForecastRunOut:
    return await _svc(session, redis_client).cancel_forecast(
        current_user, forecast_id=forecast_id, organization_id=organization_id
    )


@router.post(
    "/forecasts/{forecast_id}/to-simulation-assumption",
    summary="Generate explicit user-selectable Phase 7 simulation assumptions from a forecast run",
)
async def build_simulation_assumption_seed(
    forecast_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
) -> dict[str, Any]:
    return await _svc(session, redis_client).build_simulation_assumption_seed(
        current_user, forecast_id=forecast_id, organization_id=organization_id
    )


@router.get(
    "/models",
    response_model=list[ForecastModelOut],
    summary="List registered baseline and statistical forecasting models",
)
async def list_models(
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
) -> list[ForecastModelOut]:
    return await _svc(session, redis_client).list_models(
        current_user, organization_id=organization_id
    )


@router.get(
    "/models/{model_id}",
    response_model=ForecastModelOut,
    summary="Get registered forecasting model metadata",
)
async def get_model(
    model_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
) -> ForecastModelOut:
    return await _svc(session, redis_client).get_model(
        current_user, model_id=model_id, organization_id=organization_id
    )


@router.get(
    "/models/{model_id}/evaluations",
    response_model=list[ForecastEvaluationOut],
    summary="List rolling-origin backtesting evaluations for a specific model",
)
async def get_model_evaluations(
    model_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
) -> list[ForecastEvaluationOut]:
    return await _svc(session, redis_client).get_model_evaluations(
        current_user, model_id=model_id, organization_id=organization_id, limit=limit
    )


@router.post(
    "/backtests",
    response_model=BacktestRunOut,
    status_code=status.HTTP_201_CREATED,
    summary="Execute rolling-origin backtesting across eligible models vs Naive baseline",
)
async def create_backtest(
    payload: BacktestCreateRequest,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
) -> BacktestRunOut:
    return await _svc(session, redis_client).create_backtest(current_user, payload)


@router.get(
    "/backtests",
    response_model=list[ForecastEvaluationOut],
    summary="List persisted time-series backtest evaluations",
)
async def list_backtests(
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
    product_id: UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
) -> list[ForecastEvaluationOut]:
    return await _svc(session, redis_client).list_backtests(
        current_user, organization_id=organization_id, product_id=product_id, limit=limit
    )


@router.get(
    "/backtests/{backtest_id}",
    response_model=ForecastEvaluationOut,
    summary="Get persisted backtest evaluation details",
)
async def get_backtest(
    backtest_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
) -> ForecastEvaluationOut:
    return await _svc(session, redis_client).get_backtest(
        current_user, backtest_id=backtest_id, organization_id=organization_id
    )


@router.post(
    "/anomalies/scan",
    response_model=list[MarketAnomalyOut],
    status_code=status.HTTP_201_CREATED,
    summary="Run deterministic market and data-quality anomaly detection scan",
)
async def scan_anomalies(
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
    window_days: int = Query(default=90, ge=7, le=365),
) -> list[MarketAnomalyOut]:
    return await _svc(session, redis_client).scan_anomalies(
        current_user, organization_id=organization_id, window_days=window_days
    )


@router.get(
    "/anomalies",
    response_model=list[MarketAnomalyOut],
    summary="List persisted pricing, divergence, discount, and quality anomalies",
)
async def list_anomalies(
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    severity: str | None = Query(default=None),
    refresh: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=100),
) -> list[MarketAnomalyOut]:
    return await _svc(session, redis_client).list_anomalies(
        current_user,
        organization_id=organization_id,
        status_filter=status_filter,
        severity=severity,
        refresh=refresh,
        limit=limit,
    )


@router.get(
    "/anomalies/{anomaly_id}",
    response_model=MarketAnomalyOut,
    summary="Get persisted market anomaly details and evidence references",
)
async def get_anomaly(
    anomaly_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
) -> MarketAnomalyOut:
    return await _svc(session, redis_client).get_anomaly(
        current_user, anomaly_id=anomaly_id, organization_id=organization_id
    )


@router.patch(
    "/anomalies/{anomaly_id}/status",
    response_model=MarketAnomalyOut,
    summary="Update anomaly human review status (acknowledge / resolve / dismiss)",
)
async def update_anomaly_status(
    anomaly_id: UUID,
    payload: AnomalyStatusUpdateRequest,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
) -> MarketAnomalyOut:
    return await _svc(session, redis_client).update_anomaly_status(
        current_user, anomaly_id=anomaly_id, payload=payload
    )


@router.get(
    "/trends/prices",
    summary="Analyze chronological product price trends and volatility",
)
async def get_price_trends(
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
    window_days: int = Query(default=90, ge=7, le=365),
) -> dict[str, Any]:
    return await _svc(session, redis_client).get_price_trends(
        current_user, organization_id=organization_id, window_days=window_days
    )


@router.get(
    "/trends/competitors",
    summary="Analyze historical competitor price movements and stability without intent claims",
)
async def get_competitor_trends(
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
    window_days: int = Query(default=90, ge=7, le=365),
) -> dict[str, Any]:
    return await _svc(session, redis_client).get_competitor_trends(
        current_user, organization_id=organization_id, window_days=window_days
    )


@router.get(
    "/trends/discounts",
    summary="Analyze historical observed discounts and frequency",
)
async def get_discount_trends(
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
    window_days: int = Query(default=90, ge=7, le=365),
) -> dict[str, Any]:
    return await _svc(session, redis_client).get_discount_trends(
        current_user, organization_id=organization_id, window_days=window_days
    )


@router.get(
    "/trends/availability",
    summary="Analyze historical availability transitions and insufficient-data forecasting gate",
)
async def get_availability_trends(
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
    window_days: int = Query(default=90, ge=7, le=365),
) -> dict[str, Any]:
    return await _svc(session, redis_client).get_availability_trends(
        current_user, organization_id=organization_id, window_days=window_days
    )
