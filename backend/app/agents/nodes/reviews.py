"""Review Intelligence Agent node (runs in parallel with Pricing Intelligence)."""

from __future__ import annotations

import json
from typing import Any

from app.agents.nodes.base import (
    AgentRuntime,
    begin_agent_run,
    emit_event,
    enforce_execution_guards,
    finish_agent_run,
    invoke_structured_model,
)
from app.agents.prompts.reviews import REVIEWS_SYSTEM_PROMPT
from app.agents.schemas.review import (
    ReviewIntelligenceOutput,
    ReviewLLMAnalysis,
    ReviewObservationItem,
)
from app.agents.state import ResearchState
from app.agents.tools.market_tools import save_evidence_references
from app.agents.tools.product_tools import retrieve_review_observations
from app.models.agent_research import AgentRunStatus
from app.repositories.agent_research import ResearchExecutionRepository


async def run_reviews_node(state: ResearchState, runtime: AgentRuntime) -> dict[str, Any]:
    """Retrieve authorized reviews if available; never fabricate synthetic customer feedback."""
    ctx = runtime.tool_ctx
    agent_name = "Review Intelligence Agent"
    node_name = "reviews"
    await enforce_execution_guards(runtime, state)

    run_id, started_mono = await begin_agent_run(
        runtime,
        agent_name=agent_name,
        node_name=node_name,
        attempt_number=1,
        current_task="Checking authorized review sources and embedded Schema.org reviews",
        progress_percent=62,
        input_summary={"product_ids_count": len(state.get("product_ids") or [])},
        update_execution_node=False,
    )

    usages = []
    evidence_refs: list[dict[str, Any]] = []

    try:
        product_ids = list(state.get("product_ids") or [])
        review_data = await retrieve_review_observations(ctx, product_ids=product_ids or None)

        observations = [
            ReviewObservationItem.model_validate(item)
            for item in (review_data.get("observations") or [])
        ]
        sentiment_breakdown: dict[str, int] = {
            "positive": 0,
            "neutral": 0,
            "negative": 0,
            "unknown": 0,
        }
        for obs in observations:
            sentiment_breakdown[obs.sentiment] = sentiment_breakdown.get(obs.sentiment, 0) + 1

        if not review_data.get("available"):
            output = ReviewIntelligenceOutput(
                availability_status="unavailable",
                unavailable_reason=review_data.get("unavailable_reason"),
                authorized_sources_checked=list(
                    review_data.get("authorized_sources_checked") or []
                ),
                review_count=0,
                average_rating=None,
                sentiment_breakdown={},
                positive_themes=[],
                negative_themes=[],
                repeated_complaints=[],
                feature_requests=[],
                satisfaction_summary=(
                    "Review data is unavailable: no authorized review source or customer "
                    "review observations were returned by configured connectors."
                ),
                observations=[],
                source_references=[],
            )
            await emit_event(
                runtime,
                run_id=run_id,
                agent_name=agent_name,
                event_type="warning",
                message=output.unavailable_reason or "Review data unavailable",
                details={"sources_checked": output.authorized_sources_checked},
            )
        else:
            has_text = any(bool(obs.review_text) for obs in observations)
            llm_analysis: ReviewLLMAnalysis | None = None
            if has_text:
                llm_out, usage = await invoke_structured_model(
                    runtime,
                    state,
                    schema=ReviewLLMAnalysis,
                    system_prompt=REVIEWS_SYSTEM_PROMPT,
                    user_prompt=json.dumps(
                        {
                            "objective": state.get("objective"),
                            "review_observations": [o.model_dump() for o in observations[:30]],
                            "average_rating": review_data.get("average_rating"),
                        },
                        ensure_ascii=False,
                    ),
                    node_name=node_name,
                    agent_name=agent_name,
                    run_id=run_id,
                )
                usages.append(usage)
                llm_analysis = llm_out

            output = ReviewIntelligenceOutput(
                availability_status=review_data.get("availability_status", "available"),
                unavailable_reason=review_data.get("unavailable_reason"),
                authorized_sources_checked=list(
                    review_data.get("authorized_sources_checked") or []
                ),
                review_count=len(observations),
                average_rating=review_data.get("average_rating"),
                sentiment_breakdown=sentiment_breakdown,
                positive_themes=llm_analysis.positive_themes if llm_analysis else [],
                negative_themes=llm_analysis.negative_themes if llm_analysis else [],
                repeated_complaints=llm_analysis.repeated_complaints if llm_analysis else [],
                feature_requests=llm_analysis.feature_requests if llm_analysis else [],
                satisfaction_summary=(
                    llm_analysis.satisfaction_summary
                    if llm_analysis
                    else (
                        f"Collected {len(observations)} aggregate rating observation(s) with "
                        f"average rating {review_data.get('average_rating')} "
                        "(no free-text reviews published)."
                    )
                ),
                observations=observations,
                source_references=list(review_data.get("source_references") or []),
            )

            for obs in observations:
                evidence_refs.append(
                    {
                        "product_id": obs.product_id,
                        "source_key": obs.source_key,
                        "source_url": obs.source_url,
                        "entity_type": "review",
                        "evidence_summary": f"Review/rating observation for {obs.product_title}",
                    }
                )
            await save_evidence_references(ctx, evidence_refs)

        payload = output.model_dump()
        async with ctx.session_factory() as session:
            repo = ResearchExecutionRepository(session)
            execution = await repo.get_by_id(ctx.execution_id)
            if execution is not None:
                execution.review_availability_status = output.availability_status
                execution.review_summary_payload = payload
                await session.commit()

        await finish_agent_run(
            runtime,
            run_id=run_id,
            started_mono=started_mono,
            agent_name=agent_name,
            node_name=node_name,
            status=AgentRunStatus.COMPLETED,
            progress_percent=66,
            usages=usages,
            output_summary={
                "availability_status": output.availability_status,
                "review_count": output.review_count,
                "average_rating": output.average_rating,
            },
            current_task=(
                f"Reviews: {output.availability_status} ({output.review_count} observation(s))"
            ),
        )

        prompt_tokens = sum(u.prompt_tokens for u in usages)
        completion_tokens = sum(u.completion_tokens for u in usages)
        total_tokens = sum(u.total_tokens for u in usages)
        cost_records = [
            str(u.estimated_cost_usd) for u in usages if u.estimated_cost_usd is not None
        ]

        return {
            "iterations_used": 1,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total_tokens,
            "cost_records": cost_records,
            "evidence_refs": evidence_refs,
            "node_statuses": {node_name: AgentRunStatus.COMPLETED.value},
            "review_intelligence": payload,
            "review_availability_status": output.availability_status,
            "agent_events": [
                {
                    "agent_name": agent_name,
                    "event_type": "completed",
                    "message": f"Review intelligence status: {output.availability_status}",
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
            progress_percent=62,
            usages=usages,
            error_message=str(exc),
        )
        raise
