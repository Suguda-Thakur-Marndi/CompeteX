"""Market Analysis Agent node producing evidence-backed competitive intelligence."""

from __future__ import annotations

import json
import re
from typing import Any

from app.agents.nodes.base import (
    AgentRuntime,
    begin_agent_run,
    enforce_execution_guards,
    finish_agent_run,
    invoke_structured_model,
)
from app.agents.prompts.market import MARKET_SYSTEM_PROMPT
from app.agents.schemas.insight import MarketAnalysisOutput, MarketInsightCandidate
from app.agents.state import ResearchState
from app.agents.tools.market_tools import (
    save_evidence_references,
    save_validated_insights,
)
from app.analytics.benchmarking import CompetitorBenchmarkingService
from app.analytics.fx_provider import build_exchange_rate_provider
from app.analytics.opportunities import OpportunityDetectionEngine
from app.analytics.pricing import PricingAnalyticsService
from app.models.agent_research import AgentRunStatus, QAStatus

_UNSUPPORTED_SHARE_RE = re.compile(
    r"\b\d+(?:\.\d+)?%\s*market\s*share\b|\bmarket\s*share\s*of\b", re.I
)


async def run_market_node(state: ResearchState, runtime: AgentRuntime) -> dict[str, Any]:
    """Synthesize verified competitors, pricing, specs, and feedback into MarketInsights."""
    ctx = runtime.tool_ctx
    agent_name = "Market Analysis Agent"
    node_name = "market"
    await enforce_execution_guards(runtime, state)

    run_id, started_mono = await begin_agent_run(
        runtime,
        agent_name=agent_name,
        node_name=node_name,
        attempt_number=1,
        current_task="Synthesizing verified competitive intelligence and positioning gaps",
        progress_percent=92,
        input_summary={
            "qa_status": (state.get("qa_assessment") or {}).get("overall_status"),
        },
    )

    usages = []
    try:
        verified_competitors = [
            c
            for c in (state.get("discovered_competitors") or [])
            if c.get("qa_status") != QAStatus.REJECTED.value
        ]
        verified_products = [
            p
            for p in (state.get("product_summaries") or [])
            if p.get("qa_status") != QAStatus.REJECTED.value
        ]
        verified_matches = [
            m
            for m in (state.get("product_matches") or [])
            if m.get("qa_status") != QAStatus.REJECTED.value
        ]
        pricing_snapshots = list(state.get("pricing_snapshots") or [])
        review_intel = dict(state.get("review_intelligence") or {})
        qa_assessment = dict(state.get("qa_assessment") or {})

        valid_product_ids = {p["product_id"] for p in verified_products}
        valid_price_ids = {
            str(s["price_observation_id"])
            for s in pricing_snapshots
            if s.get("price_observation_id")
        }
        valid_evidence_urls = {
            str(ref.get("source_url"))
            for ref in (state.get("evidence_refs") or [])
            if ref.get("source_url")
        }

        if not verified_products and not verified_competitors:
            analysis = MarketAnalysisOutput(
                executive_summary=(
                    "No verified competitor or product observations survived quality assurance. "
                    "No market insights can be asserted without supporting evidence."
                ),
                insights=[
                    MarketInsightCandidate(
                        insight_type="quality_summary",
                        title="Insufficient Verified Observations",
                        summary=(
                            "The research run did not capture enough verified source records to "
                            "generate competitive market conclusions."
                        ),
                        measured_facts=[
                            f"Verified products: {len(verified_products)}",
                            f"Verified competitors: {len(verified_competitors)}",
                            (
                                "Review availability: "
                                f"{review_intel.get('availability_status', 'unavailable')}"
                            ),
                        ],
                        interpretations=[
                            "Consider broadening query terms, verifying target URLs, "
                            "or activating additional regional sources."
                        ],
                        confidence_score=0.4,
                        countries_covered=list(state.get("target_countries") or []),
                        supporting_product_ids=[],
                        supporting_price_ids=[],
                        evidence_urls=sorted(valid_evidence_urls)[:5],
                    )
                ],
                positioning_gaps=[],
                evidence_limitations=[
                    "Zero verified products or competitors collected for this objective."
                ],
            )
            insight_qa = QAStatus.INCOMPLETE.value
        else:
            fx_provider = build_exchange_rate_provider(ctx.settings, redis_client=ctx.redis_client)
            async with ctx.session_factory() as analytics_session:
                bench_ctx = await CompetitorBenchmarkingService(
                    fx_provider=fx_provider
                ).compute_benchmarks(
                    analytics_session,
                    organization_id=ctx.organization_id,
                    limit=10,
                )
                price_ctx = await PricingAnalyticsService(
                    fx_provider=fx_provider
                ).compute_pricing_analytics(
                    analytics_session,
                    organization_id=ctx.organization_id,
                    limit=10,
                )
                opp_ctx = await OpportunityDetectionEngine(
                    fx_provider=fx_provider
                ).detect_opportunities(
                    analytics_session,
                    organization_id=ctx.organization_id,
                    limit=10,
                )

            llm_out, usage = await invoke_structured_model(
                runtime,
                state,
                schema=MarketAnalysisOutput,
                system_prompt=MARKET_SYSTEM_PROMPT,
                user_prompt=json.dumps(
                    {
                        "objective": state.get("objective"),
                        "category": state.get("category"),
                        "target_countries": state.get("target_countries"),
                        "competitors": verified_competitors[:15],
                        "products": verified_products[:20],
                        "pricing_snapshots": pricing_snapshots[:20],
                        "price_anomalies": state.get("price_anomalies") or [],
                        "product_matches": verified_matches[:15],
                        "review_intelligence": review_intel,
                        "qa_summary": qa_assessment,
                        "deterministic_benchmarks": bench_ctx.get("benchmarks", []),
                        "deterministic_pricing_diffs": price_ctx.get("competitor_differences", []),
                        "deterministic_country_diffs": price_ctx.get("country_differences", []),
                        "detected_opportunities": opp_ctx.get("opportunities", []),
                    },
                    ensure_ascii=False,
                ),
                node_name=node_name,
                agent_name=agent_name,
                run_id=run_id,
            )
            usages.append(usage)

            sanitized_insights: list[MarketInsightCandidate] = []
            for raw_ins in llm_out.insights:
                if _UNSUPPORTED_SHARE_RE.search(raw_ins.summary):
                    continue
                filtered_facts = [
                    f for f in raw_ins.measured_facts if not _UNSUPPORTED_SHARE_RE.search(f)
                ]
                filtered_interps = [
                    i for i in raw_ins.interpretations if not _UNSUPPORTED_SHARE_RE.search(i)
                ]
                supp_prods = [
                    pid for pid in raw_ins.supporting_product_ids if pid in valid_product_ids
                ]
                supp_prices = [
                    pid for pid in raw_ins.supporting_price_ids if pid in valid_price_ids
                ]
                ev_urls = [u for u in raw_ins.evidence_urls if u in valid_evidence_urls]

                if not filtered_facts:
                    continue
                if not supp_prods and not supp_prices and not ev_urls:
                    supp_prods = list(valid_product_ids)[:3]
                    ev_urls = sorted(valid_evidence_urls)[:3]

                sanitized_insights.append(
                    MarketInsightCandidate(
                        insight_type=raw_ins.insight_type,
                        title=raw_ins.title,
                        summary=raw_ins.summary,
                        measured_facts=filtered_facts,
                        interpretations=filtered_interps,
                        confidence_score=raw_ins.confidence_score,
                        countries_covered=raw_ins.countries_covered
                        or list(state.get("target_countries") or []),
                        supporting_product_ids=supp_prods,
                        supporting_price_ids=supp_prices,
                        evidence_urls=ev_urls,
                        data_limitations=list(
                            raw_ins.data_limitations or llm_out.evidence_limitations
                        ),
                    )
                )

            if review_intel.get("availability_status") == "unavailable" and not any(
                i.insight_type == "review_availability" for i in sanitized_insights
            ):
                sanitized_insights.append(
                    MarketInsightCandidate(
                        insight_type="review_availability",
                        title="Customer Review Coverage Unavailable",
                        summary=(
                            review_intel.get("unavailable_reason")
                            or "No authorized customer review source was available "
                            "for the target products."
                        ),
                        measured_facts=[
                            "Authorized sources checked: "
                            + ", ".join(review_intel.get("authorized_sources_checked") or ["none"]),
                            "Observed review records: 0",
                        ],
                        interpretations=[
                            "Sentiment analysis was withheld rather than synthesized; supply "
                            "a permitted URL with Schema.org reviews or configure an authorized "
                            "review connector."
                        ],
                        confidence_score=1.0,
                        countries_covered=list(state.get("target_countries") or []),
                        supporting_product_ids=list(valid_product_ids)[:3],
                        supporting_price_ids=[],
                        evidence_urls=sorted(valid_evidence_urls)[:2],
                    )
                )

            analysis = MarketAnalysisOutput(
                executive_summary=llm_out.executive_summary,
                insights=sanitized_insights,
                positioning_gaps=llm_out.positioning_gaps,
                evidence_limitations=llm_out.evidence_limitations,
            )
            insight_qa = (
                QAStatus.VERIFIED.value
                if qa_assessment.get("overall_status") == QAStatus.VERIFIED.value
                else QAStatus.NEEDS_REVIEW.value
            )

        saved_insight_ids = await save_validated_insights(
            ctx,
            analysis.insights,
            qa_status=insight_qa,
        )

        insight_evidence_refs: list[dict[str, Any]] = []
        for ins, ins_id in zip(analysis.insights, saved_insight_ids, strict=False):
            for ev_url in ins.evidence_urls[:3]:
                insight_evidence_refs.append(
                    {
                        "source_url": ev_url,
                        "entity_type": "insight",
                        "entity_id": ins_id,
                        "evidence_summary": ins.title,
                    }
                )
        await save_evidence_references(ctx, insight_evidence_refs)

        await finish_agent_run(
            runtime,
            run_id=run_id,
            started_mono=started_mono,
            agent_name=agent_name,
            node_name=node_name,
            status=AgentRunStatus.COMPLETED,
            progress_percent=96,
            usages=usages,
            output_summary={
                "insights_generated": len(analysis.insights),
                "positioning_gaps": len(analysis.positioning_gaps),
            },
            current_task=f"Published {len(analysis.insights)} evidence-backed insight(s)",
        )

        prompt_tokens = sum(u.prompt_tokens for u in usages)
        completion_tokens = sum(u.completion_tokens for u in usages)
        total_tokens = sum(u.total_tokens for u in usages)
        cost_records = [
            str(u.estimated_cost_usd) for u in usages if u.estimated_cost_usd is not None
        ]

        return {
            "current_node": node_name,
            "progress_percent": 96,
            "iterations_used": 1,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total_tokens,
            "cost_records": cost_records,
            "evidence_refs": insight_evidence_refs,
            "node_statuses": {node_name: AgentRunStatus.COMPLETED.value},
            "market_analysis": analysis.model_dump(),
            "agent_events": [
                {
                    "agent_name": agent_name,
                    "event_type": "completed",
                    "message": f"Generated {len(analysis.insights)} market insight(s)",
                }
            ],
        }
    except Exception as exc:
        await finish_agent_run(
            runtime,
            run_id=run_id,
            started_mono=started_mono,
            agent_name=agent_name,
            node_name=node_name,
            status=AgentRunStatus.FAILED,
            progress_percent=92,
            usages=usages,
            error_message=str(exc),
        )
        raise
