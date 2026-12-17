"""Unit and deterministic engine tests for Phase 7 Competitive Strategy Simulation."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from app.agents.llm.provider import BaseModelProvider, ModelCallUsage, StructuredModelResponse
from app.analytics.fx_provider import BaseExchangeRateProvider, ExchangeRateQuote
from app.core.config import get_settings
from app.core.exceptions import AppError
from app.models.simulation import (
    AssumptionSourceType,
    SimulationScenarioType,
    SimulationValueStatus,
)
from app.simulation.calculations import calculate_scenario_results
from app.simulation.comparison import build_comparison_summary
from app.simulation.confidence import compute_simulation_confidence
from app.simulation.interpreter import SimulationInterpreter
from app.simulation.scenario_validator import (
    validate_scenario_payload,
    validate_sensitivity_variables,
)
from app.simulation.schemas import (
    SensitivityAnalysisRequest,
    SensitivitySweepVariable,
    SimulationAssumptionOut,
    SimulationBaselineOut,
    SimulationFxRecord,
    SimulationRunOut,
)
from app.simulation.sensitivity import run_deterministic_sensitivity
from app.strategic_intelligence.schemas import EvidenceItem


def _sample_baseline(
    *,
    observed_price: str | None = "100.00",
    currency: str = "USD",
    peer_median: str | None = "95.00",
    peer_count: int = 2,
    is_validated_match: bool = True,
    freshness: str = "fresh",
) -> SimulationBaselineOut:
    now = datetime.now(UTC)
    return SimulationBaselineOut(
        product_id=str(uuid4()),
        product_title="Pro Monitor Arm",
        competitor_id=str(uuid4()),
        competitor_name="Rival Office",
        market_id=str(uuid4()),
        market_country_code="US",
        market_currency_code=currency,
        observed_price=observed_price,
        observed_currency=currency,
        observed_price_target_currency=observed_price,
        target_currency=currency,
        observed_at=now,
        data_freshness=freshness,
        validated_peer_count=peer_count,
        peer_min_price="90.00" if peer_median else None,
        peer_median_price=peer_median,
        peer_max_price="110.00" if peer_median else None,
        peer_currency=currency,
        peer_products=[
            {
                "product_id": str(uuid4()),
                "title": "Peer Stand A",
                "observed_price": "90.00",
                "converted_price": "90.00",
                "is_discounted": True,
                "availability": "in_stock",
                "specifications": {"material": "aluminum", "warranty": "5 years"},
            },
            {
                "product_id": str(uuid4()),
                "title": "Peer Stand B",
                "observed_price": "100.00",
                "converted_price": "100.00",
                "is_discounted": False,
                "availability": "in_stock",
                "specifications": {"material": "steel", "vesa_mount": "100x100"},
            },
        ]
        if peer_count > 0
        else [],
        observed_features={"material": "aluminum"},
        match_confidence=0.92 if is_validated_match else None,
        is_validated_match=is_validated_match,
        evidence_refs=[
            EvidenceItem(
                entity_type="product",
                entity_id=str(uuid4()),
                label="Pro Monitor Arm",
                source_url="https://example.test/arm",
            )
        ],
    )


def test_scenario_validator_rejects_contradictions_currencies_and_unsafe_ops() -> None:
    # Invalid currency rejected
    with pytest.raises(AppError) as err_curr:
        validate_scenario_payload(
            scenario_type=SimulationScenarioType.PRICING_ADJUSTMENT,
            target_currency="US$",
            config_payload={"proposed_price": "120.00"},
            assumptions=[],
        )
    assert err_curr.value.status_code == 422

    # Contradictory discount pct and amount rejected
    with pytest.raises(AppError) as err_disc:
        validate_scenario_payload(
            scenario_type=SimulationScenarioType.DISCOUNT_CAMPAIGN,
            target_currency="USD",
            config_payload={"discount_percentage": "10", "discount_amount": "5.00"},
            assumptions=[],
        )
    assert err_disc.value.code == "CONTRADICTORY_ASSUMPTIONS"

    # Contradictory feature add & remove rejected
    with pytest.raises(AppError) as err_feat:
        validate_scenario_payload(
            scenario_type=SimulationScenarioType.PRODUCT_FEATURE_CHANGE,
            target_currency=None,
            config_payload={"feature_additions": ["usb_c"], "feature_removals": ["USB_C"]},
            assumptions=[],
        )
    assert err_feat.value.code == "CONTRADICTORY_ASSUMPTIONS"

    # Arbitrary custom expression or unapproved custom operation rejected
    with pytest.raises(AppError) as err_custom:
        validate_scenario_payload(
            scenario_type=SimulationScenarioType.CUSTOM_SCENARIO,
            target_currency="USD",
            config_payload={"operations": [{"operation_key": "eval_python", "inputs": {}}]},
            assumptions=[],
        )
    assert err_custom.value.code == "UNSUPPORTED_CUSTOM_OPERATION"

    with pytest.raises(AppError) as err_inject:
        validate_scenario_payload(
            scenario_type=SimulationScenarioType.PRICING_ADJUSTMENT,
            target_currency="USD",
            config_payload={"proposed_price": "99", "note": "__import__('os').system('id')"},
            assumptions=[],
        )
    assert err_inject.value.code == "UNSAFE_EXPRESSION_REJECTED"

    # Sensitivity step bound > 25 rejected
    with pytest.raises(AppError) as err_sens:
        validate_sensitivity_variables(
            [
                SensitivitySweepVariable(
                    parameter_key="price_change_pct",
                    min_value=Decimal("-50"),
                    max_value=Decimal("50"),
                    step=Decimal("2"),
                )
            ]
        )
    assert err_sens.value.code == "SENSITIVITY_RANGE_TOO_LARGE"


def test_pricing_adjustment_and_missing_cost_decimal_precision() -> None:
    baseline = _sample_baseline(observed_price="100.00", currency="USD", peer_median="95.00")
    results = calculate_scenario_results(
        scenario_type=SimulationScenarioType.PRICING_ADJUSTMENT,
        config_payload={"pricing_mode": "manual", "proposed_price": "89.99"},
        baseline=baseline,
        assumptions=[],
    )
    by_key = {m.metric_key: m for m in results}
    assert by_key["proposed_price"].baseline_value == "100.00"
    assert by_key["proposed_price"].simulated_value == "89.99"
    assert by_key["proposed_price"].difference_value == "-10.01"
    assert by_key["proposed_price"].percentage_difference == "-10.0100"
    assert by_key["competitor_median_spread"].simulated_value == "-5.01"
    # Without user unit_cost, margin must remain explicitly unavailable
    assert by_key["unit_gross_margin"].value_status == SimulationValueStatus.UNAVAILABLE

    # With JPY (0-decimal currency) + user-supplied cost, ISO rounding and assumption tag apply
    jpy_baseline = _sample_baseline(observed_price="1500", currency="JPY", peer_median="1400")
    jpy_results = calculate_scenario_results(
        scenario_type=SimulationScenarioType.PRICING_ADJUSTMENT,
        config_payload={
            "pricing_mode": "manual",
            "proposed_price": "1350.6",
            "unit_cost": "800",
        },
        baseline=jpy_baseline,
        assumptions=[],
    )
    jpy_map = {m.metric_key: m for m in jpy_results}
    assert jpy_map["proposed_price"].simulated_value == "1351"
    assert jpy_map["proposed_price"].rounding_policy == "ROUND_HALF_UP_0DP_ISO4217"
    assert jpy_map["unit_gross_margin"].value_status == SimulationValueStatus.ASSUMPTION_BASED
    assert jpy_map["unit_gross_margin"].simulated_value == "551"

    # Never mix unconverted USD baseline into EUR results when FX conversion is unavailable
    fx_failed_baseline = _sample_baseline(observed_price="100.00", currency="USD")
    fx_failed_baseline.target_currency = "EUR"
    fx_failed_baseline.observed_price_target_currency = None
    fx_failed_res = calculate_scenario_results(
        scenario_type=SimulationScenarioType.PRICING_ADJUSTMENT,
        config_payload={"pricing_mode": "manual", "proposed_price": "90.00"},
        baseline=fx_failed_baseline,
        assumptions=[],
    )
    fx_failed_map = {m.metric_key: m for m in fx_failed_res}
    assert fx_failed_map["proposed_price"].currency == "EUR"
    assert fx_failed_map["proposed_price"].baseline_value is None
    assert fx_failed_map["proposed_price"].percentage_difference is None


def test_discount_competitor_feature_market_positioning_and_custom_calculations() -> None:
    baseline = _sample_baseline(observed_price="80.00", currency="USD", peer_median="85.00")

    # Discount campaign preserves conversion/revenue unavailable guard
    disc = calculate_scenario_results(
        scenario_type=SimulationScenarioType.DISCOUNT_CAMPAIGN,
        config_payload={"discount_percentage": "15", "campaign_duration_days": 7},
        baseline=baseline,
        assumptions=[],
    )
    disc_map = {m.metric_key: m for m in disc}
    assert disc_map["promotional_price"].simulated_value == "68.00"
    assert disc_map["promotional_price"].difference_value == "-12.00"
    assert disc_map["peer_discount_prevalence"].simulated_value == "1.0000"
    assert disc_map["projected_conversion_and_revenue"].value_status == (
        SimulationValueStatus.UNAVAILABLE
    )

    # Competitor price change tracks spread flip cleanly
    comp = calculate_scenario_results(
        scenario_type=SimulationScenarioType.COMPETITOR_PRICE_CHANGE,
        config_payload={
            "competitor_change_type": "price_reduction",
            "competitor_proposed_price": "70.00",
        },
        baseline=baseline,
        assumptions=[],
    )
    comp_map = {m.metric_key: m for m in comp}
    assert comp_map["hypothetical_competitor_price"].value_status == (
        SimulationValueStatus.ASSUMPTION_BASED
    )
    assert comp_map["relative_price_position_shift"].simulated_value == "10.00"
    assert (
        comp_map["relative_price_position_shift"].display_value == "more_expensive_than_competitor"
    )

    # Product feature change measures coverage & never invents sales lift
    feat = calculate_scenario_results(
        scenario_type=SimulationScenarioType.PRODUCT_FEATURE_CHANGE,
        config_payload={"feature_additions": ["warranty", "rgb_backlight"]},
        baseline=baseline,
        assumptions=[],
    )
    feat_map = {m.metric_key: m for m in feat}
    assert Decimal(feat_map["feature_coverage_ratio"].simulated_value or "0") > Decimal(
        feat_map["feature_coverage_ratio"].baseline_value or "0"
    )
    assert (
        feat_map["projected_feature_sales_lift"].value_status == SimulationValueStatus.UNAVAILABLE
    )

    # Market entry + landed cost + explicit demand unavailable guard
    mkt = calculate_scenario_results(
        scenario_type=SimulationScenarioType.MARKET_ENTRY,
        config_payload={
            "target_country_code": "DE",
            "proposed_price": "92.00",
            "unit_cost": "45.00",
            "shipping_cost": "12.00",
        },
        baseline=baseline,
        assumptions=[],
    )
    mkt_map = {m.metric_key: m for m in mkt}
    assert mkt_map["estimated_landed_cost_margin"].baseline_value == "57.00"
    assert mkt_map["estimated_landed_cost_margin"].simulated_value == "35.00"
    assert mkt_map["target_market_size_and_cac"].value_status == SimulationValueStatus.UNAVAILABLE

    # Positioning change + safe custom scenario
    pos = calculate_scenario_results(
        scenario_type=SimulationScenarioType.POSITIONING_CHANGE,
        config_payload={"positioning_tier": "premium", "proposed_price": "115.00"},
        baseline=baseline,
        assumptions=[],
    )
    assert any(m.metric_key == "positioning_tier_price_gap" for m in pos)

    cust = calculate_scenario_results(
        scenario_type=SimulationScenarioType.CUSTOM_SCENARIO,
        config_payload={
            "operations": [
                {
                    "operation_key": "breakeven_price_floor",
                    "inputs": {"unit_cost": "30", "shipping_cost": "5"},
                }
            ]
        },
        baseline=baseline,
        assumptions=[],
    )
    assert cust[0].simulated_value == "35.00"


def test_sensitivity_confidence_warnings_comparison_and_interpreter_guard() -> None:
    baseline = _sample_baseline(
        observed_price="100.00",
        currency="USD",
        peer_median="95.00",
        peer_count=0,
        is_validated_match=False,
        freshness="stale",
    )
    user_assumptions = [
        SimulationAssumptionOut(
            assumption_key="proposed_price",
            assumption_value="90.00",
            numeric_value="90.00",
            currency="USD",
            source_type=AssumptionSourceType.USER_INPUT,
        ),
        SimulationAssumptionOut(
            assumption_key="unit_cost",
            assumption_value="50.00",
            numeric_value="50.00",
            currency="USD",
            source_type=AssumptionSourceType.USER_INPUT,
        ),
    ]
    missing_fx = [
        SimulationFxRecord(
            original_amount="100.00",
            original_currency="EUR",
            target_currency="USD",
            conversion_status="unavailable",
            unavailable_reason="Strict historical FX missing",
        )
    ]

    bd, warnings = compute_simulation_confidence(
        scenario_type=SimulationScenarioType.POSITIONING_CHANGE,
        baseline=baseline,
        assumptions=user_assumptions,
        fx_records=missing_fx,
        review_count=0,
    )
    assert bd.score < 0.5
    assert "Insufficient competitor coverage" in warnings
    assert "Stale pricing observations" in warnings
    assert "Missing FX conversion" in warnings
    assert "User assumptions dominate the result" in warnings
    assert "Insufficient review evidence" in warnings

    # Sensitivity deterministic sweep
    sens = run_deterministic_sensitivity(
        run_id=uuid4(),
        scenario_id=uuid4(),
        scenario_type=SimulationScenarioType.PRICING_ADJUSTMENT,
        config_payload={"pricing_mode": "manual", "proposed_price": "90.00"},
        baseline=_sample_baseline(observed_price="100.00", currency="USD"),
        assumptions=[],
        request=SensitivityAnalysisRequest(
            variables=[
                SensitivitySweepVariable(
                    parameter_key="price_change_pct",
                    min_value=Decimal("-20"),
                    max_value=Decimal("20"),
                    step=Decimal("20"),
                )
            ]
        ),
    )
    assert [p.simulated_value for p in sens.points] == ["80.00", "100.00", "120.00"]
    assert sens.ranked_drivers[0].impact_span == "40.0000"

    # Currency mismatch comparison raises 422
    r_usd = SimulationRunOut(
        id=uuid4(),
        organization_id=uuid4(),
        scenario_id=uuid4(),
        calculation_version="sim-v1.0.0",
        status="completed",  # type: ignore[arg-type]
        baseline_snapshot=_sample_baseline(currency="USD"),
        created_at=datetime.now(UTC),
    )
    r_eur = SimulationRunOut(
        id=uuid4(),
        organization_id=r_usd.organization_id,
        scenario_id=uuid4(),
        calculation_version="sim-v1.0.0",
        status="completed",  # type: ignore[arg-type]
        baseline_snapshot=_sample_baseline(currency="EUR"),
        created_at=datetime.now(UTC),
    )
    with pytest.raises(AppError) as cmp_err:
        build_comparison_summary(runs=[r_usd, r_eur])
    assert cmp_err.value.code == "COMPARISON_CURRENCY_MISMATCH"


@pytest.mark.asyncio
async def test_simulation_interpreter_rejects_fabricated_claims_with_deterministic_fallback() -> (
    None
):
    fake_provider = AsyncMock(spec=BaseModelProvider)
    fake_parsed = AsyncMock()
    fake_parsed.summary = "Lowering price delivers guaranteed ROI and market share will double."
    fake_parsed.key_drivers = []
    fake_parsed.tradeoffs = []
    fake_parsed.evidence_gaps = []
    fake_provider.generate_structured.return_value = StructuredModelResponse(
        parsed=fake_parsed,
        usage=ModelCallUsage(
            provider="gemini",
            model_name="gemini-2.5-flash",
            prompt_tokens=10,
            completion_tokens=10,
            total_tokens=20,
            estimated_cost_usd=None,
            latency_ms=5,
        ),
    )

    interpreter = SimulationInterpreter(settings=get_settings(), model_provider=fake_provider)
    baseline = _sample_baseline()
    res = calculate_scenario_results(
        scenario_type=SimulationScenarioType.PRICING_ADJUSTMENT,
        config_payload={"pricing_mode": "manual", "proposed_price": "90.00"},
        baseline=baseline,
        assumptions=[],
    )
    outcome = await interpreter.interpret(
        scenario_name="Margin Safe Cut",
        scenario_type=SimulationScenarioType.PRICING_ADJUSTMENT,
        baseline=baseline,
        assumptions=[],
        results=res,
        warnings=[],
        use_ai=True,
    )
    assert outcome.ai_used is False
    assert "safeguard" in (outcome.fallback_note or "").lower()
    assert "90.00 USD" in outcome.summary


class _FixedHistoricalFxProvider(BaseExchangeRateProvider):
    def __init__(self, obs_date: date, rate: Decimal) -> None:
        self.obs_date = obs_date
        self.rate = rate

    async def get_rate(
        self,
        from_currency: str,
        to_currency: str,
        *,
        observation_date: date | None = None,
        provider: str | None = None,
        providers: list[str] | str | None = None,
        expand_providers: bool = False,
        fallback_policy: str = "strict",
    ) -> ExchangeRateQuote:
        _ = (provider, providers, expand_providers, fallback_policy)
        return ExchangeRateQuote(
            base_currency=from_currency,
            quote_currency=to_currency,
            rate=self.rate,
            fx_source="Frankfurter API v2 (Test)",
            rate_timestamp=datetime(
                self.obs_date.year, self.obs_date.month, self.obs_date.day, tzinfo=UTC
            ),
            is_available=True,
            observation_date=self.obs_date,
        )
