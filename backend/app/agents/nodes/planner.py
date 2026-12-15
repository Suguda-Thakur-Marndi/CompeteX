"""Research Planner Agent node."""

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
from app.agents.prompts.planner import PLANNER_SYSTEM_PROMPT
from app.agents.schemas.research_plan import (
    PlannedCollectionTask,
    PlannerLLMResponse,
    ResearchPlan,
)
from app.agents.state import ResearchState
from app.agents.tools.market_tools import save_research_plan
from app.agents.tools.source_tools import check_market_configuration, list_available_sources
from app.models.agent_research import AgentRunStatus


async def run_planner_node(state: ResearchState, runtime: AgentRuntime) -> dict[str, Any]:
    """Interpret the research objective and build a validated, bounded ResearchPlan."""
    ctx = runtime.tool_ctx
    agent_name = "Research Planner Agent"
    node_name = "planner"
    await enforce_execution_guards(runtime, state)

    run_id, started_mono = await begin_agent_run(
        runtime,
        agent_name=agent_name,
        node_name=node_name,
        attempt_number=1,
        current_task="Inspecting authorized connectors, target markets, and planning tasks",
        progress_percent=10,
        input_summary={
            "objective": state.get("objective"),
            "category": state.get("category"),
            "brand_or_product": state.get("brand_or_product"),
            "target_countries": state.get("target_countries"),
            "research_depth": state.get("research_depth"),
        },
    )

    try:
        available_sources = await list_available_sources(ctx)
        requested_countries = list(state.get("target_countries") or ["US"])
        market_config = await check_market_configuration(ctx, requested_countries)

        await emit_event(
            runtime,
            run_id=run_id,
            agent_name=agent_name,
            event_type="tool_result",
            message=(
                f"Checked {len(available_sources)} active source(s) and "
                f"{len(market_config['configured_markets'])} configured market(s)"
            ),
            details={
                "sources": [s["source_key"] for s in available_sources],
                "unsupported_countries": market_config["unsupported_countries"],
            },
        )

        user_prompt = json.dumps(
            {
                "research_objective": state.get("objective"),
                "category": state.get("category"),
                "brand_or_product": state.get("brand_or_product"),
                "requested_countries": requested_countries,
                "research_depth": state.get("research_depth", "standard"),
                "target_urls": state.get("target_urls") or [],
                "max_collection_tasks": int(state.get("max_collection_tasks") or 6),
                "available_sources": available_sources,
                "configured_markets": market_config["configured_markets"],
                "unsupported_countries": market_config["unsupported_countries"],
            },
            ensure_ascii=False,
        )

        proposal, usage = await invoke_structured_model(
            runtime,
            state,
            schema=PlannerLLMResponse,
            system_prompt=PLANNER_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            node_name=node_name,
            agent_name=agent_name,
            run_id=run_id,
        )

        plan = _build_validated_plan(
            state=state,
            proposal=proposal,
            available_sources=available_sources,
            market_config=market_config,
        )
        await save_research_plan(ctx, plan)

        await finish_agent_run(
            runtime,
            run_id=run_id,
            started_mono=started_mono,
            agent_name=agent_name,
            node_name=node_name,
            status=AgentRunStatus.COMPLETED,
            progress_percent=15,
            usages=[usage],
            output_summary={
                "selected_sources": plan.selected_sources,
                "estimated_tasks_count": plan.estimated_tasks_count,
                "unsupported_requests": plan.unsupported_requests,
            },
            current_task=f"Planned {plan.estimated_tasks_count} bounded collection task(s)",
        )

        return {
            "current_node": node_name,
            "progress_percent": 15,
            "iterations_used": 1,
            "prompt_tokens": usage.prompt_tokens,
            "completion_tokens": usage.completion_tokens,
            "total_tokens": usage.total_tokens,
            "cost_records": (
                [str(usage.estimated_cost_usd)] if usage.estimated_cost_usd is not None else []
            ),
            "node_statuses": {node_name: AgentRunStatus.COMPLETED.value},
            "available_sources": available_sources,
            "market_config": market_config,
            "research_plan": plan.model_dump(),
            "agent_events": [
                {
                    "agent_name": agent_name,
                    "event_type": "completed",
                    "message": (
                        f"Planned {plan.estimated_tasks_count} collection tasks "
                        f"across {plan.target_countries}"
                    ),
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
            progress_percent=10,
            error_message=str(exc),
        )
        raise


def _build_validated_plan(
    *,
    state: ResearchState,
    proposal: PlannerLLMResponse,
    available_sources: list[dict[str, Any]],
    market_config: dict[str, Any],
) -> ResearchPlan:
    """Validate LLM planning output strictly against active connectors and markets."""
    configured_countries = [m["country_code"] for m in market_config.get("configured_markets", [])]
    unsupported_requests = list(proposal.unsupported_requests)
    for bad_country in market_config.get("unsupported_countries", []):
        msg = f"Country '{bad_country}' is not configured in active markets"
        if msg not in unsupported_requests:
            unsupported_requests.append(msg)

    source_by_key = {src["source_key"]: src for src in available_sources}
    max_tasks = max(1, int(state.get("max_collection_tasks") or 6))
    items_per_task = max(1, min(25, int(state.get("items_per_task") or 8)))
    target_urls = [u for u in (state.get("target_urls") or []) if isinstance(u, str) and u.strip()]

    queries: list[str] = []
    for raw_q in [
        state.get("brand_or_product"),
        state.get("category"),
        *proposal.search_queries,
    ]:
        if isinstance(raw_q, str) and raw_q.strip():
            cleaned = raw_q.strip()[:120]
            if cleaned.lower() not in {q.lower() for q in queries}:
                queries.append(cleaned)

    planned_tasks: list[PlannedCollectionTask] = []
    selected_sources: list[str] = []

    off_src = source_by_key.get("open_food_facts")
    if off_src is not None and configured_countries:
        off_countries = [
            c for c in configured_countries if c in off_src.get("supported_countries", [])
        ]
        unsupported_off = [
            c for c in configured_countries if c not in off_src.get("supported_countries", [])
        ]
        for c in unsupported_off:
            msg = f"Connector 'open_food_facts' does not support country '{c}'"
            if msg not in unsupported_requests:
                unsupported_requests.append(msg)

        if off_countries:
            selected_sources.append("open_food_facts")
            search_terms = queries[:2] if queries else [""]
            for idx, country in enumerate(off_countries):
                if len(planned_tasks) >= max_tasks:
                    break
                query_text = search_terms[0] if search_terms else None
                planned_tasks.append(
                    PlannedCollectionTask(
                        source_key="open_food_facts",
                        country_code=country,
                        collection_method="api",
                        query=query_text or None,
                        target_url=None,
                        max_items=items_per_task,
                        purpose="discovery" if idx == 0 else "product_extraction",
                        rationale=(
                            f"Query Open Food Facts / Open Prices for "
                            f"'{query_text or 'latest market prices'}' in {country}"
                        ),
                    )
                )
            if len(search_terms) > 1 and len(planned_tasks) < max_tasks:
                planned_tasks.append(
                    PlannedCollectionTask(
                        source_key="open_food_facts",
                        country_code=off_countries[0],
                        collection_method="api",
                        query=search_terms[1],
                        target_url=None,
                        max_items=items_per_task,
                        purpose="product_extraction",
                        rationale=f"Secondary keyword collection for '{search_terms[1]}'",
                    )
                )

    jsonld_src = source_by_key.get("permitted_jsonld")
    feed_src = source_by_key.get("merchant_product_feed")
    shopify_src = source_by_key.get("shopify_public_catalog")
    if target_urls and configured_countries and any((jsonld_src, feed_src, shopify_src)):
        default_country = configured_countries[0]
        for url in target_urls:
            if len(planned_tasks) >= max_tasks:
                break
            lowered_url = url.strip().lower()
            chosen_key = "permitted_jsonld"
            chosen_src = jsonld_src
            chosen_rationale = f"Extract Schema.org JSON-LD metadata from permitted URL {url}"
            if feed_src is not None and (
                lowered_url.endswith((".xml", ".rss", ".atom"))
                or "datafeed" in lowered_url
                or "/feed" in lowered_url
            ):
                chosen_key = "merchant_product_feed"
                chosen_src = feed_src
                chosen_rationale = f"Ingest merchant product feed from {url}"
            elif shopify_src is not None and "products.json" in lowered_url:
                chosen_key = "shopify_public_catalog"
                chosen_src = shopify_src
                chosen_rationale = f"Ingest public Shopify catalog JSON from {url}"

            if chosen_src is None:
                continue
            if chosen_key not in selected_sources:
                selected_sources.append(chosen_key)
            method = (
                "http"
                if "http" in chosen_src.get("supported_methods", [])
                else ("api" if "api" in chosen_src.get("supported_methods", []) else "browser")
            )
            planned_tasks.append(
                PlannedCollectionTask(
                    source_key=chosen_key,
                    country_code=default_country,
                    collection_method=method,
                    query=None,
                    target_url=url,
                    max_items=items_per_task,
                    purpose="product_extraction",
                    rationale=chosen_rationale,
                )
            )
    elif target_urls and not any((jsonld_src, feed_src, shopify_src)):
        unsupported_requests.append(
            "Target URLs supplied, but 'permitted_jsonld' connector is not active"
        )

    has_review_source = any(src.get("supports_reviews") for src in available_sources)
    if not has_review_source:
        review_note = (
            "No dedicated review connector is configured; only embedded Schema.org "
            "reviews from permitted JSON-LD pages can be analyzed."
        )
        if review_note not in unsupported_requests:
            unsupported_requests.append(review_note)

    required_data_types = list(proposal.required_data_types) or [
        "competitors",
        "products",
        "pricing",
        "reviews",
    ]

    return ResearchPlan(
        interpreted_objective=proposal.interpreted_objective,
        product_category=proposal.product_category or state.get("category"),
        target_brand_or_product=proposal.target_brand_or_product or state.get("brand_or_product"),
        target_countries=configured_countries,
        research_depth=str(state.get("research_depth") or "standard"),  # type: ignore[arg-type]
        required_data_types=required_data_types,
        selected_sources=selected_sources,
        planned_tasks=planned_tasks[:max_tasks],
        unsupported_requests=unsupported_requests,
        estimated_tasks_count=len(planned_tasks[:max_tasks]),
        planning_notes=proposal.planning_notes,
    )
