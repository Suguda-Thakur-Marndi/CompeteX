"""Orchestrator executing bounded, reproducible Phase 7 simulation runs."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.llm.provider import BaseModelProvider
from app.analytics.fx_provider import BaseExchangeRateProvider
from app.core.config import Settings
from app.core.exceptions import AppError
from app.models.analytics import ReviewTopic
from app.models.simulation import SimulationScenario, SimulationScenarioType
from app.simulation.assumptions import normalize_assumptions
from app.simulation.baseline_builder import SimulationBaselineBuilder
from app.simulation.calculations import calculate_scenario_results
from app.simulation.confidence import compute_simulation_confidence
from app.simulation.interpreter import SimulationInterpreter
from app.simulation.schemas import (
    SimulationAssumptionInput,
    SimulationAssumptionOut,
    SimulationBaselineOut,
    SimulationFxRecord,
    SimulationInterpretationOut,
    SimulationResultMetricOut,
    SimulationRunExecuteRequest,
)
from app.strategic_intelligence.schemas import ConfidenceBreakdown

CALCULATION_VERSION = "sim-v1.0.0"


class SimulationEngine:
    """Executes deterministic baseline construction, Decimal math, confidence, and explanation."""

    def __init__(
        self,
        *,
        settings: Settings,
        fx_provider: BaseExchangeRateProvider,
        model_provider: BaseModelProvider | None = None,
    ) -> None:
        self.settings = settings
        self.fx_provider = fx_provider
        self.stale_days = settings.analytics_stale_days
        self.baseline_builder = SimulationBaselineBuilder(
            fx_provider=fx_provider, stale_days=self.stale_days
        )
        self.interpreter = SimulationInterpreter(settings=settings, model_provider=model_provider)

    async def execute(
        self,
        session: AsyncSession,
        *,
        scenario: SimulationScenario,
        explicit_assumptions: list[SimulationAssumptionInput],
        request: SimulationRunExecuteRequest,
    ) -> tuple[
        SimulationBaselineOut,
        list[SimulationAssumptionOut],
        list[SimulationResultMetricOut],
        list[SimulationFxRecord],
        ConfidenceBreakdown,
        list[str],
        SimulationInterpretationOut,
    ]:
        """Execute one bounded simulation run cleanly without side effects."""
        return await asyncio.wait_for(
            self._run_internal(
                session=session,
                scenario=scenario,
                explicit_assumptions=explicit_assumptions,
                request=request,
            ),
            timeout=35.0,
        )

    async def _run_internal(
        self,
        *,
        session: AsyncSession,
        scenario: SimulationScenario,
        explicit_assumptions: list[SimulationAssumptionInput],
        request: SimulationRunExecuteRequest,
    ) -> tuple[
        SimulationBaselineOut,
        list[SimulationAssumptionOut],
        list[SimulationResultMetricOut],
        list[SimulationFxRecord],
        ConfidenceBreakdown,
        list[str],
        SimulationInterpretationOut,
    ]:
        scenario_type = SimulationScenarioType(scenario.scenario_type)
        target_currency = request.target_currency or scenario.target_currency
        if target_currency:
            target_currency = target_currency.strip().upper()

        comp_raw = (scenario.config_payload or {}).get("competitor_id")
        comp_id: UUID | None = None
        if comp_raw:
            try:
                comp_id = UUID(str(comp_raw))
            except ValueError as exc:
                raise AppError(
                    f"Invalid competitor_id UUID in config_payload: {comp_raw!r}",
                    code="SIMULATION_VALIDATION_ERROR",
                    status_code=422,
                ) from exc

        eff_date = request.effective_date
        if eff_date is None and (scenario.config_payload or {}).get("effective_date"):
            from datetime import date

            eff_date = date.fromisoformat(str(scenario.config_payload["effective_date"])[:10])

        baseline, fx_records = await self.baseline_builder.build(
            session,
            organization_id=scenario.organization_id,
            product_id=scenario.product_id,
            market_id=scenario.market_id,
            competitor_id=comp_id,
            target_currency=target_currency,
            effective_date=eff_date,
            fx_fallback_policy=request.fx_fallback_policy,
        )

        assumptions_out = normalize_assumptions(
            explicit_inputs=explicit_assumptions,
            config_payload=scenario.config_payload or {},
            baseline=baseline,
            target_currency=target_currency,
        )

        results = calculate_scenario_results(
            scenario_type=scenario_type,
            config_payload=scenario.config_payload or {},
            baseline=baseline,
            assumptions=assumptions_out,
        )

        review_cnt = int(
            (
                await session.execute(
                    select(func.count(ReviewTopic.id)).where(
                        ReviewTopic.organization_id == scenario.organization_id
                    )
                )
            ).scalar()
            or 0
        )

        now = datetime.now(UTC)
        confidence, warnings = compute_simulation_confidence(
            scenario_type=scenario_type,
            baseline=baseline,
            assumptions=assumptions_out,
            fx_records=fx_records,
            review_count=review_cnt,
            stale_days=self.stale_days,
            now=now,
        )

        interpretation = await self.interpreter.interpret(
            scenario_name=scenario.name,
            scenario_type=scenario_type,
            baseline=baseline,
            assumptions=assumptions_out,
            results=results,
            warnings=warnings,
            use_ai=request.include_ai_interpretation,
        )

        return (
            baseline,
            assumptions_out,
            results,
            fx_records,
            confidence,
            warnings,
            interpretation,
        )
