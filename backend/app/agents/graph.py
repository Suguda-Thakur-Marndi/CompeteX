"""Central LangGraph StateGraph orchestration for CompeteX AI Phase 3 research."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Literal

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import RetryPolicy

from app.agents.nodes.base import (
    AgentRuntime,
    BudgetExceededError,
    ResearchCancelledError,
)
from app.agents.nodes.discovery import run_discovery_node
from app.agents.nodes.market import run_market_node
from app.agents.nodes.matching import run_matching_node
from app.agents.nodes.persist import run_persist_node
from app.agents.nodes.planner import run_planner_node
from app.agents.nodes.pricing import run_pricing_node
from app.agents.nodes.product import run_product_node
from app.agents.nodes.quality import run_quality_node
from app.agents.nodes.reviews import run_reviews_node
from app.agents.state import ResearchState


def _is_transient_node_error(exc: Exception) -> bool:
    """Retry only unexpected transient errors; never retry cancel/budget/model errors."""
    if isinstance(exc, (ResearchCancelledError, BudgetExceededError)):
        return False
    return isinstance(exc, (ConnectionError, OSError))


def route_after_quality(state: ResearchState) -> Literal["product", "market"]:
    """Route back to product collection on bounded retry, else to market analysis."""
    qa = state.get("qa_assessment") or {}
    should_retry = bool(qa.get("should_retry"))
    retry_tasks = state.get("retry_tasks") or []
    retry_count = int(state.get("retry_count") or 0)
    max_retries = int(state.get("max_retries") or 2)
    iterations_used = int(state.get("iterations_used") or 0)
    max_iterations = int(state.get("max_iterations") or 12)
    tasks_used = int(state.get("collection_tasks_used") or 0)
    max_tasks = int(state.get("max_collection_tasks") or 6)

    if (
        should_retry
        and retry_tasks
        and retry_count <= max_retries
        and iterations_used < max_iterations - 2
        and tasks_used < max_tasks
    ):
        return "product"
    return "market"


def build_research_graph(
    runtime_resolver: Callable[[str], AgentRuntime],
    *,
    checkpointer: BaseCheckpointSaver | None = None,
):
    """Compile the Phase 3 multi-agent LangGraph StateGraph with optional checkpointer."""
    retry_policy = RetryPolicy(
        max_attempts=2,
        initial_interval=0.5,
        backoff_factor=2.0,
        retry_on=_is_transient_node_error,
    )

    def _wrap(
        fn: Callable[[ResearchState, AgentRuntime], Any],
    ) -> Callable[[ResearchState], Any]:
        async def _node(state: ResearchState) -> dict[str, Any]:
            execution_id = str(state["execution_id"])
            runtime = runtime_resolver(execution_id)
            return await fn(state, runtime)

        return _node

    builder = StateGraph(ResearchState)
    builder.add_node("planner", _wrap(run_planner_node), retry_policy=retry_policy)
    builder.add_node("discovery", _wrap(run_discovery_node), retry_policy=retry_policy)
    builder.add_node("product", _wrap(run_product_node), retry_policy=retry_policy)
    builder.add_node("pricing", _wrap(run_pricing_node), retry_policy=retry_policy)
    builder.add_node("reviews", _wrap(run_reviews_node), retry_policy=retry_policy)
    builder.add_node("matching", _wrap(run_matching_node), retry_policy=retry_policy)
    builder.add_node("quality", _wrap(run_quality_node), retry_policy=retry_policy)
    builder.add_node("market", _wrap(run_market_node), retry_policy=retry_policy)
    builder.add_node("persist", _wrap(run_persist_node), retry_policy=retry_policy)

    builder.add_edge(START, "planner")
    builder.add_edge("planner", "discovery")
    builder.add_edge("discovery", "product")

    # Parallel fan-out from product -> pricing & reviews, joining at matching
    builder.add_edge("product", "pricing")
    builder.add_edge("product", "reviews")
    builder.add_edge("pricing", "matching")
    builder.add_edge("reviews", "matching")

    builder.add_edge("matching", "quality")
    builder.add_conditional_edges(
        "quality",
        route_after_quality,
        {
            "product": "product",
            "market": "market",
        },
    )
    builder.add_edge("market", "persist")
    builder.add_edge("persist", END)

    return builder.compile(checkpointer=checkpointer)
