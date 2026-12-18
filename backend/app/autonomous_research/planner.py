"""Agent 1 — Research Planner: objective parsing, selective agent routing, & plan hashing."""

from __future__ import annotations

import hashlib
import json
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.autonomous_research.agent_registry import validate_selected_agents
from app.autonomous_research.execution_budget import ExecutionBudget
from app.autonomous_research.runtime import (
    AutonomousAgentRuntime,
    build_evidence_link_dict,
    build_finding_dict,
    run_tracked_agent,
    sanitize_untrusted_text,
)
from app.models.autonomous_research import (
    AutonomousResearchProject,
    EvidenceClassification,
    FindingCategory,
    PlanApprovalStatus,
    ResearchExecutionPlan,
)
from app.repositories.agent_research import ResearchExecutionRepository


class PlannerRefinementLLMOutput(BaseModel):
    """Optional structured planning refinement constrained to approved sources & agents."""

    interpreted_objective: str = Field(max_length=500)
    research_questions: list[str] = Field(default_factory=list, max_length=6)
    additional_missing_inputs: list[str] = Field(default_factory=list, max_length=5)


_PLANNER_PROMPT = """You are the CompeteX Research Planner Agent.
Refine `interpreted_objective`, concise `research_questions`, and `additional_missing_inputs`
for the user objective strictly within the already-selected sources and configured markets.
Never invent sources, markets, budget increases, or extra agents."""


_EVIDENCE_REQUIREMENTS_BY_AGENT: dict[str, str] = {
    "competitor_discovery": "competitor_profiles",
    "product_intelligence": "product_specs_and_matches",
    "pricing_intelligence": "price_observations_and_fx",
    "customer_intelligence": "authorized_review_observations",
    "market_intelligence": "assortment_and_positioning_benchmarks",
    "strategic_decision": "phase7_deterministic_simulations",
}


def build_deterministic_plan_blueprint(
    *,
    objective_text: str,
    selected_agents: list[str],
    target_countries: list[str],
    target_urls: list[str] | None,
    budget_obj: ExecutionBudget,
    market_cfg: dict[str, Any],
    permitted: list[dict[str, Any]],
    sources: list[dict[str, Any]],
) -> dict[str, Any]:
    """Build deterministic plan questions, required evidence, tasks, and missing-input disclosures."""
    required_evidence = [
        _EVIDENCE_REQUIREMENTS_BY_AGENT[ag]
        for ag in selected_agents
        if ag in _EVIDENCE_REQUIREMENTS_BY_AGENT
    ]
    missing_info: list[str] = []
    if market_cfg.get("unsupported_countries"):
        missing_info.append(
            f"Unsupported target markets requested: {market_cfg['unsupported_countries']}"
        )
    if not permitted:
        missing_info.append(
            "No tenant-authorized Phase 8 connectors have active SourcePolicy grants; "
            "relying strictly on existing database observations."
        )

    interpreted = objective_text[:500]
    questions = [f"Evaluate verified evidence for: {interpreted[:180]}"]
    source_keys = sorted(
        {
            *(c["connector_key"] for c in permitted),
            *(s["source_key"] for s in sources[:5]),
        }
    )
    planned_tasks = [
        {
            "agent_key": ag,
            "purpose": ag,
            "target_countries": [
                c["country_code"] for c in market_cfg.get("configured_markets") or []
            ],
            "target_urls": list(target_urls or []),
        }
        for ag in selected_agents
    ]
    plan_hash = compute_plan_hash(
        interpreted=interpreted,
        selected_agents=selected_agents,
        target_countries=target_countries,
        budget_obj=budget_obj,
    )
    return {
        "interpreted_objective": interpreted,
        "research_questions": questions,
        "required_evidence_types": required_evidence,
        "selected_sources": source_keys,
        "planned_tasks": planned_tasks,
        "missing_information": missing_info,
        "plan_hash": plan_hash,
    }


