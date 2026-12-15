"""Typed shared state schema and parallel-safe reducers for the LangGraph research workflow."""

from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict


def _merge_dicts(left: dict[str, str], right: dict[str, str]) -> dict[str, str]:
    """Merge node status dictionaries safely across parallel superstep branches."""
    merged = dict(left)
    merged.update(right)
    return merged


def _dedup_append(left: list[str], right: list[str]) -> list[str]:
    """Append string identifiers while preserving order and deduplicating."""
    seen = set(left)
    merged = list(left)
    for item in right:
        if item and item not in seen:
            seen.add(item)
            merged.append(item)
    return merged


class ResearchState(TypedDict, total=False):
    """Serializable LangGraph shared state persisted across checkpoints."""

    # Request inputs (immutable across run)
    execution_id: str
    organization_id: str
    project_id: str | None
    objective: str
    category: str | None
    brand_or_product: str | None
    target_countries: list[str]
    research_depth: str
    target_urls: list[str]
    model_provider: str | None
    model_name: str | None

    # Bounded execution limits & start time
    started_at_epoch: float
    max_duration_seconds: int
    max_iterations: int
    max_collection_tasks: int
    max_retries: int
    max_tokens: int
    max_cost_usd: str | None
    items_per_task: int
    stale_observation_days: int

    # Parallel-safe accumulated counters & logs
    iterations_used: Annotated[int, operator.add]
    collection_tasks_used: Annotated[int, operator.add]
    prompt_tokens: Annotated[int, operator.add]
    completion_tokens: Annotated[int, operator.add]
    total_tokens: Annotated[int, operator.add]
    cost_records: Annotated[list[str], operator.add]
    collection_job_ids: Annotated[list[str], _dedup_append]
    product_ids: Annotated[list[str], _dedup_append]
    evidence_refs: Annotated[list[dict[str, Any]], operator.add]
    agent_events: Annotated[list[dict[str, Any]], operator.add]
    errors: Annotated[list[dict[str, Any]], operator.add]
    node_statuses: Annotated[dict[str, str], _merge_dicts]

    # Sequential stage outputs
    retry_count: int
    retry_tasks: list[dict[str, Any]]
    current_node: str
    progress_percent: int
    available_sources: list[dict[str, Any]]
    market_config: dict[str, Any]
    research_plan: dict[str, Any]

    discovered_competitors: list[dict[str, Any]]
    observed_competitor_map: dict[str, dict[str, Any]]
    product_summaries: list[dict[str, Any]]
    product_llm_summary: dict[str, Any]

    # Parallel branch outputs (disjoint keys written by pricing vs reviews)
    pricing_snapshots: list[dict[str, Any]]
    price_anomalies: list[dict[str, Any]]
    currencies_observed: list[str]
    pricing_summary: dict[str, Any]

    review_intelligence: dict[str, Any]
    review_availability_status: str

    # Post-join analysis outputs
    product_matches: list[dict[str, Any]]
    matching_summary: str
    qa_assessment: dict[str, Any]
    market_analysis: dict[str, Any]

    # Terminal outcome
    final_status: str
    error_summary: str | None
    verified_observations_count: int
