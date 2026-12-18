"""Agent 5 — Customer Intelligence: authorized reviews & PII-safe complaint extraction."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from app.autonomous_research.runtime import (
    AutonomousAgentRuntime,
    build_evidence_link_dict,
    build_finding_dict,
    run_tracked_agent,
    sanitize_untrusted_text,
)
from app.models.autonomous_research import EvidenceClassification, FindingCategory


async def run_customer_intelligence_agent(
    state: dict[str, Any], runtime: AutonomousAgentRuntime
) -> dict[str, Any]:
    """Extract complaints and needs strictly from authorized reviews with sample disclosures."""
    agent_key = "customer_intelligence"

    async def _run(_run_id: UUID) -> dict[str, Any]:
        countries = state.get("target_countries") or []
        country = countries[0] if len(countries) == 1 else None
        review_stats = await runtime.invoke_tool(
            agent_key, "analyze_authorized_reviews", country_code=country
        )
        customer_needs = await runtime.invoke_tool(
            agent_key, "analyze_customer_needs", country_code=country
        )

        status = str(customer_needs.get("availability_status") or "unavailable")
        sample_size = int(review_stats.get("total_reviews") or 0)
        findings: list[dict[str, Any]] = []
        ev_links: list[dict[str, Any]] = []

        if status == "unavailable" or sample_size == 0:
            f_ref = "cust-reviews-unavailable"
            reason = (
                customer_needs.get("unavailable_reason")
                or review_stats.get("unavailable_reason")
                or "No authorized customer review observations were collected."
            )
            findings.append(
                build_finding_dict(
                    execution_id=str(runtime.tool_ctx.execution_id),
                    finding_ref=f_ref,
                    agent_name="Customer Intelligence Agent",
                    finding_category=FindingCategory.CUSTOMER.value,
                    classification=EvidenceClassification.ASSUMPTION.value,
                    title="Authorized customer review data unavailable",
                    claim_text=sanitize_untrusted_text(reason, max_length=600),
                    structured_payload={"availability_status": status, "sample_size": sample_size},
                    market_code=country,
                    confidence_score=0.80,
                    qa_status="incomplete",
                )
            )
            ev_links.append(
                build_evidence_link_dict(
                    finding_ref=f_ref,
                    source_type="review_availability_check",
                    source_url="internal://autonomous-research/customer/unavailable",
                    evidence_excerpt=reason,
                )
            )
        else:
            needs = list(customer_needs.get("needs") or [])
            for idx, item in enumerate(needs[:10]):
                f_ref = f"cust-need-{idx}"
                topic_lbl = item.get("label") or item.get("topic_label") or "Theme"
                topic_key = item.get("category") or item.get("topic_key") or f"topic_{idx}"
                findings.append(
                    build_finding_dict(
                        execution_id=str(runtime.tool_ctx.execution_id),
                        finding_ref=f_ref,
                        agent_name="Customer Intelligence Agent",
                        finding_category=FindingCategory.CUSTOMER.value,
                        classification=EvidenceClassification.CALCULATED_RESULT.value,
                        title=f"Customer feedback theme: {topic_lbl}",
                        claim_text=(
                            f"Observed in {item.get('mention_count', 0)} authorized review(s) "
                            f"out of sample n={sample_size} "
                            f"(need_type={item.get('need_type', 'mixed')}; "
                            f"not extrapolated to uncollected buyers)."
                        ),
                        structured_payload=item,
                        market_code=country,
                        confidence_score=0.80 if sample_size >= 3 else 0.55,
                        freshness_status="fresh",
                        canonical_key=f"customer_need:{topic_key}:{country}",
                    )
                )
                ev_links.append(
                    build_evidence_link_dict(
                        finding_ref=f_ref,
                        source_type="authorized_review_analytics",
                        source_url="internal://autonomous-research/customer/reviews",
                        evidence_excerpt=(
                            f"Sample size={sample_size}; mentions={item.get('mention_count', 0)}"
                        ),
                    )
                )

        await runtime.budget_tracker.reserve_evidence_capacity(len(ev_links))
        return {
            "customer_output": {
                "availability_status": status,
                "sample_size": sample_size,
                "average_rating": review_stats.get("average_rating"),
                "sentiment_distribution": review_stats.get("sentiment_distribution") or {},
                "needs": customer_needs.get("needs") or [],
            },
            "findings": findings,
            "evidence_links": ev_links,
            "_output_summary": {
                "availability_status": status,
                "sample_size": sample_size,
                "needs_extracted": len(customer_needs.get("needs") or []),
            },
        }

    return await run_tracked_agent(
        runtime,
        state,
        agent_key=agent_key,
        current_task="Analyzing authorized review observations and customer needs",
        coro_fn=_run,
    )
