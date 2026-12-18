"""Service facade for Phase 9 Forecasting API, bounded concurrency, RBAC, and caching."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from collections import Counter
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from redis.exceptions import RedisError
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.analytics.fx_provider import build_exchange_rate_provider
from app.core.config import Settings
from app.core.exceptions import AppError, ConflictError, NotFoundError
from app.forecasting.anomaly_detection import MarketAnomalyDetector
from app.forecasting.data_preparation import TimeSeriesDataPreparer
from app.forecasting.forecast_engine import ForecastingEngine
from app.forecasting.model_registry import get_model_spec, sync_model_registry
from app.forecasting.schemas import (
    AnomalyStatusUpdateRequest,
    BacktestCreateRequest,
    BacktestRunOut,
    EligibilityProductOut,
    EligibilitySummaryOut,
    ForecastCreateRequest,
    ForecastEvaluationOut,
    ForecastModelOut,
    ForecastRunOut,
    MarketAnomalyOut,
    OverviewForecastDashboardOut,
)
from app.forecasting.trend_analysis import MarketTrendAnalyzer
from app.models.forecasting import (
    ForecastEligibility,
    ForecastEvaluation,
    ForecastJob,
    ForecastModelRegistry,
    ForecastRun,
    ForecastStatus,
    MarketAnomaly,
)
from app.models.membership import OrganizationRole
from app.models.product import Product
from app.models.user import User
from app.repositories.organization import OrganizationRepository
from app.services.common import require_organization_membership

logger = logging.getLogger(__name__)

WRITE_ROLES = {
    OrganizationRole.OWNER,
    OrganizationRole.ADMIN,
    OrganizationRole.MEMBER,
}
FORECAST_CANCEL_KEY_PREFIX = "forecast:cancel:"


class ForecastingService:
    """Orchestrates tenant-scoped forecasting workflows with bounded concurrency & caching."""

    _semaphores: dict[int, asyncio.Semaphore] = {}

    def __init__(
        self,
        session: AsyncSession,
        *,
        settings: Settings,
        redis_client: Any = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.redis_client = redis_client
        self.fx_provider = build_exchange_rate_provider(settings, redis_client=redis_client)
        self.preparer = TimeSeriesDataPreparer(
            fx_provider=self.fx_provider,
            stale_days=settings.forecast_stale_days,
        )
        self.engine = ForecastingEngine(settings=settings, fx_provider=self.fx_provider)
        self.anomaly_detector = MarketAnomalyDetector(
            settings=settings,
            fx_provider=self.fx_provider,
        )
        self.trend_analyzer = MarketTrendAnalyzer(stale_days=settings.forecast_stale_days)

    @classmethod
    def _semaphore(cls, max_conc: int) -> asyncio.Semaphore:
        sem = cls._semaphores.get(max_conc)
        if sem is None:
            sem = asyncio.Semaphore(max(1, max_conc))
            cls._semaphores[max_conc] = sem
        return sem

    async def _resolve_org_id(
        self,
        user: User,
        organization_id: UUID | None,
        *,
        write: bool = False,
    ) -> UUID:
        org_id = organization_id
        if org_id is None:
            org_rows = await OrganizationRepository(self.session).list_for_user(user.id)
            if org_rows:
                org_id = org_rows[0][0].id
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

    async def build_simulation_assumption_seed(
        self,
        user: User,
        *,
        forecast_id: UUID,
        organization_id: UUID | None = None,
    ) -> dict[str, Any]:
        """Convert persisted Phase 9 forecast estimate into Phase 7 simulation assumptions."""
        run = await self.get_forecast(
            user, forecast_id=forecast_id, organization_id=organization_id
        )
        if not run.predictions:
            raise ConflictError(
                "Forecast run has no numeric point predictions to seed simulation assumptions."
            )
        end_pred = run.predictions[-1]
        return {
            "source_forecast_run_id": str(run.id),
            "product_id": str(run.product_id) if run.product_id else None,
            "market_id": str(run.market_id) if run.market_id else None,
            "target_currency": run.currency_code,
            "proposed_price": str(end_pred.predicted_price),
            "assumptions": [
                {
                    "assumption_key": "proposed_price",
                    "assumption_value": str(end_pred.predicted_price),
                    "unit": "currency",
                    "currency": run.currency_code,
                    "source_type": "user_input",
                    "source_reference": (
                        f"phase9_forecast:{run.id}:model={run.model_key}:"
                        f"horizon={run.horizon_days}d"
                    ),
                }
            ],
            "note": (
                "Forecast estimate imported as an explicit user-selectable simulation assumption "
                "(distinct from observed historical prices)."
            ),
        }

    async def _cache_get(self, key: str) -> dict[str, Any] | None:
        if self.redis_client is None:
            return None
        try:
            raw = await self.redis_client.get(key)
            if raw:
                return json.loads(raw)
        except (RedisError, ValueError, TypeError):
            return None
        return None

    async def _cache_set(self, key: str, payload: dict[str, Any]) -> None:
        if self.redis_client is None:
            return
        try:
            await self.redis_client.set(
                key,
                json.dumps(payload),
                ex=max(10, self.settings.forecast_cache_ttl_seconds),
            )
        except (RedisError, TypeError):
            return

    async def list_eligibility(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> EligibilitySummaryOut:
        org_id = await self._resolve_org_id(user, organization_id)
        bounded_limit = min(max(1, limit), self.settings.forecast_max_products_per_request)

        prod_stmt = (
            select(Product)
            .where(Product.organization_id == org_id)
            .order_by(desc(Product.collected_at))
            .offset(offset)
            .limit(bounded_limit)
        )
        products = list((await self.session.execute(prod_stmt)).scalars().all())

        all_count = len(
            list(
                (
                    await self.session.execute(
                        select(Product.id).where(Product.organization_id == org_id)
                    )
                )
                .scalars()
                .all()
            )
        )

        items: list[EligibilityProductOut] = []
        counts: Counter[str] = Counter()
        for prod in products:
            series = await self.preparer.prepare_series(
                self.session,
                organization_id=org_id,
                product_id=prod.id,
                window_days=180,
            )
            if series is None:
                continue
            elig = self.preparer.assess_eligibility(series)
            counts[elig.overall_status.value] += 1
            items.append(
                EligibilityProductOut(
                    product_id=elig.product_id,
                    product_title=elig.product_title,
                    competitor_name=elig.competitor_name,
                    country_code=elig.country_code,
                    currency_code=elig.currency_code,
                    training_cutoff=elig.training_cutoff,
                    overall_status=elig.overall_status,
                    reasons=elig.reasons,
                    observation_count=elig.observation_count,
                    distinct_days=elig.distinct_days,
                    span_days=elig.span_days,
                    zero_or_invalid_count=elig.zero_or_invalid_count,
                    duplicate_timestamps_count=elig.duplicate_timestamps_count,
                    missing_periods_count=elig.missing_periods_count,
                    data_freshness=elig.data_freshness,
                    eligible_models=elig.eligible_models,
                    supported_horizons=elig.supported_horizons,
                    blocked_horizons=elig.blocked_horizons,
                    model_eligibility=elig.model_eligibility,
                )
            )

        return EligibilitySummaryOut(
            organization_id=org_id,
            evaluated_at=datetime.now(UTC),
            total_products=all_count,
            status_counts=dict(counts),
            items=items,
            methodology=(
                "Eligibility evaluated deterministically using distinct days, freshness SLA, "
                "zero-price isolation, and per-model span thresholds without fabricating gaps."
            ),
        )

    async def get_product_eligibility(
        self,
        user: User,
        *,
        product_id: UUID,
        organization_id: UUID | None = None,
        window_days: int = 180,
        target_currency: str | None = None,
        training_cutoff: datetime | None = None,
    ) -> EligibilityProductOut:
        org_id = await self._resolve_org_id(user, organization_id)
        bounded_win = min(max(7, window_days), self.settings.forecast_max_window_days)
        series = await self.preparer.prepare_series(
            self.session,
            organization_id=org_id,
            product_id=product_id,
            window_days=bounded_win,
            target_currency=target_currency,
            training_cutoff=training_cutoff,
        )
        if series is None:
            raise NotFoundError("Product not found in organization scope.")
        elig = self.preparer.assess_eligibility(series)
        return EligibilityProductOut(
            product_id=elig.product_id,
            product_title=elig.product_title,
            competitor_name=elig.competitor_name,
            country_code=elig.country_code,
            currency_code=elig.currency_code,
            training_cutoff=elig.training_cutoff,
            overall_status=elig.overall_status,
            reasons=elig.reasons,
            observation_count=elig.observation_count,
            distinct_days=elig.distinct_days,
            span_days=elig.span_days,
            zero_or_invalid_count=elig.zero_or_invalid_count,
            duplicate_timestamps_count=elig.duplicate_timestamps_count,
            missing_periods_count=elig.missing_periods_count,
            data_freshness=elig.data_freshness,
            eligible_models=elig.eligible_models,
            supported_horizons=elig.supported_horizons,
            blocked_horizons=elig.blocked_horizons,
            model_eligibility=elig.model_eligibility,
        )

    async def create_forecast(
        self,
        user: User,
        payload: ForecastCreateRequest,
    ) -> ForecastRunOut:
        org_id = await self._resolve_org_id(user, payload.organization_id, write=True)

        if payload.horizon_days > self.settings.forecast_max_horizon_days:
            max_h = self.settings.forecast_max_horizon_days
            raise AppError(
                f"Requested horizon exceeds max supported limit ({max_h}d).",
                code="FORECAST_HORIZON_EXCEEDED",
                status_code=422,
            )

        if payload.model_key:
            get_model_spec(payload.model_key)

        if payload.idempotency_key:
            existing_job = (
                await self.session.execute(
                    select(ForecastJob).where(
                        ForecastJob.organization_id == org_id,
                        ForecastJob.idempotency_key == payload.idempotency_key,
                    )
                )
            ).scalar_one_or_none()
            if existing_job is not None:
                existing_run = (
                    await self.session.execute(
                        select(ForecastRun)
                        .options(selectinload(ForecastRun.predictions))
                        .where(ForecastRun.job_id == existing_job.id)
                    )
                ).scalar_one_or_none()
                if existing_run is not None:
                    return ForecastRunOut.model_validate(existing_run)

        bounded_window = min(payload.window_days, self.settings.forecast_max_window_days)
        now = datetime.now(UTC)

        job = ForecastJob(
            organization_id=org_id,
            created_by_id=user.id,
            job_type="price_forecast",
            status=ForecastStatus.QUEUED.value
            if payload.async_mode
            else ForecastStatus.RUNNING.value,
            idempotency_key=payload.idempotency_key,
            request_payload=payload.model_dump(mode="json"),
            started_at=now if not payload.async_mode else None,
        )
        self.session.add(job)
        await self.session.flush()

        if payload.async_mode:
            # Create durable queued run so caller can track or cancel via /forecasts/{id}/cancel
            series = await self.preparer.prepare_series(
                self.session,
                organization_id=org_id,
                product_id=payload.product_id,
                training_cutoff=payload.training_cutoff,
                window_days=bounded_window,
                target_currency=payload.target_currency,
                fx_fallback_policy=payload.fx_fallback_policy,
                market_id=payload.market_id,
            )
            if series is None:
                raise NotFoundError("Product not found in organization scope.")
            run = ForecastRun(
                organization_id=org_id,
                job_id=job.id,
                created_by_id=user.id,
                product_id=series.product_id,
                competitor_id=series.competitor_id,
                market_id=series.market_id,
                product_title_snapshot=series.product_title,
                currency_code=series.currency_code,
                target_currency=series.target_currency,
                fx_fallback_policy=payload.fx_fallback_policy,
                fx_provenance_summary={},
                model_key=(payload.model_key or "naive").lower(),
                model_version="1.0.0",
                horizon_days=payload.horizon_days,
                window_days=bounded_window,
                training_cutoff=series.training_cutoff,
                eligibility_status=ForecastEligibility.INSUFFICIENT_DATA.value,
                eligibility_reasons=["Queued for asynchronous forecast processing."],
                confidence_tier="INSUFFICIENT",
                confidence_factors={},
                data_freshness=series.data_freshness,
                input_observation_count=len(series.valid_points),
                input_distinct_days=len(series.daily_series),
                input_span_days=0,
                input_observation_ids=[],
                historical_series_snapshot=[],
                baseline_comparison={},
                status=ForecastStatus.QUEUED.value,
                narrative_summary="Queued forecast execution.",
                methodology="Queued",
                interval_methodology="Pending",
                limitations=[],
            )
            self.session.add(run)
            await self.session.commit()
            loaded_q = (
                await self.session.execute(
                    select(ForecastRun)
                    .options(selectinload(ForecastRun.predictions))
                    .where(ForecastRun.id == run.id)
                )
            ).scalar_one()
            return ForecastRunOut.model_validate(loaded_q)

        async with self._semaphore(self.settings.forecast_max_concurrency):
            run = await self.engine.execute_forecast(
                self.session,
                organization_id=org_id,
                product_id=payload.product_id,
                horizon_days=payload.horizon_days,
                window_days=bounded_window,
                requested_model_key=payload.model_key,
                market_id=payload.market_id,
                target_currency=payload.target_currency,
                fx_fallback_policy=payload.fx_fallback_policy,
                training_cutoff=payload.training_cutoff,
                include_ai_explanation=payload.include_ai_explanation,
                job_id=job.id,
                created_by_id=user.id,
            )
            job.status = run.status
            job.completed_at = datetime.now(UTC)
            await self.session.commit()

        loaded = (
            await self.session.execute(
                select(ForecastRun)
                .options(selectinload(ForecastRun.predictions))
                .where(ForecastRun.id == run.id)
            )
        ).scalar_one()
        return ForecastRunOut.model_validate(loaded)

    async def list_forecasts(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
        product_id: UUID | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> list[ForecastRunOut]:
        org_id = await self._resolve_org_id(user, organization_id)
        stmt = (
            select(ForecastRun)
            .options(selectinload(ForecastRun.predictions))
            .where(ForecastRun.organization_id == org_id)
            .order_by(desc(ForecastRun.created_at))
            .offset(offset)
            .limit(min(limit, 100))
        )
        if product_id is not None:
            stmt = stmt.where(ForecastRun.product_id == product_id)
        rows = list((await self.session.execute(stmt)).scalars().all())
        return [ForecastRunOut.model_validate(r) for r in rows]

    async def get_forecast(
        self,
        user: User,
        *,
        forecast_id: UUID,
        organization_id: UUID | None = None,
    ) -> ForecastRunOut:
        org_id = await self._resolve_org_id(user, organization_id)
        row = (
            await self.session.execute(
                select(ForecastRun)
                .options(selectinload(ForecastRun.predictions))
                .where(ForecastRun.id == forecast_id)
            )
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundError("Forecast run not found.")
        if row.organization_id != org_id:
            await require_organization_membership(
                self.session, organization_id=row.organization_id, user_id=user.id
            )
        return ForecastRunOut.model_validate(row)

    async def get_forecast_predictions(
        self,
        user: User,
        *,
        forecast_id: UUID,
        organization_id: UUID | None = None,
    ) -> list[Any]:
        run_out = await self.get_forecast(
            user, forecast_id=forecast_id, organization_id=organization_id
        )
        return run_out.predictions

    async def cancel_forecast(
        self,
        user: User,
        *,
        forecast_id: UUID,
        organization_id: UUID | None = None,
    ) -> ForecastRunOut:
        org_id = await self._resolve_org_id(user, organization_id, write=True)
        row = (
            await self.session.execute(
                select(ForecastRun)
                .options(selectinload(ForecastRun.predictions))
                .where(ForecastRun.id == forecast_id)
            )
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundError("Forecast run not found.")
        if row.organization_id != org_id:
            await require_organization_membership(
                self.session,
                organization_id=row.organization_id,
                user_id=user.id,
                allowed_roles=WRITE_ROLES,
            )

        if row.status not in {ForecastStatus.QUEUED.value, ForecastStatus.RUNNING.value}:
            raise ConflictError(f"Forecast run in status '{row.status}' cannot be cancelled.")

        now = datetime.now(UTC)
        row.status = ForecastStatus.CANCELLED.value
        if row.job_id is not None:
            job = await self.session.get(ForecastJob, row.job_id)
            if job is not None:
                job.status = ForecastStatus.CANCELLED.value
                job.cancellation_requested_at = now
                job.completed_at = now
            if self.redis_client is not None:
                with contextlib.suppress(RedisError):
                    await self.redis_client.set(
                        f"{FORECAST_CANCEL_KEY_PREFIX}{row.job_id}", "1", ex=3600
                    )
        await self.session.commit()
        return ForecastRunOut.model_validate(row)

    async def list_models(
        self, user: User, *, organization_id: UUID | None = None
    ) -> list[ForecastModelOut]:
        await self._resolve_org_id(user, organization_id)
        await sync_model_registry(self.session)
        await self.session.commit()
        rows = list((await self.session.execute(select(ForecastModelRegistry))).scalars().all())
        return [ForecastModelOut.model_validate(r) for r in rows]

    async def get_model(
        self, user: User, *, model_id: UUID, organization_id: UUID | None = None
    ) -> ForecastModelOut:
        await self._resolve_org_id(user, organization_id)
        await sync_model_registry(self.session)
        await self.session.commit()
        row = await self.session.get(ForecastModelRegistry, model_id)
        if row is None:
            raise NotFoundError("Forecasting model not found.")
        return ForecastModelOut.model_validate(row)

    async def get_model_evaluations(
        self,
        user: User,
        *,
        model_id: UUID,
        organization_id: UUID | None = None,
        limit: int = 25,
    ) -> list[ForecastEvaluationOut]:
        org_id = await self._resolve_org_id(user, organization_id)
        model = await self.session.get(ForecastModelRegistry, model_id)
        if model is None:
            raise NotFoundError("Forecasting model not found.")
        stmt = (
            select(ForecastEvaluation)
            .where(
                ForecastEvaluation.organization_id == org_id,
                ForecastEvaluation.model_key == model.model_key,
            )
            .order_by(desc(ForecastEvaluation.evaluated_at))
            .limit(min(limit, 100))
        )
        rows = list((await self.session.execute(stmt)).scalars().all())
        return [ForecastEvaluationOut.model_validate(r) for r in rows]

    async def create_backtest(self, user: User, payload: BacktestCreateRequest) -> BacktestRunOut:
        org_id = await self._resolve_org_id(user, payload.organization_id, write=True)
        async with self._semaphore(self.settings.forecast_max_concurrency):
            series, eligibility, eval_rows, winner = await self.engine.execute_backtest(
                self.session,
                organization_id=org_id,
                product_id=payload.product_id,
                market_id=payload.market_id,
                model_key=payload.model_key,
                eval_horizon=payload.eval_horizon,
                window_days=min(payload.window_days, self.settings.forecast_max_window_days),
                target_currency=payload.target_currency,
                fx_fallback_policy=payload.fx_fallback_policy,
                training_cutoff=payload.training_cutoff,
            )
        await self.session.commit()
        return BacktestRunOut(
            organization_id=org_id,
            product_id=series.product_id,
            currency_code=series.currency_code,
            eligibility_status=eligibility.overall_status,
            recommended_model_key=winner.model_key if winner else None,
            evaluations=[ForecastEvaluationOut.model_validate(r) for r in eval_rows],
            limitations=series.limitations + eligibility.reasons,
        )

    async def list_backtests(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
        product_id: UUID | None = None,
        limit: int = 50,
    ) -> list[ForecastEvaluationOut]:
        org_id = await self._resolve_org_id(user, organization_id)
        stmt = (
            select(ForecastEvaluation)
            .where(ForecastEvaluation.organization_id == org_id)
            .order_by(desc(ForecastEvaluation.evaluated_at))
            .limit(min(limit, 100))
        )
        if product_id is not None:
            stmt = stmt.where(ForecastEvaluation.product_id == product_id)
        rows = list((await self.session.execute(stmt)).scalars().all())
        return [ForecastEvaluationOut.model_validate(r) for r in rows]

    async def get_backtest(
        self,
        user: User,
        *,
        backtest_id: UUID,
        organization_id: UUID | None = None,
    ) -> ForecastEvaluationOut:
        org_id = await self._resolve_org_id(user, organization_id)
        row = await self.session.get(ForecastEvaluation, backtest_id)
        if row is None:
            raise NotFoundError("Backtest evaluation not found.")
        if row.organization_id != org_id:
            await require_organization_membership(
                self.session, organization_id=row.organization_id, user_id=user.id
            )
        return ForecastEvaluationOut.model_validate(row)

    async def scan_anomalies(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
        window_days: int = 90,
    ) -> list[MarketAnomalyOut]:
        org_id = await self._resolve_org_id(user, organization_id, write=True)
        await self.anomaly_detector.scan_organization(
            self.session,
            organization_id=org_id,
            window_days=min(window_days, self.settings.forecast_max_window_days),
        )
        await self.session.commit()
        return await self.list_anomalies(user, organization_id=org_id, refresh=False)

    async def list_anomalies(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
        status_filter: str | None = None,
        severity: str | None = None,
        refresh: bool = False,
        limit: int = 50,
    ) -> list[MarketAnomalyOut]:
        org_id = await self._resolve_org_id(user, organization_id)
        if refresh:
            await self.anomaly_detector.scan_organization(
                self.session, organization_id=org_id, emit_alerts=False
            )
            await self.session.commit()
        stmt = (
            select(MarketAnomaly)
            .where(MarketAnomaly.organization_id == org_id)
            .order_by(desc(MarketAnomaly.detected_at))
            .limit(min(limit, 100))
        )
        if status_filter:
            stmt = stmt.where(MarketAnomaly.status == status_filter)
        if severity:
            stmt = stmt.where(MarketAnomaly.severity == severity)
        rows = list((await self.session.execute(stmt)).scalars().all())
        return [MarketAnomalyOut.model_validate(r) for r in rows]

    async def get_anomaly(
        self,
        user: User,
        *,
        anomaly_id: UUID,
        organization_id: UUID | None = None,
    ) -> MarketAnomalyOut:
        org_id = await self._resolve_org_id(user, organization_id)
        row = await self.session.get(MarketAnomaly, anomaly_id)
        if row is None:
            raise NotFoundError("Market anomaly not found.")
        if row.organization_id != org_id:
            await require_organization_membership(
                self.session, organization_id=row.organization_id, user_id=user.id
            )
        return MarketAnomalyOut.model_validate(row)

    async def update_anomaly_status(
        self,
        user: User,
        *,
        anomaly_id: UUID,
        payload: AnomalyStatusUpdateRequest,
    ) -> MarketAnomalyOut:
        org_id = await self._resolve_org_id(user, payload.organization_id, write=True)
        row = await self.session.get(MarketAnomaly, anomaly_id)
        if row is None:
            raise NotFoundError("Market anomaly not found.")
        if row.organization_id != org_id:
            await require_organization_membership(
                self.session,
                organization_id=row.organization_id,
                user_id=user.id,
                allowed_roles=WRITE_ROLES,
            )
        row.status = payload.status.value
        row.reviewed_by_id = user.id
        row.reviewed_at = datetime.now(UTC)
        if payload.resolution_note is not None:
            row.resolution_note = payload.resolution_note.strip()
        await self.session.commit()
        return MarketAnomalyOut.model_validate(row)

    async def get_overview(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
    ) -> OverviewForecastDashboardOut:
        org_id = await self._resolve_org_id(user, organization_id)
        elig_summary = await self.list_eligibility(user, organization_id=org_id, limit=20)
        models_out = await self.list_models(user, organization_id=org_id)
        runs = await self.list_forecasts(user, organization_id=org_id, limit=15)
        anomalies = await self.list_anomalies(user, organization_id=org_id, limit=15)

        dist = elig_summary.status_counts
        return OverviewForecastDashboardOut(
            organization_id=org_id,
            total_products=elig_summary.total_products,
            eligible_products_count=dist.get(ForecastEligibility.ELIGIBLE.value, 0),
            limited_history_count=dist.get(ForecastEligibility.LIMITED_HISTORY.value, 0),
            insufficient_data_count=dist.get(ForecastEligibility.INSUFFICIENT_DATA.value, 0),
            stale_or_invalid_count=(
                dist.get(ForecastEligibility.STALE_DATA.value, 0)
                + dist.get(ForecastEligibility.INVALID_HISTORY.value, 0)
            ),
            active_runs_count=sum(
                1
                for r in runs
                if r.status in {ForecastStatus.QUEUED.value, ForecastStatus.RUNNING.value}
            ),
            completed_runs_count=sum(1 for r in runs if r.status == ForecastStatus.COMPLETED.value),
            validated_models_count=sum(1 for m in models_out if m.validation_status == "VALIDATED"),
            open_anomalies_count=sum(1 for a in anomalies if a.status == "open"),
            eligibility_distribution=dist,
            recent_runs=runs,
            recent_anomalies=anomalies,
            model_statuses=[
                {"model_key": m.model_key, "validation_status": m.validation_status}
                for m in models_out
            ],
        )

    async def get_price_trends(
        self, user: User, *, organization_id: UUID | None = None, window_days: int = 90
    ) -> dict[str, Any]:
        org_id = await self._resolve_org_id(user, organization_id)
        cache_key = f"forecast:trends:prices:{org_id}:{window_days}"
        cached = await self._cache_get(cache_key)
        if cached is not None:
            return cached
        res = await self.trend_analyzer.get_price_trends(
            self.session, organization_id=org_id, window_days=window_days
        )
        await self._cache_set(cache_key, res)
        return res

    async def get_competitor_trends(
        self, user: User, *, organization_id: UUID | None = None, window_days: int = 90
    ) -> dict[str, Any]:
        org_id = await self._resolve_org_id(user, organization_id)
        return await self.trend_analyzer.get_competitor_trends(
            self.session, organization_id=org_id, window_days=window_days
        )

    async def get_discount_trends(
        self, user: User, *, organization_id: UUID | None = None, window_days: int = 90
    ) -> dict[str, Any]:
        org_id = await self._resolve_org_id(user, organization_id)
        return await self.trend_analyzer.get_discount_trends(
            self.session, organization_id=org_id, window_days=window_days
        )

    async def get_availability_trends(
        self, user: User, *, organization_id: UUID | None = None, window_days: int = 90
    ) -> dict[str, Any]:
        org_id = await self._resolve_org_id(user, organization_id)
        return await self.trend_analyzer.get_availability_trends(
            self.session, organization_id=org_id, window_days=window_days
        )
