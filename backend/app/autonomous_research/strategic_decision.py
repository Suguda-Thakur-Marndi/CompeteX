"""Agent 7 — Strategic Decision: Phase 7 deterministic simulation & grounded proposals."""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.autonomous_research.runtime import (
    AutonomousAgentRuntime,
    build_evidence_link_dict,
    build_finding_dict,
    run_tracked_agent,
)
from app.models.autonomous_research import (
    AutonomousRecommendationPriority,
    EvidenceClassification,
    FindingCategory,
    RecommendationApprovalStatus,
)


class DecisionFramingLLMOutput(BaseModel):
    """Optional strategic framing; never supplies or overrides simulation calculations."""

    action_summary: str = Field(max_length=500)
    rationale: str = Field(max_length=700)
    risks: list[str] = Field(default_factory=list, max_length=4)


_DECISION_PROMPT = """You are the CompeteX Strategic Decision Framing Agent.
Summarize ONLY the deterministic simulation metrics, baseline prices, and evidence provided.
NEVER invent revenue, profit margins without cost data, unit sales, or market share."""


async def run_strategic_decision_agent(
    state: dict[str, Any], runtime: AutonomousAgentRuntime
) -> dict[str, Any]:
    """Propose and deterministically simulate strategic actions reusing Phase 7 engine."""
    agent_key = "strategic_decision"

    async def _run(run_id: UUID) -> dict[str, Any]:
        pricing_out = dict(state.get("pricing_output") or {})
        products = list(pricing_out.get("products") or [])
        if not products:
            ctx_pricing = await runtime.invoke_tool(agent_key, "read_pricing_context")
            products = list(ctx_pricing.get("summaries") or [])

        persisted_fc = await runtime.invoke_tool(agent_key, "read_persisted_forecasts")
        eligible_fc = next(
            (f for f in persisted_fc if f.get("eligibility_status") == "ELIGIBLE"), None
        )

        # Pick first product with positive verified latest price to execute Phase 7 simulation
        anchor_prod = next(
            (
                p
                for p in products
                if p.get("product_id")
                and (p.get("current_price") or p.get("latest_price"))
                and Decimal(str(p.get("current_price") or p.get("latest_price"))) > Decimal("0")
            ),
            None,
        )

        recommendations: list[dict[str, Any]] = []
        findings: list[dict[str, Any]] = []
        ev_links: list[dict[str, Any]] = []
        usage = None

        if anchor_prod is not None:
            curr = str(anchor_prod.get("currency_code") or "USD").upper()
            baseline_px = Decimal(
                str(anchor_prod.get("current_price") or anchor_prod.get("latest_price"))
            )
            prod_id = str(anchor_prod["product_id"])
            mkt_id = str(anchor_prod["market_id"]) if anchor_prod.get("market_id") else None

            sim_res = await runtime.invoke_tool(
                agent_key,
                "execute_phase7_simulation",
                name=(
                    "Autonomous Price Positioning (-8%): "
                    f"{str(anchor_prod.get('product_title') or prod_id)[:80]}"
                ),
                scenario_type="pricing_adjustment",
                product_id=prod_id,
                market_id=mkt_id,
                target_currency=curr,
                config_payload={
                    "pricing_mode": "manual",
                    "adjustment_percent": "-8",
                },
                assumptions=[
                    {
                        "assumption_key": "baseline_price",
                        "assumption_value": str(baseline_px),
                        "unit": "currency",
                        "currency": curr,
                        "source_type": "observed_data",
                        "source_reference": f"product:{prod_id}",
                    },
                    {
                        "assumption_key": "adjustment_percent",
                        "assumption_value": "-8",
                        "unit": "percent",
                        "source_type": "user_input",
                        "source_reference": "phase10_strategic_decision_candidate",
                    },
                ],
            )
            sim_run_id = sim_res["simulation_run_id"]
            metrics = {m["metric_key"]: m for m in sim_res.get("metrics") or []}
            price_metric = metrics.get("proposed_price") or next(iter(metrics.values()), {})
            sim_val = price_metric.get("simulated_value") or str(
                (baseline_px * Decimal("0.92")).quantize(Decimal("0.01"))
            )
            diff_val = price_metric.get("difference_value")

            f_ref = "dec-sim-1"
            claim = (
                f"Deterministic Phase 7 pricing simulation adjusted observed baseline "
                f"{baseline_px} {curr} by -8% to {sim_val} {curr} "
                f"(delta={diff_val} {curr}; unit cost unprovided, margin uncalculated)."
            )
            findings.append(
                build_finding_dict(
                    execution_id=str(runtime.tool_ctx.execution_id),
                    finding_ref=f_ref,
                    agent_name="Strategic Decision Agent",
                    finding_category=FindingCategory.DECISION.value,
                    classification=EvidenceClassification.CALCULATED_RESULT.value,
                    title=(
                        "Simulated -8% price positioning for "
                        f"{str(anchor_prod.get('product_title') or prod_id)[:70]}"
                    ),
                    claim_text=claim,
                    structured_payload=sim_res,
                    currency_code=curr,
                    market_code=anchor_prod.get("country_code"),
                    confidence_score=float(sim_res.get("confidence_score") or 0.72),
                    freshness_status="fresh",
                    canonical_key=f"sim:{sim_run_id}",
                )
            )
            ev_links.append(
                build_evidence_link_dict(
                    finding_ref=f_ref,
                    source_type="phase7_simulation",
                    product_id=prod_id,
                    simulation_run_id=sim_run_id,
                    forecast_run_id=eligible_fc["forecast_run_id"] if eligible_fc else None,
                    currency_code=curr,
                )
            )

            rec_ref = "rec-pricing-1"
            action_summary = (
                f"Evaluate controlled -8% price adjustment to {sim_val} {curr} on "
                f"{anchor_prod.get('product_title')} (pending human commercial sign-off)."
            )
            rationale = claim
            risks = [
                "Margin impact cannot be verified without verified product unit_cost input.",
                *(sim_res.get("warnings") or [])[:2],
            ]

            llm_out, usage, _ = await runtime.invoke_structured_llm(
                agent_key=agent_key,
                run_id=run_id,
                schema=DecisionFramingLLMOutput,
                system_prompt=_DECISION_PROMPT,
                user_prompt=json.dumps(
                    {
                        "product": anchor_prod.get("product_title"),
                        "currency": curr,
                        "baseline_price": str(baseline_px),
                        "simulated_price": sim_val,
                        "difference": diff_val,
                        "warnings": sim_res.get("warnings"),
                    },
                    ensure_ascii=False,
                ),
                state=state,
            )
            if llm_out is not None:
                action_summary = llm_out.action_summary or action_summary
                rationale = llm_out.rationale or rationale
                if llm_out.risks:
                    risks = llm_out.risks

            recommendations.append(
                {
                    "recommendation_ref": rec_ref,
                    "simulation_run_id": sim_run_id,
                    "forecast_run_id": eligible_fc["forecast_run_id"] if eligible_fc else None,
                    "title": f"Evaluate -8% pricing adjustment ({sim_val} {curr})",
                    "action_summary": action_summary,
                    "rationale": rationale,
                    "priority": AutonomousRecommendationPriority.MEDIUM.value,
                    "expected_tradeoffs": [
                        f"Reduces unit price by {abs(Decimal(str(diff_val)))} {curr}"
                        if diff_val
                        else "Adjusts headline catalog positioning -8%"
                    ],
                    "risks": risks,
                    "assumptions_json": {
                        "baseline_price": str(baseline_px),
                        "simulated_price": str(sim_val),
                        "currency_code": curr,
                        "unit_cost_available": False,
                    },
                    "supporting_finding_refs": [f_ref],
                    "confidence_score": f"{float(sim_res.get('confidence_score') or 0.72):.3f}",
                    "qa_status": "needs_review",
                    "approval_status": RecommendationApprovalStatus.PENDING.value,
                }
            )
            ev_links.append(
                build_evidence_link_dict(
                    recommendation_ref=rec_ref,
                    source_type="phase7_simulation",
                    product_id=prod_id,
                    simulation_run_id=sim_run_id,
                    currency_code=curr,
                )
            )
        else:
            f_ref = "dec-no-price-baseline"
            findings.append(
                build_finding_dict(
                    execution_id=str(runtime.tool_ctx.execution_id),
                    finding_ref=f_ref,
                    agent_name="Strategic Decision Agent",
                    finding_category=FindingCategory.DECISION.value,
                    classification=EvidenceClassification.ASSUMPTION.value,
                    title="Insufficient observed pricing baseline for simulation",
                    claim_text=(
                        "Strategic Decision Agent declined to run numeric pricing simulations "
                        "because no verified positive price observation was available in scope."
                    ),
                    confidence_score=0.80,
                    qa_status="incomplete",
                )
            )
            ev_links.append(
                build_evidence_link_dict(
                    finding_ref=f_ref,
                    source_type="decision_gate",
                    source_url="internal://autonomous-research/decision/missing-baseline",
                )
            )

        await runtime.budget_tracker.reserve_evidence_capacity(len(ev_links))
        return {
            "decision_output": {
                "simulations_run": 1 if anchor_prod is not None else 0,
                "recommendations_count": len(recommendations),
            },
            "recommendations": recommendations,
            "findings": findings,
            "evidence_links": ev_links,
            "_model_usage": usage,
            "_output_summary": {
                "simulations_run": 1 if anchor_prod is not None else 0,
                "recommendations_proposed": len(recommendations),
            },
        }

    return await run_tracked_agent(
        runtime,
        state,
        agent_key=agent_key,
        current_task="Running Phase 7 deterministic simulation for candidate strategic actions",
        coro_fn=_run,
    )
