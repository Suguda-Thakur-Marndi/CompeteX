"""Deterministic confidence and data-limitation scoring for Phase 6 outputs."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from decimal import Decimal

from app.analytics.common import classify_freshness
from app.models.strategic_intelligence import ConfidenceTier
from app.strategic_intelligence.schemas import ConfidenceBreakdown

CONFIDENCE_METHODOLOGY = (
    "Evidence Confidence = 0.25*SampleDepth + 0.25*MatchCertainty + "
    "0.25*FreshnessRatio + 0.15*SourceDiversity + 0.10*SignalConsistency. "
    "Missing data lowers confidence and populates limiting_factors only; "
    "it never penalizes competitor business quality or implies feature absence."
)


def compute_evidence_confidence(
    *,
    sample_count: int,
    target_sample_count: int = 3,
    match_confidence: float | Decimal | None = None,
    observed_timestamps: Iterable[datetime | None] = (),
    source_count: int = 1,
    has_conflicts: bool = False,
    stale_days: int = 30,
    extra_limitations: list[str] | None = None,
    now: datetime | None = None,
) -> ConfidenceBreakdown:
    """Compute bounded, transparent analytical certainty from observed inputs."""
    limiting: list[str] = list(extra_limitations or [])

    safe_target = max(1, target_sample_count)
    if sample_count <= 0:
        sample_factor = 0.0
        limiting.append("Zero underlying observations were available for this indicator.")
    else:
        sample_factor = min(1.0, sample_count / safe_target)
        if sample_count < safe_target:
            limiting.append(
                f"Limited observation sample ({sample_count}/{safe_target} data points)."
            )

    if match_confidence is None:
        match_factor = 0.60
        limiting.append(
            "Product equivalence relies on category/attribute context rather than GTIN/SKU match."
        )
    else:
        match_factor = max(0.0, min(1.0, float(match_confidence)))
        if match_factor < 0.75:
            limiting.append(
                f"Product equivalence confidence is moderate/low ({match_factor:.2f}); verify SKU."
            )

    ts_list = [ts for ts in observed_timestamps if ts is not None]
    if not ts_list:
        freshness_factor = 0.25
        limiting.append("Observation timestamps are absent; recency cannot be verified.")
    else:
        weights = {"fresh": 1.0, "aging": 0.65, "stale": 0.20, "unknown": 0.25}
        scores = [weights[classify_freshness(ts, stale_days=stale_days, now=now)] for ts in ts_list]
        freshness_factor = sum(scores) / len(scores)
        stale_count = sum(
            1 for ts in ts_list if classify_freshness(ts, stale_days=stale_days, now=now) == "stale"
        )
        if stale_count > 0:
            limiting.append(
                f"{stale_count} of {len(ts_list)} observation(s) exceed {stale_days}d freshness."
            )

    if source_count <= 0:
        source_factor = 0.0
        limiting.append("No attributed source connector recorded.")
    elif source_count == 1:
        source_factor = 0.60
        limiting.append("Observations derive from a single configured source.")
    else:
        source_factor = min(1.0, 0.60 + 0.20 * (source_count - 1))

    consistency_factor = 0.45 if has_conflicts else 1.0
    if has_conflicts:
        limiting.append("Conflicting source attributes or currency anomalies detected.")

    raw_score = (
        0.25 * sample_factor
        + 0.25 * match_factor
        + 0.25 * freshness_factor
        + 0.15 * source_factor
        + 0.10 * consistency_factor
    )
    score = round(max(0.0, min(1.0, raw_score)), 3)

    if sample_count <= 0 or score < 0.35:
        tier = ConfidenceTier.INSUFFICIENT
    elif score >= 0.78 and not has_conflicts and sample_count >= 2:
        tier = ConfidenceTier.HIGH
    elif score >= 0.55:
        tier = ConfidenceTier.MEDIUM
    else:
        tier = ConfidenceTier.LOW

    deduped_limits = list(dict.fromkeys(limiting))
    return ConfidenceBreakdown(
        score=score,
        tier=tier,
        sample_size_factor=round(sample_factor, 3),
        match_factor=round(match_factor, 3),
        freshness_factor=round(freshness_factor, 3),
        source_diversity_factor=round(source_factor, 3),
        consistency_factor=round(consistency_factor, 3),
        limiting_factors=deduped_limits,
    )
