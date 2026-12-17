"""Pydantic v2 DTOs for Phase 7 scenarios, assumptions, runs, sensitivity, and comparisons."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.analytics.currency_conversion import FallbackPolicy
from app.models.simulation import (
    AssumptionSourceType,
    SimulationRunStatus,
    SimulationScenarioStatus,
    SimulationScenarioType,
    SimulationValueStatus,
)
from app.strategic_intelligence.schemas import ConfidenceBreakdown, EvidenceItem


class SimulationAssumptionInput(BaseModel):
    """Explicit assumption input submitted alongside a scenario."""

    assumption_key: str = Field(min_length=1, max_length=120)
    assumption_value: str | Decimal | int | float | bool
    unit: str | None = Field(default=None, max_length=32)
    currency: str | None = Field(default=None, max_length=8)
    source_type: AssumptionSourceType = AssumptionSourceType.USER_INPUT
    source_reference: str | None = Field(default=None, max_length=500)


class SimulationAssumptionOut(BaseModel):
    """Persisted assumption with source attribution and UTC timestamps."""

    id: str | None = None
    assumption_key: str
    assumption_value: str
    numeric_value: str | None = None
    unit: str | None = None
    currency: str | None = None
    source_type: AssumptionSourceType
    source_reference: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class SimulationScenarioCreateRequest(BaseModel):
    """Request to create a validated what-if strategy scenario."""

    organization_id: UUID | None = None
    name: str = Field(min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    scenario_type: SimulationScenarioType
    market_id: UUID | None = None
    product_id: UUID | None = None
    target_currency: str | None = Field(default=None, max_length=8)
    status: SimulationScenarioStatus = SimulationScenarioStatus.DRAFT
    config_payload: dict[str, Any] = Field(default_factory=dict)
    assumptions: list[SimulationAssumptionInput] = Field(default_factory=list)


class SimulationScenarioUpdateRequest(BaseModel):
    """Partial update request for a saved scenario without mutating historical run snapshots."""

    organization_id: UUID | None = None
    name: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    market_id: UUID | None = None
    product_id: UUID | None = None
    target_currency: str | None = Field(default=None, max_length=8)
    status: SimulationScenarioStatus | None = None
    config_payload: dict[str, Any] | None = None
    assumptions: list[SimulationAssumptionInput] | None = None


class SimulationScenarioOut(BaseModel):
    """Serialized saved simulation scenario with attributed assumptions."""

    id: UUID
    organization_id: UUID
    created_by: UUID | None = None
    name: str
    description: str | None = None
    scenario_type: SimulationScenarioType
    market_id: UUID | None = None
    product_id: UUID | None = None
    target_currency: str | None = None
    status: SimulationScenarioStatus
    config_payload: dict[str, Any] = Field(default_factory=dict)
    assumptions: list[SimulationAssumptionOut] = Field(default_factory=list)
    latest_run_id: UUID | None = None
    latest_run_status: SimulationRunStatus | None = None
    archived_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class SimulationRunExecuteRequest(BaseModel):
    """Execution parameters when invoking a deterministic simulation run."""

    organization_id: UUID | None = None
    target_currency: str | None = Field(default=None, max_length=8)
    effective_date: date | None = None
    fx_fallback_policy: FallbackPolicy = "strict"
    include_ai_interpretation: bool = True
    idempotency_key: str | None = Field(default=None, min_length=4, max_length=128)


class SimulationFxRecord(BaseModel):
    """Exchange rate provenance snapshot preserving Frankfurter API v2 metadata."""

    original_amount: str | None = None
    original_currency: str
    target_currency: str
    converted_amount: str | None = None
    exchange_rate: str | None = None
    observation_date: date | None = None
    rate_timestamp: datetime | None = None
    fx_source: str | None = None
    rate_type: str | None = None
    provider_key: str | None = None
    api_version: str | None = None
    conversion_status: Literal["native", "converted", "unavailable"]
    fallback_applied: bool = False
    fallback_policy: FallbackPolicy = "strict"
    fallback_reason: str | None = None
    unavailable_reason: str | None = None
    label: str | None = None


class SimulationBaselineOut(BaseModel):
    """Observed historical baseline snapshot separated strictly from simulated assumptions."""

    product_id: str | None = None
    product_title: str | None = None
    competitor_id: str | None = None
    competitor_name: str | None = None
    market_id: str | None = None
    market_country_code: str | None = None
    market_currency_code: str | None = None
    observed_price: str | None = None
    observed_currency: str | None = None
    observed_price_target_currency: str | None = None
    target_currency: str | None = None
    observed_at: datetime | None = None
    data_freshness: str = "unknown"
    validated_peer_count: int = 0
    peer_min_price: str | None = None
    peer_median_price: str | None = None
    peer_max_price: str | None = None
    peer_currency: str | None = None
    peer_products: list[dict[str, Any]] = Field(default_factory=list)
    observed_features: dict[str, Any] = Field(default_factory=dict)
    recent_changes_count: int = 0
    match_confidence: float | None = None
    is_validated_match: bool = False
    missing_fields: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    evidence_refs: list[EvidenceItem] = Field(default_factory=list)


class SimulationResultMetricOut(BaseModel):
    """Single Decimal-accurate deterministic calculation metric with provenance."""

    id: UUID | None = None
    metric_key: str
    metric_label: str
    category: str = "pricing"
    baseline_value: str | None = None
    simulated_value: str | None = None
    difference_value: str | None = None
    percentage_difference: str | None = None
    display_value: str | None = None
    value_status: SimulationValueStatus = SimulationValueStatus.CALCULATED
    unit: str | None = None
    currency: str | None = None
    formula_id: str | None = None
    rounding_policy: str | None = None
    methodology: str
    confidence: float | None = None
    evidence_metadata: dict[str, Any] = Field(default_factory=dict)
    calculated_at: datetime


class SimulationInterpretationOut(BaseModel):
    """Bounded AI or deterministic explanation that never overrides numeric outputs."""

    summary: str
    key_drivers: list[str] = Field(default_factory=list)
    tradeoffs: list[str] = Field(default_factory=list)
    evidence_gaps: list[str] = Field(default_factory=list)
    ai_used: bool = False
    ai_provider: str | None = None
    ai_model: str | None = None
    fallback_note: str | None = None
    disclaimer: str = (
        "Conditional scenario estimate grounded strictly in baseline observations and user "
        "assumptions; not a guarantee of sales volume, revenue, conversion, or market share."
    )


class SimulationRunOut(BaseModel):
    """Complete reproducible simulation run with frozen baseline, results, confidence, and FX."""

    id: UUID
    organization_id: UUID
    scenario_id: UUID
    scenario_name: str | None = None
    scenario_type: SimulationScenarioType | None = None
    created_by: UUID | None = None
    calculation_version: str
    status: SimulationRunStatus
    baseline_snapshot: SimulationBaselineOut
    assumptions_snapshot: list[SimulationAssumptionOut] = Field(default_factory=list)
    results: list[SimulationResultMetricOut] = Field(default_factory=list)
    fx_provenance: list[SimulationFxRecord] = Field(default_factory=list)
    confidence_score: float | None = None
    confidence_tier: str | None = None
    confidence_breakdown: ConfidenceBreakdown | None = None
    warnings: list[str] = Field(default_factory=list)
    evidence_metadata: dict[str, Any] = Field(default_factory=dict)
    ai_interpretation: SimulationInterpretationOut | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    error_details: str | None = None
    created_at: datetime


class SensitivitySweepVariable(BaseModel):
    """One configurable parameter sweep range for deterministic sensitivity analysis."""

    parameter_key: Literal[
        "price_change_pct",
        "discount_percentage",
        "competitor_delta_pct",
        "fx_rate_shock_pct",
        "shipping_cost_delta",
        "unit_cost_delta",
    ]
    min_value: Decimal
    max_value: Decimal
    step: Decimal = Field(gt=Decimal("0"))


class SensitivityAnalysisRequest(BaseModel):
    """Bounded sensitivity sweep request against a persisted simulation run."""

    organization_id: UUID | None = None
    variables: list[SensitivitySweepVariable] = Field(min_length=1, max_length=3)
    target_metric_key: str | None = Field(default=None, max_length=120)


class SensitivityPointOut(BaseModel):
    """Single deterministic point evaluation inside a sensitivity sweep."""

    parameter_key: str
    parameter_value: str
    metric_key: str
    baseline_value: str | None = None
    simulated_value: str | None = None
    delta_value: str | None = None
    pct_delta: str | None = None
    currency: str | None = None
    unit: str | None = None
    value_status: SimulationValueStatus = SimulationValueStatus.CALCULATED


class SensitivityDriverImpact(BaseModel):
    """Tornado summary ranking which supported input variable produces the largest spread."""

    parameter_key: str
    min_outcome: str
    max_outcome: str
    impact_span: str
    unit: str | None = None
    currency: str | None = None


class SensitivityAnalysisOut(BaseModel):
    """Deterministic range and tornado sensitivity analysis response."""

    simulation_run_id: UUID
    scenario_id: UUID
    target_metric_key: str
    currency: str | None = None
    methodology: str
    disclaimer: str
    points: list[SensitivityPointOut] = Field(default_factory=list)
    ranked_drivers: list[SensitivityDriverImpact] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class SimulationComparisonCreateRequest(BaseModel):
    """Request to create a side-by-side comparison across saved comparable runs."""

    organization_id: UUID | None = None
    name: str = Field(min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    run_ids: list[UUID] = Field(min_length=2, max_length=8)
    target_currency: str | None = Field(default=None, max_length=8)


class SimulationComparisonRowOut(BaseModel):
    """One run entry inside a scenario comparison table."""

    simulation_run_id: str
    scenario_id: str
    scenario_name: str
    scenario_type: str
    display_order: int
    market_country_code: str | None = None
    currency: str | None = None
    baseline_price: str | None = None
    simulated_primary_value: str | None = None
    primary_metric_key: str | None = None
    primary_delta: str | None = None
    primary_pct_delta: str | None = None
    confidence_score: float | None = None
    confidence_tier: str | None = None
    assumptions_count: int = 0
    key_assumptions: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class SimulationComparisonOut(BaseModel):
    """Persisted multi-scenario comparison output."""

    id: UUID
    organization_id: UUID
    name: str
    description: str | None = None
    created_by: UUID | None = None
    target_currency: str | None = None
    rows: list[SimulationComparisonRowOut] = Field(default_factory=list)
    metric_matrix: list[dict[str, Any]] = Field(default_factory=list)
    comparability_warnings: list[str] = Field(default_factory=list)
    methodology: str
    created_at: datetime


class SimulationDashboardOverviewOut(BaseModel):
    """Live telemetry counters derived strictly from persisted Phase 7 tables."""

    organization_id: UUID | None = None
    total_scenarios: int = 0
    total_runs: int = 0
    completed_runs: int = 0
    failed_runs: int = 0
    total_comparisons: int = 0
    scenarios_by_type: dict[str, int] = Field(default_factory=dict)
    recent_runs: list[dict[str, Any]] = Field(default_factory=list)
