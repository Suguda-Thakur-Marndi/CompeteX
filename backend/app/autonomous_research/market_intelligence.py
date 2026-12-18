"""Agent 6 — Market Intelligence: Phase 4 benchmarks, opportunities, & Phase 6 positioning."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from app.autonomous_research.runtime import (
    AutonomousAgentRuntime,
    build_evidence_link_dict,
    build_finding_dict,
    run_tracked_agent,
)
from app.models.autonomous_research import EvidenceClassification, FindingCategory


async def run_market_intelligence_agent(
    state: dict[str, Any], runtime: AutonomousAgentRuntime
) -> dict[str, Any]:
    """Analyze assortment, positioning, and supply-side opportunities without demand claims."""
    agent_key = "market_intelligence"

    async def _run(_run_id: UUID) -> dict[str, Any]:
        countries = state.get("target_countries") or []
        country = countries[0] if len(countries) == 1 else None
        benchmarks = await runtime.invoke_tool(
            agent_key, "compute_competitor_benchmarks", country_code=country
        )
        opportunities = await runtime.invoke_tool(
            agent_key, "detect_market_opportunities", country_code=country
        )
        positioning = await runtime.invoke_tool(agent_key, "analyze_product_positioning")

        comp_rows = list(benchmarks.get("benchmarks") or [])
        opp_rows = list(opportunities.get("opportunities") or [])
        findings: list[dict[str, Any]] = []
        ev_links: list[dict[str, Any]] = []

        for idx, comp in enumerate(comp_rows[:10]):
            f_ref = f"mkt-bench-{idx}"
            comp_id = comp.get("competitor_id")
            breadth = comp.get("catalog_breadth", comp.get("catalog_product_count", 0))
            med_px = comp.get("median_price") or comp.get("avg_price") or "unavailable"
            findings.append(
                build_finding_dict(
                    execution_id=str(runtime.tool_ctx.execution_id),
                    finding_ref=f_ref,
                    agent_name="Market Intelligence Agent",
                    finding_category=FindingCategory.MARKET.value,
                    classification=EvidenceClassification.CALCULATED_RESULT.value,
                    title=f"Assortment & price posture: {comp.get('competitor_name', comp_id)}",
                    claim_text=(
                        f"{comp.get('competitor_name')} lists {breadth} "
                        f"observed catalog product(s) across categories "
                        f"{comp.get('categories') or []}; price posture="
                        f"{med_px} "
                        f"(catalog breadth does not imply revenue or market share)."
                    ),
                    structured_payload=comp,
                    market_code=country,
                    confidence_score=0.85,
                    freshness_status="fresh",
                    canonical_key=f"benchmark:{comp_id}:{country}",
                )
            )
            ev_links.append(
                build_evidence_link_dict(
                    finding_ref=f_ref,
                    source_type="competitor_benchmarking",
                    competitor_id=str(comp_id) if comp_id else None,
                    source_url=None if comp_id else "internal://autonomous-research/market/bench",
                    market_code=country,
                )
            )

        for idx, opp in enumerate(opp_rows[:10]):
            f_ref = f"mkt-opp-{idx}"
            p_refs = opp.get("product_references") or []
            first_prod_id = (
                str(p_refs[0]["product_id"]) if p_refs and p_refs[0].get("product_id") else None
            )
            ev_urls = list(opp.get("evidence_urls") or [])
            findings.append(
                build_finding_dict(
                    execution_id=str(runtime.tool_ctx.execution_id),
                    finding_ref=f_ref,
                    agent_name="Market Intelligence Agent",
                    finding_category=FindingCategory.MARKET.value,
                    classification=EvidenceClassification.CALCULATED_RESULT.value,
                    title=str(opp.get("title") or opp.get("opportunity_type") or "Market signal")[
                        :180
                    ],
                    claim_text=(
                        f"{opp.get('summary') or ''} (Supply-side catalog/price signal only; "
                        "does not infer customer demand or market share.)"
                    ).strip(),
                    structured_payload=opp,
                    market_code=opp.get("country_code") or country,
                    confidence_score=float(opp.get("confidence_score") or 0.70),
                    freshness_status="fresh",
                    canonical_key=f"opp:{opp.get('opportunity_type')}:{opp.get('title')}",
                )
            )
            ev_links.append(
                build_evidence_link_dict(
                    finding_ref=f_ref,
                    source_type="opportunity_engine",
                    product_id=first_prod_id,
                    source_url=(
                        str(ev_urls[0])
                        if ev_urls
                        else (
                            None
                            if first_prod_id
                            else "internal://autonomous-research/market/opportunity"
                        )
                    ),
                    market_code=opp.get("country_code") or country,
                )
            )

        await runtime.budget_tracker.reserve_evidence_capacity(len(ev_links))
        return {
            "market_output": {
                "benchmarks_count": len(comp_rows),
                "opportunities_count": len(opp_rows),
                "positioning_groups_count": len(positioning),
                "competitors": comp_rows[:10],
                "opportunities": opp_rows[:10],
                "positioning": positioning[:10],
            },
            "findings": findings,
            "evidence_links": ev_links,
            "_output_summary": {
                "benchmarks_count": len(comp_rows),
                "opportunities_count": len(opp_rows),
                "positioning_groups": len(positioning),
            },
        }

    return await run_tracked_agent(
        runtime,
        state,
        agent_key=agent_key,
        current_task="Benchmarking assortments, positioning, and supply-side opportunities",
        coro_fn=_run,
    )
