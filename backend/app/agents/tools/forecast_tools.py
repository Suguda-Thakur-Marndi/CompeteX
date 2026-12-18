"""Controlled Phase 3 agent read-only tool for explaining persisted Phase 9 forecasts."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import desc, select
from sqlalchemy.orm import selectinload

from app.agents.tools.context import AgentToolContext
from app.forecasting.models import FORECAST_DISCLAIMER
from app.models.forecasting import ForecastRun, MarketAnomaly


async def read_persisted_forecasts_and_anomalies(
    ctx: AgentToolContext,
    *,
    product_id: str | None = None,
    limit: int = 10,
) -> dict[str, Any]:
    """Read strictly persisted Phase 9 ForecastRun and MarketAnomaly records for explanations."""
    async with ctx.session_factory() as session:
        run_stmt = (
            select(ForecastRun)
            .options(selectinload(ForecastRun.predictions))
            .where(ForecastRun.organization_id == ctx.organization_id)
            .order_by(desc(ForecastRun.created_at))
            .limit(min(max(1, limit), 25))
        )
        if product_id:
            run_stmt = run_stmt.where(ForecastRun.product_id == UUID(product_id))
        runs = list((await session.execute(run_stmt)).scalars().all())

        anom_stmt = (
            select(MarketAnomaly)
            .where(MarketAnomaly.organization_id == ctx.organization_id)
            .order_by(desc(MarketAnomaly.detected_at))
            .limit(min(max(1, limit), 25))
        )
        if product_id:
            anom_stmt = anom_stmt.where(MarketAnomaly.product_id == UUID(product_id))
        anomalies = list((await session.execute(anom_stmt)).scalars().all())

    return {
        "disclaimer": FORECAST_DISCLAIMER,
        "forecast_runs": [
            {
                "id": str(r.id),
                "product_title": r.product_title_snapshot,
                "model_key": r.model_key,
                "horizon_days": r.horizon_days,
                "currency_code": r.currency_code,
                "eligibility_status": r.eligibility_status,
                "confidence_tier": r.confidence_tier,
                "status": r.status,
                "training_cutoff": r.training_cutoff.isoformat(),
                "terminal_prediction": (
                    {
                        "target_date": r.predictions[-1].target_date.isoformat(),
                        "predicted_price": str(r.predictions[-1].predicted_price),
                        "lower_bound": (
                            str(r.predictions[-1].lower_bound)
                            if r.predictions[-1].lower_bound is not None
                            else None
                        ),
                        "upper_bound": (
                            str(r.predictions[-1].upper_bound)
                            if r.predictions[-1].upper_bound is not None
                            else None
                        ),
                    }
                    if r.predictions
                    else None
                ),
                "limitations": r.limitations,
            }
            for r in runs
        ],
        "anomalies": [
            {
                "id": str(a.id),
                "anomaly_type": a.anomaly_type,
                "severity": a.severity,
                "status": a.status,
                "observed_price": str(a.observed_price),
                "currency_code": a.currency_code,
                "summary": a.summary,
                "observed_at": a.observed_at.isoformat(),
            }
            for a in anomalies
        ],
    }
