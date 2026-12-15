"""Competitor Discovery Agent node."""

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
from app.agents.prompts.discovery import DISCOVERY_SYSTEM_PROMPT
from app.agents.schemas.competitor import (
    CompetitorCandidate,
    CompetitorDiscoveryLLMOutput,
)
from app.agents.state import ResearchState
from app.agents.tools.collection_tools import create_and_run_collection_job
from app.agents.tools.market_tools import (
    save_discovered_competitors,
    save_evidence_references,
)
from app.agents.tools.product_tools import read_observed_competitor_evidence
from app.models.agent_research import AgentRunStatus


async def run_discovery_node(state: ResearchState, runtime: AgentRuntime) -> dict[str, Any]:
    """Execute planned discovery jobs and extract deduplicated, evidence-backed competitors."""
    ctx = runtime.tool_ctx
    agent_name = "Competitor Discovery Agent"
    node_name = "discovery"
    await enforce_execution_guards(runtime, state)

    plan = state.get("research_plan") or {}
    planned_tasks = list(plan.get("planned_tasks") or [])
    discovery_tasks = [t for t in planned_tasks if t.get("purpose") == "discovery"]
    if not discovery_tasks and planned_tasks:
        discovery_tasks = planned_tasks[:1]

    run_id, started_mono = await begin_agent_run(
        runtime,
        agent_name=agent_name,
        node_name=node_name,
        attempt_number=1,
        current_task=f"Running {len(discovery_tasks)} discovery collection task(s)",
        progress_percent=25,
        input_summary={"discovery_tasks_count": len(discovery_tasks)},
    )

    max_tasks = int(state.get("max_collection_tasks") or 6)
    tasks_used_before = int(state.get("collection_tasks_used") or 0)
    tasks_delta = 0
    job_ids: list[str] = []
    product_ids: list[str] = []
    evidence_refs: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    usages = []

    try:
        for idx, task in enumerate(discovery_tasks):
            if tasks_used_before + tasks_delta >= max_tasks:
                await emit_event(
                    runtime,
                    run_id=run_id,
                    agent_name=agent_name,
                    event_type="warning",
                    message="Reached max_collection_tasks budget during competitor discovery",
                )
                break

            tasks_delta += 1
            await emit_event(
                runtime,
                run_id=run_id,
                agent_name=agent_name,
                event_type="tool_call",
                message=(
                    f"Collecting via {task['source_key']} ({task['country_code']}) "
                    f"query={task.get('query') or task.get('target_url') or 'feed'}"
                ),
            )
            try:
                job_res = await create_and_run_collection_job(
                    ctx,
                    source_key=task["source_key"],
                    country_code=task["country_code"],
                    collection_method=task.get("collection_method", "api"),
                    query=task.get("query"),
                    target_url=task.get("target_url"),
                    max_items=int(task.get("max_items") or 8),
                    idempotency_key=f"res-{ctx.execution_id}-disc-{idx}",
                )
                if job_res.get("job_id"):
                    job_ids.append(job_res["job_id"])
                product_ids.extend(job_res.get("product_ids") or [])
                for ev in job_res.get("evidence_records") or []:
                    evidence_refs.append(
                        {
                            "collection_job_id": job_res.get("job_id"),
                            "raw_evidence_id": ev.get("raw_evidence_id"),
                            "source_key": job_res.get("source_key"),
                            "source_url": ev.get("source_url"),
                            "entity_type": "discovery",
                            "evidence_summary": (
                                f"Discovery capture from {job_res.get('source_key')}"
                            ),
                            "captured_at": ev.get("captured_at"),
                        }
                    )
                for err in job_res.get("errors") or []:
                    errors.append(
                        {
                            "node": node_name,
                            "source_key": task["source_key"],
                            "error_code": err.get("error_code"),
                            "message": err.get("message"),
                        }
                    )
            except Exception as exc:
                errors.append(
                    {
                        "node": node_name,
                        "source_key": task["source_key"],
                        "error_code": "DISCOVERY_COLLECTION_FAILED",
                        "message": str(exc),
                    }
                )
                await emit_event(
                    runtime,
                    run_id=run_id,
                    agent_name=agent_name,
                    event_type="warning",
                    message=f"Discovery collection failed for {task['source_key']}: {exc}",
                )

        observed_candidates = await read_observed_competitor_evidence(
            ctx,
            product_ids=product_ids or None,
        )
        observed_by_name = {
            item["name"].strip().lower(): item
            for item in observed_candidates
            if item.get("evidence_urls")
        }

        validated_competitors: list[CompetitorCandidate] = []
        if observed_candidates:
            llm_out, usage = await invoke_structured_model(
                runtime,
                state,
                schema=CompetitorDiscoveryLLMOutput,
                system_prompt=DISCOVERY_SYSTEM_PROMPT,
                user_prompt=json.dumps(
                    {
                        "research_objective": state.get("objective"),
                        "category": state.get("category"),
                        "observed_candidates": observed_candidates[:25],
                    },
                    ensure_ascii=False,
                ),
                node_name=node_name,
                agent_name=agent_name,
                run_id=run_id,
            )
            usages.append(usage)

            # Ground LLM output strictly in observed_by_name; reject any ungrounded name.
            seen_names: set[str] = set()
            for assessment in llm_out.assessments:
                if not assessment.include_as_competitor:
                    continue
                key = assessment.observed_name.strip().lower()
                obs = observed_by_name.get(key)
                if obs is None or key in seen_names:
                    continue
                seen_names.add(key)
                validated_competitors.append(
                    CompetitorCandidate(
                        name=obs["name"],
                        competitor_type=assessment.competitor_type,
                        domain=obs.get("domain"),
                        website_url=obs.get("website_url"),
                        country_codes=obs.get("country_codes") or [],
                        categories=assessment.categories or obs.get("categories") or [],
                        confidence_score=assessment.confidence_score,
                        evidence_urls=obs["evidence_urls"],
                        source_key=obs.get("source_key"),
                        discovery_rationale=assessment.discovery_rationale,
                        qa_status="needs_review",
                    )
                )

            # Preserve observed competitors missed by LLM deterministically if grounded
            for key, obs in observed_by_name.items():
                if key in seen_names or len(validated_competitors) >= 15:
                    continue
                seen_names.add(key)
                validated_competitors.append(
                    CompetitorCandidate(
                        name=obs["name"],
                        competitor_type=obs["competitor_type"],
                        domain=obs.get("domain"),
                        website_url=obs.get("website_url"),
                        country_codes=obs.get("country_codes") or [],
                        categories=obs.get("categories") or [],
                        confidence_score=0.65 if obs.get("domain") else 0.55,
                        evidence_urls=obs["evidence_urls"],
                        source_key=obs.get("source_key"),
                        discovery_rationale=(
                            f"Observed in {obs.get('product_count', 1)} collected record(s) "
                            f"from {obs.get('source_key') or 'source'}."
                        ),
                        qa_status="needs_review",
                    )
                )

        saved_ids = await save_discovered_competitors(
            ctx,
            validated_competitors,
            observed_map=observed_by_name,
        )
        for comp, comp_db_id in zip(validated_competitors, saved_ids, strict=False):
            for ev_url in comp.evidence_urls[:2]:
                evidence_refs.append(
                    {
                        "source_key": comp.source_key,
                        "source_url": ev_url,
                        "entity_type": "competitor",
                        "entity_id": comp_db_id,
                        "evidence_summary": f"Competitor '{comp.name}' ({comp.competitor_type})",
                    }
                )
        await save_evidence_references(ctx, evidence_refs)

        run_status = (
            AgentRunStatus.PARTIALLY_COMPLETED
            if errors and validated_competitors
            else (AgentRunStatus.COMPLETED if not errors else AgentRunStatus.PARTIALLY_COMPLETED)
        )
        await finish_agent_run(
            runtime,
            run_id=run_id,
            started_mono=started_mono,
            agent_name=agent_name,
            node_name=node_name,
            status=run_status,
            progress_percent=35,
            usages=usages,
            output_summary={
                "competitors_discovered": len(validated_competitors),
                "jobs_run": len(job_ids),
                "errors_count": len(errors),
            },
            current_task=f"Discovered {len(validated_competitors)} evidence-backed competitor(s)",
        )

        prompt_tokens = sum(u.prompt_tokens for u in usages)
        completion_tokens = sum(u.completion_tokens for u in usages)
        total_tokens = sum(u.total_tokens for u in usages)
        cost_records = [
            str(u.estimated_cost_usd) for u in usages if u.estimated_cost_usd is not None
        ]

        return {
            "current_node": node_name,
            "progress_percent": 35,
            "iterations_used": 1,
            "collection_tasks_used": tasks_delta,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total_tokens,
            "cost_records": cost_records,
            "collection_job_ids": job_ids,
            "product_ids": product_ids,
            "evidence_refs": evidence_refs,
            "errors": errors,
            "node_statuses": {node_name: run_status.value},
            "discovered_competitors": [c.model_dump() for c in validated_competitors],
            "observed_competitor_map": observed_by_name,
            "agent_events": [
                {
                    "agent_name": agent_name,
                    "event_type": "completed",
                    "message": (
                        f"Discovered {len(validated_competitors)} deduplicated competitor(s)"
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
            progress_percent=25,
            usages=usages,
            error_message=str(exc),
        )
        raise
