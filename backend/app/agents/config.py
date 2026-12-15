"""Bounded autonomy configuration and depth presets for Phase 3 research workflows."""

from dataclasses import dataclass
from decimal import Decimal

from app.core.config import Settings
from app.models.agent_research import ResearchDepth

HARD_MAX_DURATION_SECONDS = 900
HARD_MAX_ITERATIONS = 24
HARD_MAX_COLLECTION_TASKS = 25
HARD_MAX_RETRIES = 3
HARD_MAX_TOKENS = 500_000


@dataclass(frozen=True, slots=True)
class DepthPreset:
    """Default operational limits for a given research depth."""

    max_collection_tasks: int
    items_per_task: int
    max_iterations: int
    max_retries: int
    max_duration_seconds: int


DEPTH_PRESETS: dict[ResearchDepth, DepthPreset] = {
    ResearchDepth.QUICK: DepthPreset(
        max_collection_tasks=3,
        items_per_task=5,
        max_iterations=10,
        max_retries=1,
        max_duration_seconds=180,
    ),
    ResearchDepth.STANDARD: DepthPreset(
        max_collection_tasks=6,
        items_per_task=8,
        max_iterations=14,
        max_retries=2,
        max_duration_seconds=300,
    ),
    ResearchDepth.DEEP: DepthPreset(
        max_collection_tasks=12,
        items_per_task=12,
        max_iterations=18,
        max_retries=2,
        max_duration_seconds=600,
    ),
}


@dataclass(frozen=True, slots=True)
class ExecutionBudget:
    """Effective bounded limits enforced across a research execution."""

    max_duration_seconds: int
    max_iterations: int
    max_collection_tasks: int
    max_retries: int
    max_tokens: int
    max_cost_usd: Decimal | None
    items_per_task: int
    stale_observation_days: int


def resolve_execution_budget(
    *,
    depth: ResearchDepth,
    settings: Settings,
    max_duration_seconds: int | None = None,
    max_iterations: int | None = None,
    max_collection_tasks: int | None = None,
    max_retries: int | None = None,
    max_tokens: int | None = None,
    max_cost_usd: Decimal | None = None,
) -> ExecutionBudget:
    """Resolve and clamp execution bounds from depth preset, caller request, and settings."""
    preset = DEPTH_PRESETS[depth]

    eff_duration = min(
        HARD_MAX_DURATION_SECONDS,
        max(30, max_duration_seconds or preset.max_duration_seconds),
    )
    eff_iterations = min(
        HARD_MAX_ITERATIONS,
        max(6, max_iterations or max(preset.max_iterations, settings.agent_default_max_iterations)),
    )
    eff_tasks = min(
        HARD_MAX_COLLECTION_TASKS,
        max(
            1,
            max_collection_tasks
            or min(preset.max_collection_tasks, settings.agent_default_max_collection_tasks),
        ),
    )
    eff_retries = min(
        HARD_MAX_RETRIES,
        max(0, preset.max_retries if max_retries is None else max_retries),
    )
    eff_tokens = min(
        HARD_MAX_TOKENS,
        max(1000, max_tokens or settings.agent_default_max_tokens),
    )
    eff_cost = max_cost_usd
    if eff_cost is None and settings.agent_default_max_cost_usd is not None:
        eff_cost = Decimal(str(settings.agent_default_max_cost_usd))

    return ExecutionBudget(
        max_duration_seconds=eff_duration,
        max_iterations=eff_iterations,
        max_collection_tasks=eff_tasks,
        max_retries=eff_retries,
        max_tokens=eff_tokens,
        max_cost_usd=eff_cost,
        items_per_task=preset.items_per_task,
        stale_observation_days=max(1, settings.agent_stale_observation_days),
    )
