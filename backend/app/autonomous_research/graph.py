"""Conditional 9-agent LangGraph StateGraph orchestration for Phase 10 workflows."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.errors import GraphBubbleUp
from langgraph.graph import END, START, StateGraph
from langgraph.types import RetryPolicy, interrupt

from app.autonomous_research.agent_registry import PARALLEL_RESEARCH_AGENT_KEYS
from app.autonomous_research.customer_intelligence import run_customer_intelligence_agent
from app.autonomous_research.discovery import run_discovery_agent
from app.autonomous_research.evidence_qa import run_evidence_qa_agent
from app.autonomous_research.exceptions import (
    AgentTimeoutError,
    AgentToolPermissionError,
    BudgetExceededError,
    ResearchCancelledError,
)
from app.autonomous_research.gates import (
    requires_action_gate,
    requires_plan_gate,
    run_action_approval_gate,
    run_plan_approval_gate,
)
from app.autonomous_research.market_intelligence import run_market_intelligence_agent
from app.autonomous_research.planner import run_planner_agent
from app.autonomous_research.pricing_intelligence import run_pricing_intelligence_agent
from app.autonomous_research.product_intelligence import run_product_intelligence_agent
from app.autonomous_research.runtime import AutonomousAgentRuntime
from app.autonomous_research.state import AutonomousResearchState
from app.autonomous_research.strategic_decision import run_strategic_decision_agent
from app.autonomous_research.synthesis import run_synthesis_agent

_BRANCH_AGENT_TO_NODE: dict[str, str] = {
    "product_intelligence": "product",
    "pricing_intelligence": "pricing",
    "customer_intelligence": "customer",
    "market_intelligence": "market",
}


def is_transient_node_error(exc: Exception) -> bool:
    """Retry only unexpected transient I/O errors; never retry interrupt/cancel/budget/security."""
    if isinstance(
        exc,
        (
            GraphBubbleUp,
            ResearchCancelledError,
            BudgetExceededError,
            AgentToolPermissionError,
            AgentTimeoutError,
        ),
    ):
        return False
    return isinstance(exc, (ConnectionError, OSError))


def select_parallel_research_nodes(state: AutonomousResearchState) -> list[str]:
    """Resolve active parallel research domain nodes strictly from Planner output."""
    selected = set(state.get("selected_agents") or [])
    targets = [_BRANCH_AGENT_TO_NODE[k] for k in PARALLEL_RESEARCH_AGENT_KEYS if k in selected]
    return targets if targets else ["qa_gate_1"]


def route_after_planner(state: AutonomousResearchState) -> list[str] | str:
    """Route to HITL plan/budget/scope gate when required, else discovery/parallel domain nodes."""
    if requires_plan_gate(state):
        return "plan_approval_gate"
    selected = set(state.get("selected_agents") or [])
    if "competitor_discovery" in selected:
        return ["discovery"]
    return select_parallel_research_nodes(state)


def route_after_plan_gate(state: AutonomousResearchState) -> list[str] | str:
    """Terminate on rejected pre-domain gate; otherwise proceed with (possibly narrowed) scope."""
    if state.get("plan_gate_outcome") == "rejected_terminate":
        return END
    selected = set(state.get("selected_agents") or [])
    if "competitor_discovery" in selected:
        return ["discovery"]
    return select_parallel_research_nodes(state)


def route_after_discovery(state: AutonomousResearchState) -> list[str]:
    """Fan out to all selected parallel domain intelligence agents."""
    return select_parallel_research_nodes(state)


def route_after_qa_gate_1(state: AutonomousResearchState) -> list[str] | str:
    """Route to bounded retry targets, Strategic Decision, Action Approval Gate, or Synthesis."""
    retry_targets = [
        str(t) for t in (state.get("retry_targets") or []) if t in _BRANCH_AGENT_TO_NODE.values()
    ]
    retry_count = int(state.get("retry_count") or 0)
    max_retries = int(state.get("max_retries") or 0)
    if retry_targets and retry_count <= max_retries:
        return retry_targets

    selected = set(state.get("selected_agents") or [])
    if "strategic_decision" in selected:
        return "decision"
    if requires_action_gate(state):
        return "action_approval_gate"
    return "synthesis"


def route_after_qa_gate_2(state: AutonomousResearchState) -> str:
    """Route through action/recommendation approval gate when required, else synthesis."""
    if requires_action_gate(state):
        return "action_approval_gate"
    return "synthesis"


def build_autonomous_research_graph(
    runtime_resolver: Callable[[str], AutonomousAgentRuntime],
    *,
    checkpointer: BaseCheckpointSaver | None = None,
):
    """Compile Phase 10's conditional, parallel, checkpointed 9-agent LangGraph topology."""
    retry_policy = RetryPolicy(
        max_attempts=2,
        initial_interval=0.25,
        backoff_factor=2.0,
        retry_on=is_transient_node_error,
    )

    def _wrap(
        fn: Callable[[dict[str, Any], AutonomousAgentRuntime], Any],
        *,
        node_label: str | None = None,
        check_manual_pause: bool = True,
    ) -> Callable[[AutonomousResearchState], Any]:
        async def _node(state: AutonomousResearchState) -> dict[str, Any]:
            execution_id = str(state["execution_id"])
            runtime = runtime_resolver(execution_id)
            if check_manual_pause and await runtime.is_paused():
                lbl = node_label or fn.__name__
                await runtime.mark_execution_paused(node_name=lbl)
                interrupt({"gate": "manual_pause", "node_name": lbl, "execution_id": execution_id})
            return await fn(dict(state), runtime)

        return _node

    async def _qa_pass_1(state: AutonomousResearchState) -> dict[str, Any]:
        execution_id = str(state["execution_id"])
        runtime = runtime_resolver(execution_id)
        if await runtime.is_paused():
            await runtime.mark_execution_paused(node_name="qa_gate_1")
            interrupt(
                {"gate": "manual_pause", "node_name": "qa_gate_1", "execution_id": execution_id}
            )
        return await run_evidence_qa_agent(dict(state), runtime, pass_number=1)

    async def _qa_pass_2(state: AutonomousResearchState) -> dict[str, Any]:
        execution_id = str(state["execution_id"])
        runtime = runtime_resolver(execution_id)
        if await runtime.is_paused():
            await runtime.mark_execution_paused(node_name="qa_gate_2")
            interrupt(
                {"gate": "manual_pause", "node_name": "qa_gate_2", "execution_id": execution_id}
            )
        return await run_evidence_qa_agent(dict(state), runtime, pass_number=2)

    builder = StateGraph(AutonomousResearchState)
    builder.add_node(
        "planner", _wrap(run_planner_agent, node_label="planner"), retry_policy=retry_policy
    )
    builder.add_node(
        "plan_approval_gate",
        _wrap(run_plan_approval_gate, node_label="plan_approval_gate", check_manual_pause=False),
        retry_policy=retry_policy,
    )
    builder.add_node(
        "discovery", _wrap(run_discovery_agent, node_label="discovery"), retry_policy=retry_policy
    )
    builder.add_node(
        "product",
        _wrap(run_product_intelligence_agent, node_label="product"),
        retry_policy=retry_policy,
    )
    builder.add_node(
        "pricing",
        _wrap(run_pricing_intelligence_agent, node_label="pricing"),
        retry_policy=retry_policy,
    )
    builder.add_node(
        "customer",
        _wrap(run_customer_intelligence_agent, node_label="customer"),
        retry_policy=retry_policy,
    )
    builder.add_node(
        "market",
        _wrap(run_market_intelligence_agent, node_label="market"),
        retry_policy=retry_policy,
    )
    builder.add_node("qa_gate_1", _qa_pass_1, retry_policy=retry_policy)
    builder.add_node(
        "decision",
        _wrap(run_strategic_decision_agent, node_label="decision"),
        retry_policy=retry_policy,
    )
    builder.add_node("qa_gate_2", _qa_pass_2, retry_policy=retry_policy)
    builder.add_node(
        "action_approval_gate",
        _wrap(
            run_action_approval_gate, node_label="action_approval_gate", check_manual_pause=False
        ),
        retry_policy=retry_policy,
    )
    builder.add_node(
        "synthesis", _wrap(run_synthesis_agent, node_label="synthesis"), retry_policy=retry_policy
    )

    builder.add_edge(START, "planner")
    builder.add_conditional_edges(
        "planner",
        route_after_planner,
        {
            "plan_approval_gate": "plan_approval_gate",
            "discovery": "discovery",
            "product": "product",
            "pricing": "pricing",
            "customer": "customer",
            "market": "market",
            "qa_gate_1": "qa_gate_1",
        },
    )
    builder.add_conditional_edges(
        "plan_approval_gate",
        route_after_plan_gate,
        {
            END: END,
            "discovery": "discovery",
            "product": "product",
            "pricing": "pricing",
            "customer": "customer",
            "market": "market",
            "qa_gate_1": "qa_gate_1",
        },
    )
    builder.add_conditional_edges(
        "discovery",
        route_after_discovery,
        {
            "product": "product",
            "pricing": "pricing",
            "customer": "customer",
            "market": "market",
            "qa_gate_1": "qa_gate_1",
        },
    )

    # All domain agents converge at QA Gate 1 join barrier
    for branch_node in ("product", "pricing", "customer", "market"):
        builder.add_edge(branch_node, "qa_gate_1")

    builder.add_conditional_edges(
        "qa_gate_1",
        route_after_qa_gate_1,
        {
            "product": "product",
            "pricing": "pricing",
            "customer": "customer",
            "market": "market",
            "decision": "decision",
            "action_approval_gate": "action_approval_gate",
            "synthesis": "synthesis",
        },
    )
    builder.add_edge("decision", "qa_gate_2")
    builder.add_conditional_edges(
        "qa_gate_2",
        route_after_qa_gate_2,
        {
            "action_approval_gate": "action_approval_gate",
            "synthesis": "synthesis",
        },
    )
    builder.add_edge("action_approval_gate", "synthesis")
    builder.add_edge("synthesis", END)

    return builder.compile(checkpointer=checkpointer)
