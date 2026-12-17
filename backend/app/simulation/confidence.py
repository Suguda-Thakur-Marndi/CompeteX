"""Transparent multi-factor risk & confidence scoring for Phase 7 simulations."""

from __future__ import annotations

from datetime import datetime

from app.analytics.common import classify_freshness
from app.models.simulation import AssumptionSourceType, SimulationScenarioType
from app.models.strategic_intelligence import ConfidenceTier
from app.simulation.schemas import (
    SimulationAssumptionOut,
    SimulationBaselineOut,
    SimulationFxRecord,
)
from app.strategic_intelligence.schemas import ConfidenceBreakdown

SIMULATION_CONFIDENCE_METHODOLOGY = (
    "Simulation Confidence = 0.25*EvidenceCoverage + 0.25*DataFreshness + "
    "0.20*ProductMatchQuality + 0.15*FxNormalizationStatus + 0.15*AssumptionGroundedness. "
    "Missing or user-dominated inputs lower confidence and attach explicit warnings without "
    "preventing reproducible assumption-labeled calculations."
)


def compute_simulation_confidence(
    *,
    scenario_type: SimulationScenarioType,
    baseline: SimulationBaselineOut,
    assumptions: list[SimulationAssumptionOut],
    fx_records: list[SimulationFxRecord],
    review_count: int = 0,
    stale_days: int = 30,
    now: datetime | None = None,
) -> tuple[ConfidenceBreakdown, list[str]]:
    """Compute documented multi-factor simulation confidence and structured warnings."""
    warnings: list[str] = []

    # 1. Evidence coverage factor (competitors + observed price)
    coverage_pts = 0.0
    if baseline.observed_price is not None:
        coverage_pts += 0.45
    if baseline.validated_peer_count >= 2:
        coverage_pts += 0.40
    elif baseline.validated_peer_count == 1:
        coverage_pts += 0.20
    else:
        warnings.append("Insufficient competitor coverage")
    if baseline.evidence_refs:
        coverage_pts += 0.15
    coverage_factor = min(1.0, coverage_pts)

    # 2. Data freshness factor
    freshness_label = baseline.data_freshness or classify_freshness(
        baseline.observed_at, stale_days=stale_days, now=now
    )
    freshness_map = {"fresh": 1.0, "aging": 0.65, "stale": 0.25, "unknown": 0.20}
    freshness_factor = freshness_map.get(freshness_label, 0.20)
    if freshness_label in ("stale", "unknown"):
        warnings.append("Stale pricing observations")

    # 3. Product match quality factor
    if baseline.is_validated_match and baseline.match_confidence is not None:
        match_factor = max(0.0, min(1.0, float(baseline.match_confidence)))
    elif baseline.product_id is not None and baseline.validated_peer_count > 0:
        match_factor = 0.55
        warnings.append("Unverified product equivalence")
    else:
        match_factor = 0.35 if baseline.product_id else 0.20
        if baseline.validated_peer_count > 0 or scenario_type in (
            SimulationScenarioType.PRICING_ADJUSTMENT,
            SimulationScenarioType.PRODUCT_FEATURE_CHANGE,
            SimulationScenarioType.POSITIONING_CHANGE,
        ):
            warnings.append("Unverified product equivalence")

    # 4. FX normalization factor
    unavailable_fx = [r for r in fx_records if r.conversion_status == "unavailable"]
    fallback_fx = [
        r for r in fx_records if r.conversion_status == "converted" and r.fallback_applied
    ]
    if unavailable_fx:
        fx_factor = 0.0
        warnings.append("Missing FX conversion")
    elif fallback_fx:
        fx_factor = 0.75
    else:
        fx_factor = 1.0

    # 5. Assumption dominance factor (ratio of observed/analytic vs pure user inputs)
    user_assumptions = [a for a in assumptions if a.source_type == AssumptionSourceType.USER_INPUT]
    if not assumptions:
        grounded_factor = 0.70
    else:
        observed_count = len(assumptions) - len(user_assumptions)
        grounded_factor = max(0.20, min(1.0, (observed_count + 1) / (len(assumptions) + 1)))
        if len(user_assumptions) > observed_count and len(user_assumptions) >= 2:
            warnings.append("User assumptions dominate the result")

    if review_count < 3 and scenario_type in (
        SimulationScenarioType.PRODUCT_FEATURE_CHANGE,
        SimulationScenarioType.POSITIONING_CHANGE,
        SimulationScenarioType.MARKET_ENTRY,
    ):
        warnings.append("Insufficient review evidence")

    raw_score = (
        0.25 * coverage_factor
        + 0.25 * freshness_factor
        + 0.20 * match_factor
        + 0.15 * fx_factor
        + 0.15 * grounded_factor
    )
    score = round(max(0.0, min(1.0, raw_score)), 3)

    if baseline.observed_price is None and not user_assumptions:
        tier = ConfidenceTier.INSUFFICIENT
    elif score >= 0.78 and not unavailable_fx and baseline.validated_peer_count >= 2:
        tier = ConfidenceTier.HIGH
    elif score >= 0.52:
        tier = ConfidenceTier.MEDIUM
    elif score >= 0.30:
        tier = ConfidenceTier.LOW
    else:
        tier = ConfidenceTier.INSUFFICIENT

    deduped_warnings = list(dict.fromkeys(warnings))
    breakdown = ConfidenceBreakdown(
        score=score,
        tier=tier,
        sample_size_factor=round(coverage_factor, 3),
        match_factor=round(match_factor, 3),
        freshness_factor=round(freshness_factor, 3),
        source_diversity_factor=round(fx_factor, 3),
        consistency_factor=round(grounded_factor, 3),
        limiting_factors=deduped_warnings + list(baseline.limitations),
    )
    return breakdown, deduped_warnings
