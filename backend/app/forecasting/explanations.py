"""Bounded AI narrative interpreter strictly constrained to persisted forecast outputs."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from pydantic import BaseModel, Field

from app.agents.llm.provider import BaseModelProvider, LangChainModelProvider, ModelProviderError
from app.core.config import Settings
from app.forecasting.models import (
    FORECAST_DISCLAIMER,
    BacktestModelResult,
    ConfidenceAssessment,
    EligibilityAssessment,
    PreparedSeries,
)
from app.strategic_intelligence.evidence import redact_pii

logger = logging.getLogger(__name__)

_UNSUPPORTED_FORECAST_CLAIM_RE = re.compile(
    r"\b(guaranteed\s+price|will\s+definitely|certain\s+to\s+(rise|drop|increase|decrease)|"
    r"market\s+share\s+will|revenue\s+will\s+increase|guaranteed\s+demand|proven\s+demand)\b",
    re.IGNORECASE,
)

FORECAST_SYSTEM_PROMPT = """You are a principal quantitative market analyst for CompeteX AI.
Strict integrity rules:
1. Reference ONLY observed counts, training windows, currency codes, point predictions,
   prediction intervals, and backtest MAE/RMSE numbers provided in the prompt.
2. NEVER invent historical prices, demand estimates, sales volumes, or market share.
3. NEVER present forecasts or prediction intervals as certain or guaranteed future outcomes.
4. Explicitly state key limitations (insufficient seasonality, sparse observations, gap counts,
   or whether the model failed to beat the Naive baseline)."""


class ForecastLLMOutput(BaseModel):
    summary: str = Field(max_length=1200)
    caveats: list[str] = Field(default_factory=list, max_length=6)


class ForecastExplanationGenerator:
    """Produces transparent natural-language explanations grounded in deterministic run data."""

    def __init__(
        self,
        *,
        settings: Settings,
        model_provider: BaseModelProvider | None = None,
    ) -> None:
        self.settings = settings
        self.model_provider = model_provider or LangChainModelProvider(settings)

    def build_deterministic_summary(
        self,
        *,
        series: PreparedSeries,
        eligibility: EligibilityAssessment,
        model_key: str,
        horizon_days: int,
        last_observed: float | None,
        horizon_end_forecast: float | None,
        lower_end: str | None,
        upper_end: str | None,
        backtest: BacktestModelResult | None,
        confidence: ConfidenceAssessment,
    ) -> str:
        if not eligibility.eligible_models or horizon_end_forecast is None:
            reasons_txt = " ".join(eligibility.reasons)
            return (
                f"Forecasting omitted for {series.product_title} ({series.currency_code}): "
                f"classified as {eligibility.overall_status.value}. {reasons_txt} "
                f"{FORECAST_DISCLAIMER}"
            )

        delta_txt = ""
        if last_observed is not None and last_observed > 1e-6:
            pct = ((horizon_end_forecast - last_observed) / last_observed) * 100.0
            delta_txt = (
                f" ({pct:+.2f}% vs latest observed daily price "
                f"{last_observed:.2f} {series.currency_code})"
            )

        interval_txt = (
            f" with 90% empirical interval [{lower_end}, {upper_end}] {series.currency_code}"
            if lower_end and upper_end
            else " (prediction interval unavailable due to insufficient residuals)"
        )

        bt_txt = ""
        if backtest and backtest.metrics.mae is not None:
            bt_txt = f" Rolling-origin MAE={backtest.metrics.mae}, RMSE={backtest.metrics.rmse}" + (
                f" vs Naive MAE={backtest.baseline_mae} (beats_baseline={backtest.beats_baseline})."
                if backtest.baseline_mae is not None
                else "."
            )

        return (
            f"Model '{model_key}' projected a {horizon_days}-day estimate of "
            f"{horizon_end_forecast:.2f} {series.currency_code} for {series.product_title}"
            f"{delta_txt}{interval_txt}, conditioned on {eligibility.observation_count} "
            f"observation(s) over {eligibility.distinct_days} distinct day(s).{bt_txt} "
            f"Confidence tier: {confidence.tier.value}. {FORECAST_DISCLAIMER}"
        )

    async def explain(
        self,
        *,
        series: PreparedSeries,
        eligibility: EligibilityAssessment,
        model_key: str,
        horizon_days: int,
        last_observed: float | None,
        horizon_end_forecast: float | None,
        lower_end: str | None,
        upper_end: str | None,
        backtest: BacktestModelResult | None,
        confidence: ConfidenceAssessment,
        use_ai: bool = True,
    ) -> tuple[str, bool, str | None, str | None]:
        det_summary = self.build_deterministic_summary(
            series=series,
            eligibility=eligibility,
            model_key=model_key,
            horizon_days=horizon_days,
            last_observed=last_observed,
            horizon_end_forecast=horizon_end_forecast,
            lower_end=lower_end,
            upper_end=upper_end,
            backtest=backtest,
            confidence=confidence,
        )
        if not use_ai or not self.settings.forecast_ai_enabled or horizon_end_forecast is None:
            return det_summary, False, None, None

        payload: dict[str, Any] = {
            "product": series.product_title,
            "currency": series.currency_code,
            "model_key": model_key,
            "horizon_days": horizon_days,
            "distinct_days": eligibility.distinct_days,
            "observation_count": eligibility.observation_count,
            "last_observed_price": round(last_observed, 4) if last_observed is not None else None,
            "horizon_end_forecast": round(horizon_end_forecast, 4),
            "interval_90": [lower_end, upper_end],
            "confidence_tier": confidence.tier.value,
            "backtest_mae": str(backtest.metrics.mae)
            if backtest and backtest.metrics.mae
            else None,
            "naive_mae": str(backtest.baseline_mae) if backtest and backtest.baseline_mae else None,
            "beats_baseline": backtest.beats_baseline if backtest else None,
            "limitations": series.limitations + eligibility.reasons,
        }
        try:
            resp = await self.model_provider.generate_structured(
                schema=ForecastLLMOutput,
                system_prompt=FORECAST_SYSTEM_PROMPT,
                user_prompt=(
                    "Summarize these verified quantitative forecast outputs without fabricating "
                    f"guarantees or demand claims:\n{json.dumps(payload)}"
                ),
                node_name="forecast_explanation",
                temperature=0.0,
            )
            out: ForecastLLMOutput = resp.parsed
            combined = " ".join([out.summary, *out.caveats])
            if _UNSUPPORTED_FORECAST_CLAIM_RE.search(combined):
                logger.warning(
                    "Rejected unsupported forecast LLM claim; using deterministic fallback."
                )
                return det_summary, False, None, None
            clean_summary = redact_pii(out.summary, max_length=1200)
            return (
                f"{clean_summary} ({FORECAST_DISCLAIMER})",
                True,
                resp.usage.provider,
                resp.usage.model_name,
            )
        except ModelProviderError as exc:
            logger.info("Forecast AI unavailable (%s); using deterministic explanation.", exc)
            return det_summary, False, None, None
        except Exception as exc:  # noqa: BLE001
            logger.warning("Unexpected error generating forecast AI narrative: %s", exc)
            return det_summary, False, None, None
