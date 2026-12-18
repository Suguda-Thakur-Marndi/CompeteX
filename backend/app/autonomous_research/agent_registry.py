"""Canonical metadata registry for Phase 10's nine logical agents."""

from __future__ import annotations

from dataclasses import dataclass

PHASE10_WORKFLOW_VERSION = "phase10_v1"

DOMAIN_AGENT_KEYS: tuple[str, ...] = (
    "competitor_discovery",
    "product_intelligence",
    "pricing_intelligence",
    "customer_intelligence",
    "market_intelligence",
)

PARALLEL_RESEARCH_AGENT_KEYS: tuple[str, ...] = (
    "product_intelligence",
    "pricing_intelligence",
    "customer_intelligence",
    "market_intelligence",
)

STRATEGIC_AGENT_KEYS: tuple[str, ...] = ("strategic_decision",)

MANDATORY_AGENT_KEYS: tuple[str, ...] = (
    "research_planner",
    "evidence_qa",
    "research_synthesis",
)


@dataclass(frozen=True, slots=True)
class AgentSpec:
    """Descriptor for an individual logical research or decision agent."""

    agent_key: str
    node_name: str
    display_name: str
    phase_role: str
    is_mandatory: bool = False
    is_parallel_branch: bool = False


AGENT_REGISTRY: dict[str, AgentSpec] = {
    "research_planner": AgentSpec(
        agent_key="research_planner",
        node_name="planner",
        display_name="Research Planner Agent",
        phase_role="planner",
        is_mandatory=True,
    ),
    "competitor_discovery": AgentSpec(
        agent_key="competitor_discovery",
        node_name="discovery",
        display_name="Competitor Discovery Agent",
        phase_role="discovery",
    ),
    "product_intelligence": AgentSpec(
        agent_key="product_intelligence",
        node_name="product",
        display_name="Product Intelligence Agent",
        phase_role="domain_research",
        is_parallel_branch=True,
    ),
    "pricing_intelligence": AgentSpec(
        agent_key="pricing_intelligence",
        node_name="pricing",
        display_name="Pricing Intelligence Agent",
        phase_role="domain_research",
        is_parallel_branch=True,
    ),
    "customer_intelligence": AgentSpec(
        agent_key="customer_intelligence",
        node_name="customer",
        display_name="Customer Intelligence Agent",
        phase_role="domain_research",
        is_parallel_branch=True,
    ),
    "market_intelligence": AgentSpec(
        agent_key="market_intelligence",
        node_name="market",
        display_name="Market Intelligence Agent",
        phase_role="domain_research",
        is_parallel_branch=True,
    ),
    "strategic_decision": AgentSpec(
        agent_key="strategic_decision",
        node_name="decision",
        display_name="Strategic Decision Agent",
        phase_role="decision",
    ),
    "evidence_qa": AgentSpec(
        agent_key="evidence_qa",
        node_name="qa_gate_1",
        display_name="Evidence & Quality Assurance Agent",
        phase_role="qa_gate",
        is_mandatory=True,
    ),
    "research_synthesis": AgentSpec(
        agent_key="research_synthesis",
        node_name="synthesis",
        display_name="Research Synthesis Agent",
        phase_role="synthesis",
        is_mandatory=True,
    ),
}


def validate_selected_agents(agent_keys: list[str]) -> list[str]:
    """Normalize, deduplicate, and reject any unrecognized agent key."""
    seen: set[str] = set()
    validated: list[str] = []
    for raw in agent_keys:
        key = str(raw).strip().lower()
        if not key or key in seen:
            continue
        if key not in AGENT_REGISTRY:
            raise ValueError(f"Unrecognized Phase 10 agent key '{raw}'.")
        seen.add(key)
        validated.append(key)
    return validated


def agent_key_to_node(agent_key: str) -> str:
    """Resolve an agent registry key to its LangGraph node name."""
    return AGENT_REGISTRY[agent_key].node_name