def compute_plan_hash(
    *,
    interpreted: str,
    selected_agents: list[str],
    target_countries: list[str],
    budget_obj: ExecutionBudget,
) -> str:
    """Compute canonical SHA-256 plan digest for stale-approval protection."""
    return hashlib.sha256(
        json.dumps(
            {
                "objective": interpreted,
                "selected_agents": selected_agents,
                "countries": target_countries,
                "budget": budget_obj.to_dict(),
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()


def select_relevant_agents(
    *,
    objective_text: str,
    requested_agents: list[str] | None,
    target_urls: list[str] | None,
    research_depth: str,
) -> list[str]:
    """Select only domain and decision agents justified by the research objective."""
    if requested_agents:
        clean = validate_selected_agents(requested_agents)
        # Filter down to non-mandatory workflow agents cleanly
        return [
            k for k in clean if k not in {"research_planner", "evidence_qa", "research_synthesis"}
        ]

    text = objective_text.lower()
    selected: list[str] = []

    wants_discovery = bool(target_urls) or any(
        kw in text
        for kw in (
            "discover competitor",
            "find competitor",
            "new competitor",
            "discover store",
            "identify competitor",
            "scrape",
            "collect competitor",
        )
    )
    wants_product = any(
        kw in text
        for kw in (
            "product feature",
            "product spec",
            "product detail",
            "product comparison",
            "compare product",
            "product attribute",
            "product match",
            "feature",
            "spec",
            "specification",
            "sku",
            "gtin",
            "variant",
            "match",
            "catalog",
            "warranty",
        )
    )
    wants_pricing = any(
        kw in text
        for kw in (
            "price",
            "pricing",
            "discount",
            "forecast",
            "fx",
            "currency",
            "margin",
            "cost",
            "cheaper",
            "expensive",
        )
    )
    wants_customer = any(
        kw in text
        for kw in (
            "review",
            "complaint",
            "sentiment",
            "customer",
            "rating",
            "feedback",
            "pain point",
            "satisfaction",
        )
    )
    wants_market = any(
        kw in text
        for kw in (
            "market",
            "assortment",
            "positioning",
            "benchmark",
            "gap",
            "region",
            "country",
            "landscape",
        )
    )
    wants_decision = any(
        kw in text
        for kw in (
            "strategy",
            "strategic",
            "decision",
            "what-if",
            "what if",
            "simulate",
            "simulation",
            "recommend",
            "reduce price",
            "increase price",
            "campaign",
            "market entry",
        )
    )

    if wants_discovery:
        selected.append("competitor_discovery")
    if wants_product:
        selected.append("product_intelligence")
    if wants_pricing:
        selected.append("pricing_intelligence")
    if wants_customer:
        selected.append("customer_intelligence")
    if wants_market:
        selected.append("market_intelligence")
    if wants_decision:
        if "pricing_intelligence" not in selected and (wants_pricing or not wants_product):
            selected.append("pricing_intelligence")
        selected.append("strategic_decision")

    # Fallback for broad unspecialized objectives ("full competitive analysis", etc.)
    if not selected:
        selected = [
            "competitor_discovery",
            "product_intelligence",
            "pricing_intelligence",
            "market_intelligence",
            "strategic_decision",
        ]
        if research_depth == "deep":
            selected.append("customer_intelligence")

    return validate_selected_agents(selected)


async def run_planner_agent(
    state: dict[str, Any], runtime: AutonomousAgentRuntime
) -> dict[str, Any]:
    """Execute Agent 1 (Research Planner): interpret objective, route agents, & save plan."""
    agent_key = "research_planner"
    objective_text = sanitize_untrusted_text(state.get("objective_text") or "", max_length=2000)
    target_countries = [str(c).strip().upper() for c in (state.get("target_countries") or ["US"])]

    async def _run(run_id: UUID) -> dict[str, Any]:
        sources = await runtime.invoke_tool(agent_key, "list_available_sources")
        market_cfg = await runtime.invoke_tool(
            agent_key, "check_market_configuration", target_countries=target_countries
        )
        permitted = await runtime.invoke_tool(agent_key, "list_permitted_org_connectors")

        selected_agents = select_relevant_agents(
            objective_text=objective_text,
            requested_agents=state.get("requested_agents"),
            target_urls=state.get("target_urls"),
            research_depth=str(state.get("research_depth") or "standard"),
        )

        budget_dict = dict(state.get("budget_limits") or runtime.budget_tracker.budget.to_dict())
        budget_obj = ExecutionBudget.from_dict(budget_dict)

        blueprint = build_deterministic_plan_blueprint(
            objective_text=objective_text,
            selected_agents=selected_agents,
            target_countries=target_countries,
            target_urls=list(state.get("target_urls") or []),
            budget_obj=budget_obj,
            market_cfg=market_cfg,
            permitted=permitted,
            sources=sources,
        )
        required_evidence: list[str] = list(blueprint["required_evidence_types"])
        missing_info: list[str] = list(blueprint["missing_information"])
        interpreted: str = str(blueprint["interpreted_objective"])
        questions: list[str] = list(blueprint["research_questions"])
        source_keys: list[str] = list(blueprint["selected_sources"])
        planned_tasks: list[dict[str, Any]] = list(blueprint["planned_tasks"])
        usage = None

        llm_parsed, usage, fallback_note = await runtime.invoke_structured_llm(
            agent_key=agent_key,
            run_id=run_id,
            schema=PlannerRefinementLLMOutput,
            system_prompt=_PLANNER_PROMPT,
            user_prompt=json.dumps(
                {
                    "objective": interpreted,
                    "selected_agents": selected_agents,
                    "configured_markets": [
                        c["country_code"] for c in market_cfg.get("configured_markets") or []
                    ],
                    "available_source_keys": [s["source_key"] for s in sources],
                },
                ensure_ascii=False,
            ),
            state=state,
        )
        if llm_parsed is not None:
            interpreted = llm_parsed.interpreted_objective or interpreted
            if llm_parsed.research_questions:
                questions = llm_parsed.research_questions
            for note in llm_parsed.additional_missing_inputs:
                if note and note not in missing_info:
                    missing_info.append(note)

        plan_hash = compute_plan_hash(
            interpreted=interpreted,
            selected_agents=selected_agents,
            target_countries=target_countries,
            budget_obj=budget_obj,
        )

        plan_payload = {
            "interpreted_objective": interpreted,
            "selected_agents": selected_agents,
            "research_questions": questions,
            "required_evidence_types": required_evidence,
            "selected_sources": source_keys,
            "planned_tasks": planned_tasks,
            "missing_information": missing_info,
            "budget": budget_obj.to_dict(),
            "plan_hash": plan_hash,
            "llm_fallback_note": fallback_note,
        }

        findings: list[dict[str, Any]] = []
        ev_links: list[dict[str, Any]] = []
        if missing_info:
            f_ref = "plan-missing-inputs"
            findings.append(
                build_finding_dict(
                    execution_id=str(runtime.tool_ctx.execution_id),
                    finding_ref=f_ref,
                    agent_name="Research Planner Agent",
                    finding_category=FindingCategory.MARKET.value,
                    classification=EvidenceClassification.ASSUMPTION.value,
                    title="Research scope constraints & missing prerequisites",
                    claim_text="; ".join(missing_info),
                    structured_payload={"missing_information": missing_info},
                    confidence_score=0.90,
                    qa_status="verified",
                )
            )
            ev_links.append(
                build_evidence_link_dict(
                    finding_ref=f_ref,
                    source_type="planner_config_audit",
                    source_url="internal://autonomous-research/planner/config-check",
                    evidence_excerpt="; ".join(missing_info),
                )
            )

        # Persist plan & selected_agents cleanly on DB and resolve project governance flags
        ctx = runtime.tool_ctx
        require_plan_appr = bool(state.get("require_plan_approval"))
        require_budget_appr = bool(state.get("require_budget_approval"))
        require_scope_appr = bool(state.get("require_scope_change_approval"))
        require_action_appr = state.get("require_action_approval")
        require_rec_appr = bool(state.get("require_recommendation_approval"))
        require_sod = bool(state.get("require_separation_of_duties"))

        max_auto_tools = ctx.settings.autonomous_approval_max_auto_tool_calls
        if max_auto_tools is not None and budget_obj.max_tool_calls > int(max_auto_tools):
            require_budget_appr = True
        max_auto_cost = ctx.settings.autonomous_approval_max_auto_cost_usd
        if (
            max_auto_cost is not None
            and budget_obj.max_cost_usd is not None
            and float(budget_obj.max_cost_usd) > float(max_auto_cost)
        ):
            require_budget_appr = True
        if state.get("proposed_scope_changes"):
            require_scope_appr = True

        async with ctx.session_factory() as session:
            exec_repo = ResearchExecutionRepository(session)
            execution = await exec_repo.get_by_id(ctx.execution_id)
            if execution is not None:
                if execution.autonomous_project_id is not None:
                    proj = await session.get(
                        AutonomousResearchProject, execution.autonomous_project_id
                    )
                    if proj is not None:
                        if proj.require_plan_approval:
                            require_plan_appr = True
                        if require_action_appr is None:
                            require_action_appr = bool(proj.require_action_approval)
                        p_cfg = dict(proj.default_budget_json or {})
                        if p_cfg.get("require_separation_of_duties") or p_cfg.get(
                            "separation_of_duties"
                        ):
                            require_sod = True
                        if p_cfg.get("require_budget_approval"):
                            require_budget_appr = True

                needs_human_plan_gate = bool(
                    require_plan_appr or require_budget_appr or require_scope_appr
                )
                execution.selected_agents = list(selected_agents)
                if (
                    execution.autonomous_project_id is not None
                    and execution.objective_id is not None
                    and execution.execution_plan_id is None
                ):
                    max_ver = (
                        await session.execute(
                            select(func.max(ResearchExecutionPlan.version)).where(
                                ResearchExecutionPlan.objective_id == execution.objective_id
                            )
                        )
                    ).scalar_one_or_none()
                    next_version = int(max_ver or 0) + 1
                    plan_row = ResearchExecutionPlan(
                        organization_id=ctx.organization_id,
                        autonomous_project_id=execution.autonomous_project_id,
                        objective_id=execution.objective_id,
                        version=next_version,
                        interpreted_objective=interpreted,
                        selected_agents=list(selected_agents),
                        research_questions=questions,
                        required_evidence_types=required_evidence,
                        selected_sources=source_keys,
                        planned_tasks=planned_tasks,
                        missing_information=missing_info,
                        estimated_duration_seconds=budget_obj.max_duration_seconds,
                        requires_human_approval=needs_human_plan_gate,
                        approval_status=(
                            PlanApprovalStatus.PENDING.value
                            if needs_human_plan_gate
                            else PlanApprovalStatus.NOT_REQUIRED.value
                        ),
                        plan_hash=plan_hash,
                    )
                    session.add(plan_row)
                    await session.flush()
                    execution.execution_plan_id = plan_row.id
                    plan_payload["execution_plan_id"] = str(plan_row.id)
                elif execution.execution_plan_id is not None:
                    plan_row = await session.get(ResearchExecutionPlan, execution.execution_plan_id)
                    if plan_row is not None:
                        plan_payload["execution_plan_id"] = str(plan_row.id)
                        if plan_row.approval_status == PlanApprovalStatus.APPROVED.value:
                            # Pre-approved plan skips redundant plan_scope gate cleanly
                            require_plan_appr = False
            await session.commit()

        plan_payload["requires_human_approval"] = bool(
            require_plan_appr or require_budget_appr or require_scope_appr
        )
        baseline_scope = dict(state.get("baseline_scope") or {})
        if not baseline_scope:
            baseline_scope = {
                "target_countries": list(target_countries),
                "target_urls": list(state.get("target_urls") or []),
                "selected_agents": list(selected_agents),
            }

        return {
            "plan": plan_payload,
            "selected_agents": selected_agents,
            "available_sources": sources,
            "permitted_connectors": permitted,
            "market_config": market_cfg,
            "require_plan_approval": require_plan_appr,
            "require_budget_approval": require_budget_appr,
            "require_scope_change_approval": require_scope_appr,
            "require_action_approval": bool(
                True if require_action_appr is None else require_action_appr
            ),
            "require_recommendation_approval": require_rec_appr,
            "require_separation_of_duties": require_sod,
            "baseline_scope": baseline_scope,
            "findings": findings,
            "evidence_links": ev_links,
            "_model_usage": usage,
            "_output_summary": {
                "selected_agents": selected_agents,
                "plan_hash": plan_hash,
                "missing_inputs_count": len(missing_info),
                "requires_human_approval": plan_payload["requires_human_approval"],
            },
        }

    return await run_tracked_agent(
        runtime,
        state,
        agent_key=agent_key,
        current_task=(
            "Planning objective, checking permitted sources, and selecting relevant agents"
        ),
        allow_partial_failure=False,
        coro_fn=_run,
    )
