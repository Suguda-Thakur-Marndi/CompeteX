"""Typed LangGraph shared state and parallel-safe reducers for Phase 10 workflows."""

from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict


def _merge_status_dicts(left: dict[str, str], right: dict[str, str]) -> dict[str, str]:
    merged = dict(left)
    merged.update(right)
    return merged


def _merge_nested_dicts(
    left: dict[str, dict[str, Any]], right: dict[str, dict[str, Any]]
) -> dict[str, dict[str, Any]]:
    merged = dict(left)
    merged.update(right)
    return merged


def _dedup_str_append(left: list[str], right: list[str]) -> list[str]:
    seen = set(left)
    merged = list(left)
    for item in right:
        if item and item not in seen:
            seen.add(item)
            merged.append(item)
    return merged


def _merge_findings_by_fingerprint(
    left: list[dict[str, Any]], right: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Deduplicate findings across parallel branches and bounded retries cleanly."""
    by_fp: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for item in [*left, *right]:
        fp = str(item.get("dedup_fingerprint") or item.get("finding_ref") or id(item))
        if fp not in by_fp:
            order.append(fp)
        by_fp[fp] = dict(item)
    return [by_fp[k] for k in order]


def _dedup_evidence_links(
    left: list[dict[str, Any]], right: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Preserve unique evidence links keyed by target finding/recommendation and source anchor."""
    by_key: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for item in [*left, *right]:
        key = "|".join(
            [
                str(item.get("finding_ref") or ""),
                str(item.get("recommendation_ref") or ""),
                str(item.get("source_type") or ""),
                str(item.get("source_url") or ""),
                str(item.get("product_id") or ""),
                str(item.get("competitor_id") or ""),
                str(item.get("price_observation_id") or ""),
                str(item.get("review_observation_id") or ""),
                str(item.get("forecast_run_id") or ""),
                str(item.get("simulation_run_id") or ""),
                str(item.get("raw_evidence_id") or ""),
            ]
        )
        if key not in by_key:
            order.append(key)
        by_key[key] = dict(item)
    return [by_key[k] for k in order]


class AutonomousResearchState(TypedDict, total=False):
    """Serializable LangGraph state persisted cleanly via PostgresSaver checkpoints."""

    # Immutable request metadata
    execution_id: str
    organization_id: str
    project_id: str | None
    autonomous_project_id: str | None
    objective_id: str | None
    execution_plan_id: str | None
    created_by_id: str | None

    objective_title: str
    objective_text: str
    category: str | None
    brand_or_product: str | None
    target_countries: list[str]
    competitor_hints: list[str]
    product_categories: list[str]
    research_depth: str
    target_urls: list[str]
    requested_agents: list[str]
    model_provider: str | None
    model_name: str | None
    fallback_on_llm_error: bool
    allow_live_collection: bool

    # Immutable execution budget & timing bounds
    started_at_epoch: float
    budget_limits: dict[str, Any]
    max_duration_seconds: int
    max_retries: int
    per_agent_timeout_seconds: float
    stale_observation_days: int

    # Parallel-safe accumulated telemetry, findings & evidence
    iterations_used: Annotated[int, operator.add]
    tool_calls_used: Annotated[int, operator.add]
    prompt_tokens: Annotated[int, operator.add]
    completion_tokens: Annotated[int, operator.add]
    total_tokens: Annotated[int, operator.add]
    cost_records: Annotated[list[str], operator.add]
    evidence_count: Annotated[int, operator.add]
    findings: Annotated[list[dict[str, Any]], _merge_findings_by_fingerprint]
    evidence_links: Annotated[list[dict[str, Any]], _dedup_evidence_links]
    agent_events: Annotated[list[dict[str, Any]], operator.add]
    errors: Annotated[list[dict[str, Any]], operator.add]
    warnings: Annotated[list[str], _dedup_str_append]
    completed_agents: Annotated[list[str], _dedup_str_append]
    node_statuses: Annotated[dict[str, str], _merge_status_dicts]
    node_timestamps: Annotated[dict[str, dict[str, Any]], _merge_nested_dicts]

    # Planner outputs
    plan: dict[str, Any]
    selected_agents: list[str]
    available_sources: list[dict[str, Any]]
    permitted_connectors: list[dict[str, Any]]
    market_config: dict[str, Any]

    # Disjoint domain agent outputs (parallel-safe)
    discovery_output: dict[str, Any]
    product_output: dict[str, Any]
    pricing_output: dict[str, Any]
    customer_output: dict[str, Any]
    market_output: dict[str, Any]

    # QA & Strategic Decision sequential stage outputs
    qa_pass_count: int
    retry_count: int
    retry_targets: list[str]
    qa_output: dict[str, Any]
    decision_output: dict[str, Any]
    recommendations: list[dict[str, Any]]

    # Stage 5 Human-in-the-Loop approval governance & pause/resume state
    require_plan_approval: bool
    require_action_approval: bool
    require_budget_approval: bool
    require_scope_change_approval: bool
    require_recommendation_approval: bool
    require_separation_of_duties: bool
    consequential_actions: list[dict[str, Any]]
    proposed_scope_changes: dict[str, Any]
    baseline_scope: dict[str, Any]
    pending_approval_id: str | None
    active_approval_type: str | None
    gate_decisions: Annotated[dict[str, dict[str, Any]], _merge_nested_dicts]
    plan_gate_outcome: str | None
    action_gate_outcome: str | None

    # Synthesis / terminal state
    report_id: str | None
    report_summary: dict[str, Any]
    final_status: str
    error_summary: str | None
    verified_findings_count: int
