"""Explicit least-privilege Agent-to-Tool allowlist & sandboxed Phase 2-9 adapters."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import desc, select
from sqlalchemy.orm import selectinload

from app.agents.tools.collection_tools import create_and_run_collection_job
from app.agents.tools.product_tools import (
    read_observed_competitor_evidence,
    read_product_observations,
)
from app.agents.tools.source_tools import (
    check_market_configuration,
    list_available_sources,
    list_permitted_org_connectors,
)
from app.analytics.benchmarking import CompetitorBenchmarkingService
from app.analytics.fx_provider import build_exchange_rate_provider
from app.analytics.opportunities import OpportunityDetectionEngine
from app.analytics.pricing import PricingAnalyticsService
from app.analytics.reviews import ReviewAnalyticsService
from app.autonomous_research.exceptions import AgentToolPermissionError
from app.autonomous_research.runtime import AutonomousAgentRuntime
from app.connectors.entity_resolution import CrossSourceEntityResolver
from app.forecasting.anomaly_detection import MarketAnomalyDetector
from app.forecasting.data_preparation import TimeSeriesDataPreparer
from app.forecasting.forecast_engine import ForecastingEngine
from app.models.connector import ProductMatchReview
from app.models.forecasting import ForecastEligibility, ForecastRun
from app.models.price_observation import PriceObservation
from app.models.product import Product
from app.models.simulation import (
    AssumptionSourceType,
    SimulationResult,
    SimulationRun,
    SimulationRunStatus,
    SimulationScenario,
    SimulationScenarioStatus,
    SimulationScenarioType,
)
from app.simulation.engine import CALCULATION_VERSION, SimulationEngine
from app.simulation.scenario_validator import validate_scenario_payload
from app.simulation.schemas import SimulationAssumptionInput, SimulationRunExecuteRequest
from app.strategic_intelligence.customer_opportunity import CustomerNeedsAnalyzer
from app.strategic_intelligence.product_positioning import ProductPositioningAnalyzer

logger = logging.getLogger(__name__)

# Strict least-privilege matrix: agents cannot invoke tools outside their assigned set.
AGENT_TOOL_ALLOWLIST: dict[str, frozenset[str]] = {
    "research_planner": frozenset(
        {
            "list_available_sources",
            "check_market_configuration",
            "list_permitted_org_connectors",
        }
    ),
    "competitor_discovery": frozenset(
        {
            "list_permitted_org_connectors",
            "read_observed_competitor_evidence",
            "run_governed_collection",
        }
    ),
    "product_intelligence": frozenset(
        {
            "read_product_observations",
            "evaluate_cross_source_matches",
        }
    ),
    "pricing_intelligence": frozenset(
        {
            "analyze_pricing_and_fx",
            "assess_forecast_eligibility",
            "run_eligible_price_forecast",
            "scan_market_anomalies",
        }
    ),
    "customer_intelligence": frozenset(
        {
            "analyze_authorized_reviews",
            "analyze_customer_needs",
        }
    ),
    "market_intelligence": frozenset(
        {
            "compute_competitor_benchmarks",
            "detect_market_opportunities",
            "analyze_product_positioning",
        }
    ),
    "strategic_decision": frozenset(
        {
            "read_pricing_context",
            "execute_phase7_simulation",
            "read_persisted_forecasts",
        }
    ),
    "evidence_qa": frozenset(
        {
            "verify_evidence_records",
            "verify_simulation_results",
            "verify_forecast_runs",
        }
    ),
    "research_synthesis": frozenset(),
}


class AgentToolRegistry:
    """Dispatches allowlisted Phase 2-9 service tools strictly within tenant scope."""

    def __init__(self) -> None:
        self._handlers: dict[str, Callable[..., Awaitable[Any]]] = {
            "list_available_sources": _tool_list_available_sources,
            "check_market_configuration": _tool_check_market_configuration,
            "list_permitted_org_connectors": _tool_list_permitted_org_connectors,
            "read_observed_competitor_evidence": _tool_read_observed_competitor_evidence,
            "run_governed_collection": _tool_run_governed_collection,
            "read_product_observations": _tool_read_product_observations,
            "evaluate_cross_source_matches": _tool_evaluate_cross_source_matches,
            "analyze_pricing_and_fx": _tool_analyze_pricing_and_fx,
            "assess_forecast_eligibility": _tool_assess_forecast_eligibility,
            "run_eligible_price_forecast": _tool_run_eligible_price_forecast,
            "scan_market_anomalies": _tool_scan_market_anomalies,
            "analyze_authorized_reviews": _tool_analyze_authorized_reviews,
            "analyze_customer_needs": _tool_analyze_customer_needs,
            "compute_competitor_benchmarks": _tool_compute_competitor_benchmarks,
            "detect_market_opportunities": _tool_detect_market_opportunities,
            "analyze_product_positioning": _tool_analyze_product_positioning,
            "read_pricing_context": _tool_analyze_pricing_and_fx,
            "execute_phase7_simulation": _tool_execute_phase7_simulation,
            "read_persisted_forecasts": _tool_read_persisted_forecasts,
            "verify_evidence_records": _tool_verify_evidence_records,
            "verify_simulation_results": _tool_verify_simulation_results,
            "verify_forecast_runs": _tool_verify_forecast_runs,
        }

    def is_allowed(self, agent_key: str, tool_name: str) -> bool:
        return tool_name in AGENT_TOOL_ALLOWLIST.get(agent_key, frozenset())

    async def invoke(
        self,
        agent_key: str,
        tool_name: str,
        runtime: AutonomousAgentRuntime,
        **kwargs: Any,
    ) -> Any:
        if not self.is_allowed(agent_key, tool_name) or tool_name not in self._handlers:
            raise AgentToolPermissionError(agent_key, tool_name)
        await runtime.budget_tracker.consume_tool_call(agent_key, tool_name)
        handler = self._handlers[tool_name]
        return await handler(runtime, **kwargs)


async def _tool_list_available_sources(runtime: AutonomousAgentRuntime) -> list[dict[str, Any]]:
    return await list_available_sources(runtime.tool_ctx)


async def _tool_check_market_configuration(
    runtime: AutonomousAgentRuntime, *, target_countries: list[str]
) -> dict[str, Any]:
    return await check_market_configuration(runtime.tool_ctx, target_countries)


async def _tool_list_permitted_org_connectors(
    runtime: AutonomousAgentRuntime,
) -> list[dict[str, Any]]:
    ctx = runtime.tool_ctx
    return await list_permitted_org_connectors(ctx, ctx.organization_id)


async def _tool_read_observed_competitor_evidence(
    runtime: AutonomousAgentRuntime, *, product_ids: list[str] | None = None
) -> list[dict[str, Any]]:
    return await read_observed_competitor_evidence(runtime.tool_ctx, product_ids=product_ids)


async def _tool_run_governed_collection(
    runtime: AutonomousAgentRuntime,
    *,
    source_key: str,
    country_code: str,
    collection_method: str,
    query: str | None = None,
    target_url: str | None = None,
    max_items: int = 8,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    ctx = runtime.tool_ctx
    permitted = await list_permitted_org_connectors(ctx, ctx.organization_id)
    permitted_keys = {c["connector_key"].lower() for c in permitted}
    if source_key.strip().lower() not in permitted_keys:
        return {
            "status": "permission_required",
            "source_key": source_key,
            "error": (
                f"Connector '{source_key}' lacks granted tenant SourcePolicy; "
                "collection blocked without explicit permission."
            ),
            "product_ids": [],
            "evidence_records": [],
        }
    return await create_and_run_collection_job(
        ctx,
        source_key=source_key,
        country_code=country_code,
        collection_method=collection_method,
        query=query,
        target_url=target_url,
        max_items=max_items,
        idempotency_key=idempotency_key,
    )


async def _tool_read_product_observations(
    runtime: AutonomousAgentRuntime,
    *,
    product_ids: list[str] | None = None,
    search: str | None = None,
    country_codes: list[str] | None = None,
    limit: int = 40,
) -> list[dict[str, Any]]:
    return await read_product_observations(
        runtime.tool_ctx,
        product_ids=product_ids,
        search=search,
        country_codes=country_codes,
        limit=limit,
    )


async def _tool_evaluate_cross_source_matches(
    runtime: AutonomousAgentRuntime,
    *,
    product_ids: list[str] | None = None,
    max_pairs: int = 40,
) -> list[dict[str, Any]]:
    """Run Phase 8 CrossSourceEntityResolver cleanly within organization scope."""
    ctx = runtime.tool_ctx
    resolver = CrossSourceEntityResolver()
    async with ctx.session_factory() as session:
        stmt = (
            select(Product)
            .where(Product.organization_id == ctx.organization_id)
            .order_by(desc(Product.collected_at))
            .limit(40)
        )
        if product_ids:
            stmt = stmt.where(Product.id.in_([UUID(p) for p in product_ids]))
        products = list((await session.execute(stmt)).scalars().all())
        results: list[dict[str, Any]] = []
        pairs_checked = 0
        for i, primary in enumerate(products):
            for candidate in products[i + 1 :]:
                if pairs_checked >= max_pairs:
                    break
                if (
                    primary.competitor_id is not None
                    and candidate.competitor_id == primary.competitor_id
                ):
                    continue
                pairs_checked += 1
                cand = resolver.evaluate_pair(primary, candidate)
                if cand.classification.value == "UNVERIFIED":
                    continue
                # Flag uncertain POSSIBLE_MATCH pairs for human triage when absent
                if cand.classification.value == "POSSIBLE_MATCH":
                    existing = (
                        await session.execute(
                            select(ProductMatchReview).where(
                                ProductMatchReview.organization_id == ctx.organization_id,
                                ProductMatchReview.primary_product_id == primary.id,
                                ProductMatchReview.candidate_product_id == candidate.id,
                            )
                        )
                    ).scalar_one_or_none()
                    if existing is None:
                        session.add(
                            ProductMatchReview(
                                organization_id=ctx.organization_id,
                                primary_product_id=primary.id,
                                candidate_product_id=candidate.id,
                                classification=cand.classification.value,
                                review_status="pending_review",
                                confidence_score=cand.confidence_score,
                                matched_identifiers=cand.matched_identifiers,
                                conflicts=cand.conflicts,
                                evidence_summary=cand.evidence_summary,
                                methodology=cand.methodology,
                            )
                        )
                results.append(
                    {
                        "primary_product_id": str(primary.id),
                        "primary_title": primary.title,
                        "candidate_product_id": str(candidate.id),
                        "candidate_title": candidate.title,
                        "classification": cand.classification.value,
                        "confidence_score": str(cand.confidence_score),
                        "matched_identifiers": cand.matched_identifiers,
                        "conflicts": cand.conflicts,
                        "needs_human_review": cand.classification.value == "POSSIBLE_MATCH",
                    }
                )
        await session.commit()
    return results


async def _tool_analyze_pricing_and_fx(
    runtime: AutonomousAgentRuntime,
    *,
    country_code: str | None = None,
    target_currency: str | None = None,
) -> dict[str, Any]:
    ctx = runtime.tool_ctx
    fx = build_exchange_rate_provider(ctx.settings, redis_client=ctx.redis_client)
    svc = PricingAnalyticsService(
        fx_provider=fx,
        stale_days=runtime.budget_tracker.budget.stale_observation_days,
    )
    async with ctx.session_factory() as session:
        return await svc.compute_pricing_analytics(
            session,
            organization_id=ctx.organization_id,
            country_code=country_code,
            target_currency=target_currency,
            limit=50,
            offset=0,
        )


async def _tool_assess_forecast_eligibility(
    runtime: AutonomousAgentRuntime,
    *,
    product_id: str,
    target_currency: str | None = None,
    horizon_days: int = 7,
) -> dict[str, Any]:
    ctx = runtime.tool_ctx
    fx = build_exchange_rate_provider(ctx.settings, redis_client=ctx.redis_client)
    preparer = TimeSeriesDataPreparer(fx_provider=fx, stale_days=ctx.settings.forecast_stale_days)
    async with ctx.session_factory() as session:
        series = await preparer.prepare_series(
            session,
            organization_id=ctx.organization_id,
            product_id=UUID(product_id),
            target_currency=target_currency,
        )
        if series is None:
            return {"found": False, "overall_status": ForecastEligibility.INSUFFICIENT_DATA.value}
        elig = preparer.assess_eligibility(series, requested_horizon=horizon_days)
        return {
            "found": True,
            "product_id": str(elig.product_id),
            "product_title": elig.product_title,
            "currency_code": elig.currency_code,
            "overall_status": elig.overall_status.value,
            "reasons": list(elig.reasons),
            "observation_count": elig.observation_count,
            "distinct_days": elig.distinct_days,
            "eligible_models": list(elig.eligible_models),
            "supported_horizons": list(elig.supported_horizons),
            "data_freshness": elig.data_freshness,
        }


async def _tool_run_eligible_price_forecast(
    runtime: AutonomousAgentRuntime,
    *,
    product_id: str,
    horizon_days: int = 7,
    target_currency: str | None = None,
) -> dict[str, Any]:
    """Run Phase 9 ForecastingEngine strictly when product passes eligibility checks."""
    ctx = runtime.tool_ctx
    fx = build_exchange_rate_provider(ctx.settings, redis_client=ctx.redis_client)
    engine = ForecastingEngine(settings=ctx.settings, fx_provider=fx)
    async with ctx.session_factory() as session:
        series = await engine.preparer.prepare_series(
            session,
            organization_id=ctx.organization_id,
            product_id=UUID(product_id),
            target_currency=target_currency,
        )
        if series is None:
            return {"executed": False, "eligible": False, "reason": "Product not found"}
        elig = engine.preparer.assess_eligibility(series, requested_horizon=horizon_days)
        if elig.overall_status != ForecastEligibility.ELIGIBLE:
            return {
                "executed": False,
                "eligible": False,
                "eligibility_status": elig.overall_status.value,
                "reasons": list(elig.reasons),
                "distinct_days": elig.distinct_days,
                "observation_count": elig.observation_count,
                "product_title": elig.product_title,
                "currency_code": elig.currency_code,
            }
        run = await engine.execute_forecast(
            session,
            organization_id=ctx.organization_id,
            product_id=UUID(product_id),
            horizon_days=horizon_days,
            target_currency=target_currency,
            include_ai_explanation=False,
            created_by_id=ctx.user_id,
        )
        await session.commit()
        refreshed = (
            await session.execute(
                select(ForecastRun)
                .options(selectinload(ForecastRun.predictions))
                .where(ForecastRun.id == run.id)
            )
        ).scalar_one()
        end_pred = refreshed.predictions[-1] if refreshed.predictions else None
        return {
            "executed": True,
            "eligible": True,
            "forecast_run_id": str(refreshed.id),
            "product_id": str(refreshed.product_id),
            "product_title": refreshed.product_title_snapshot,
            "model_key": refreshed.model_key,
            "horizon_days": refreshed.horizon_days,
            "currency_code": refreshed.currency_code,
            "confidence_tier": refreshed.confidence_tier,
            "status": refreshed.status,
            "terminal_predicted_price": str(end_pred.predicted_price) if end_pred else None,
            "lower_bound": str(end_pred.lower_bound) if end_pred and end_pred.lower_bound else None,
            "upper_bound": str(end_pred.upper_bound) if end_pred and end_pred.upper_bound else None,
            "limitations": list(refreshed.limitations or []),
        }


async def _tool_scan_market_anomalies(runtime: AutonomousAgentRuntime) -> list[dict[str, Any]]:
    ctx = runtime.tool_ctx
    fx = build_exchange_rate_provider(ctx.settings, redis_client=ctx.redis_client)
    detector = MarketAnomalyDetector(settings=ctx.settings, fx_provider=fx)
    async with ctx.session_factory() as session:
        rows = await detector.scan_organization(
            session, organization_id=ctx.organization_id, emit_alerts=False
        )
        await session.commit()
        return [
            {
                "anomaly_id": str(r.id),
                "product_id": str(r.product_id) if r.product_id else None,
                "anomaly_type": r.anomaly_type,
                "severity": r.severity,
                "observed_price": str(r.observed_price),
                "currency_code": r.currency_code,
                "summary": r.summary,
                "source_url": r.source_url,
            }
            for r in rows[:20]
        ]


async def _tool_analyze_authorized_reviews(
    runtime: AutonomousAgentRuntime, *, country_code: str | None = None
) -> dict[str, Any]:
    ctx = runtime.tool_ctx
    svc = ReviewAnalyticsService()
    async with ctx.session_factory() as session:
        return await svc.compute_review_analytics(
            session,
            organization_id=ctx.organization_id,
            country_code=country_code,
            limit=50,
            offset=0,
        )


async def _tool_analyze_customer_needs(
    runtime: AutonomousAgentRuntime, *, country_code: str | None = None
) -> dict[str, Any]:
    ctx = runtime.tool_ctx
    analyzer = CustomerNeedsAnalyzer(
        stale_days=runtime.budget_tracker.budget.stale_observation_days
    )
    async with ctx.session_factory() as session:
        products = list(
            (
                await session.execute(
                    select(Product)
                    .options(
                        selectinload(Product.competitor),
                        selectinload(Product.market),
                        selectinload(Product.source),
                    )
                    .where(Product.organization_id == ctx.organization_id)
                )
            )
            .scalars()
            .all()
        )
        out = await analyzer.analyze(
            session,
            organization_id=ctx.organization_id,
            products=products,
            country_code=country_code,
        )
        return out.model_dump(mode="json")


async def _tool_compute_competitor_benchmarks(
    runtime: AutonomousAgentRuntime,
    *,
    country_code: str | None = None,
    target_currency: str | None = None,
) -> dict[str, Any]:
    ctx = runtime.tool_ctx
    fx = build_exchange_rate_provider(ctx.settings, redis_client=ctx.redis_client)
    svc = CompetitorBenchmarkingService(
        fx_provider=fx,
        stale_days=runtime.budget_tracker.budget.stale_observation_days,
    )
    async with ctx.session_factory() as session:
        return await svc.compute_benchmarks(
            session,
            organization_id=ctx.organization_id,
            country_code=country_code,
            target_currency=target_currency,
            limit=50,
            offset=0,
        )


async def _tool_detect_market_opportunities(
    runtime: AutonomousAgentRuntime,
    *,
    country_code: str | None = None,
    target_currency: str | None = None,
) -> dict[str, Any]:
    ctx = runtime.tool_ctx
    fx = build_exchange_rate_provider(ctx.settings, redis_client=ctx.redis_client)
    eng = OpportunityDetectionEngine(
        fx_provider=fx,
        stale_days=runtime.budget_tracker.budget.stale_observation_days,
    )
    async with ctx.session_factory() as session:
        return await eng.detect_opportunities(
            session,
            organization_id=ctx.organization_id,
            country_code=country_code,
            target_currency=target_currency,
            limit=25,
            offset=0,
        )


async def _tool_analyze_product_positioning(
    runtime: AutonomousAgentRuntime,
) -> list[dict[str, Any]]:
    ctx = runtime.tool_ctx
    analyzer = ProductPositioningAnalyzer(
        stale_days=runtime.budget_tracker.budget.stale_observation_days
    )
    async with ctx.session_factory() as session:
        products = list(
            (
                await session.execute(
                    select(Product)
                    .options(
                        selectinload(Product.competitor),
                        selectinload(Product.market),
                        selectinload(Product.source),
                    )
                    .where(Product.organization_id == ctx.organization_id)
                )
            )
            .scalars()
            .all()
        )
        items = await analyzer.analyze(
            session, organization_id=ctx.organization_id, products=products
        )
        return [item.model_dump(mode="json") for item in items]


async def _tool_execute_phase7_simulation(
    runtime: AutonomousAgentRuntime,
    *,
    name: str,
    scenario_type: str,
    product_id: str | None,
    market_id: str | None,
    target_currency: str | None,
    config_payload: dict[str, Any],
    assumptions: list[dict[str, Any]],
) -> dict[str, Any]:
    """Execute deterministic Phase 7 SimulationEngine and persist SimulationScenario/Run."""
    ctx = runtime.tool_ctx
    fx = build_exchange_rate_provider(ctx.settings, redis_client=ctx.redis_client)
    sc_type = SimulationScenarioType(scenario_type)
    assumption_inputs = [
        SimulationAssumptionInput(
            assumption_key=a["assumption_key"],
            assumption_value=a["assumption_value"],
            unit=a.get("unit"),
            currency=a.get("currency"),
            source_type=AssumptionSourceType(a.get("source_type", "user_input")),
            source_reference=a.get("source_reference"),
        )
        for a in assumptions
    ]
    norm_curr, clean_cfg = validate_scenario_payload(
        scenario_type=sc_type,
        target_currency=target_currency,
        config_payload=config_payload,
        assumptions=assumption_inputs,
    )

    async with ctx.session_factory() as session:
        scenario = SimulationScenario(
            organization_id=ctx.organization_id,
            created_by=ctx.user_id,
            name=name[:200],
            description=f"Phase 10 decision simulation for execution {ctx.execution_id}",
            scenario_type=sc_type.value,
            market_id=UUID(market_id) if market_id else None,
            product_id=UUID(product_id) if product_id else None,
            target_currency=norm_curr,
            status=SimulationScenarioStatus.ACTIVE.value,
            config_payload=clean_cfg,
        )
        session.add(scenario)
        await session.flush()

        run_row = SimulationRun(
            organization_id=ctx.organization_id,
            scenario_id=scenario.id,
            created_by=ctx.user_id,
            calculation_version=CALCULATION_VERSION,
            status=SimulationRunStatus.RUNNING.value,
        )
        session.add(run_row)
        await session.flush()

        engine = SimulationEngine(settings=ctx.settings, fx_provider=fx)
        req = SimulationRunExecuteRequest(
            organization_id=ctx.organization_id,
            target_currency=norm_curr,
            fx_fallback_policy="strict",
            include_ai_interpretation=False,
        )
        (
            baseline,
            assumptions_out,
            results,
            fx_records,
            confidence,
            warnings,
            interpretation,
        ) = await engine.execute(
            session,
            scenario=scenario,
            explicit_assumptions=assumption_inputs,
            request=req,
        )

        run_row.baseline_snapshot = baseline.model_dump(mode="json")
        run_row.assumptions_snapshot = [a.model_dump(mode="json") for a in assumptions_out]
        run_row.fx_provenance = {"records": [f.model_dump(mode="json") for f in fx_records]}
        run_row.confidence_score = Decimal(str(confidence.score))
        run_row.confidence_tier = confidence.tier.value
        run_row.confidence_breakdown = confidence.model_dump(mode="json")
        run_row.warnings = warnings
        run_row.ai_interpretation = interpretation.model_dump(mode="json")
        run_row.status = SimulationRunStatus.COMPLETED.value

        metric_rows: list[dict[str, Any]] = []
        for m in results:
            session.add(
                SimulationResult(
                    simulation_run_id=run_row.id,
                    metric_key=m.metric_key,
                    metric_label=m.metric_label,
                    category=m.category,
                    baseline_value=Decimal(m.baseline_value) if m.baseline_value else None,
                    simulated_value=Decimal(m.simulated_value) if m.simulated_value else None,
                    difference_value=Decimal(m.difference_value) if m.difference_value else None,
                    percentage_difference=(
                        Decimal(m.percentage_difference) if m.percentage_difference else None
                    ),
                    display_value=m.display_value,
                    value_status=m.value_status.value,
                    unit=m.unit,
                    currency=m.currency,
                    formula_id=m.formula_id,
                    rounding_policy=m.rounding_policy,
                    methodology=m.methodology,
                    confidence=Decimal(str(confidence.score)),
                    evidence_metadata=m.evidence_metadata,
                    calculated_at=m.calculated_at,
                )
            )
            metric_rows.append(
                {
                    "metric_key": m.metric_key,
                    "metric_label": m.metric_label,
                    "baseline_value": m.baseline_value,
                    "simulated_value": m.simulated_value,
                    "difference_value": m.difference_value,
                    "percentage_difference": m.percentage_difference,
                    "value_status": m.value_status.value,
                    "currency": m.currency,
                }
            )
        await session.commit()
        return {
            "simulation_scenario_id": str(scenario.id),
            "simulation_run_id": str(run_row.id),
            "scenario_type": sc_type.value,
            "confidence_score": float(confidence.score),
            "confidence_tier": confidence.tier.value,
            "metrics": metric_rows,
            "warnings": warnings,
        }


async def _tool_read_persisted_forecasts(runtime: AutonomousAgentRuntime) -> list[dict[str, Any]]:
    ctx = runtime.tool_ctx
    async with ctx.session_factory() as session:
        rows = list(
            (
                await session.execute(
                    select(ForecastRun)
                    .options(selectinload(ForecastRun.predictions))
                    .where(ForecastRun.organization_id == ctx.organization_id)
                    .order_by(desc(ForecastRun.created_at))
                    .limit(10)
                )
            )
            .scalars()
            .all()
        )
        return [
            {
                "forecast_run_id": str(r.id),
                "product_id": str(r.product_id) if r.product_id else None,
                "eligibility_status": r.eligibility_status,
                "currency_code": r.currency_code,
                "terminal_price": str(r.predictions[-1].predicted_price) if r.predictions else None,
            }
            for r in rows
        ]


async def _tool_verify_evidence_records(
    runtime: AutonomousAgentRuntime,
    *,
    product_ids: list[str],
    price_observation_ids: list[str],
) -> dict[str, Any]:
    """Read-only verification checking referenced products and price observations belong to org."""
    ctx = runtime.tool_ctx
    async with ctx.session_factory() as session:
        valid_products: set[str] = set()
        if product_ids:
            rows = (
                (
                    await session.execute(
                        select(Product.id).where(
                            Product.organization_id == ctx.organization_id,
                            Product.id.in_([UUID(p) for p in product_ids]),
                        )
                    )
                )
                .scalars()
                .all()
            )
            valid_products = {str(r) for r in rows}
        valid_prices: dict[str, str] = {}
        if price_observation_ids:
            p_rows = (
                (
                    await session.execute(
                        select(PriceObservation).where(
                            PriceObservation.organization_id == ctx.organization_id,
                            PriceObservation.id.in_([UUID(p) for p in price_observation_ids]),
                        )
                    )
                )
                .scalars()
                .all()
            )
            valid_prices = {str(r.id): str(r.price_amount) for r in p_rows}
        return {"valid_product_ids": sorted(valid_products), "valid_prices": valid_prices}


async def _tool_verify_simulation_results(
    runtime: AutonomousAgentRuntime, *, simulation_run_ids: list[str]
) -> dict[str, dict[str, Any]]:
    ctx = runtime.tool_ctx
    if not simulation_run_ids:
        return {}
    async with ctx.session_factory() as session:
        runs = list(
            (
                await session.execute(
                    select(SimulationRun)
                    .options(selectinload(SimulationRun.results))
                    .where(
                        SimulationRun.organization_id == ctx.organization_id,
                        SimulationRun.id.in_([UUID(r) for r in simulation_run_ids]),
                    )
                )
            )
            .scalars()
            .all()
        )
        return {
            str(r.id): {
                "status": r.status,
                "metrics": {
                    res.metric_key: {
                        "baseline": str(res.baseline_value) if res.baseline_value else None,
                        "simulated": str(res.simulated_value) if res.simulated_value else None,
                        "diff": str(res.difference_value) if res.difference_value else None,
                        "pct": (
                            str(res.percentage_difference)
                            if res.percentage_difference is not None
                            else None
                        ),
                    }
                    for res in r.results
                },
            }
            for r in runs
        }


async def _tool_verify_forecast_runs(
    runtime: AutonomousAgentRuntime, *, forecast_run_ids: list[str]
) -> dict[str, dict[str, Any]]:
    ctx = runtime.tool_ctx
    if not forecast_run_ids:
        return {}
    async with ctx.session_factory() as session:
        runs = list(
            (
                await session.execute(
                    select(ForecastRun)
                    .options(selectinload(ForecastRun.predictions))
                    .where(
                        ForecastRun.organization_id == ctx.organization_id,
                        ForecastRun.id.in_([UUID(r) for r in forecast_run_ids]),
                    )
                )
            )
            .scalars()
            .all()
        )
        return {
            str(r.id): {
                "eligibility_status": r.eligibility_status,
                "status": r.status,
                "terminal_price": str(r.predictions[-1].predicted_price) if r.predictions else None,
            }
            for r in runs
        }
