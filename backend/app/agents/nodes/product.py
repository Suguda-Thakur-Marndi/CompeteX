"""Product Intelligence Agent node."""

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
from app.agents.prompts.product import PRODUCT_SYSTEM_PROMPT
from app.agents.schemas.product import (
    ExtractedProductSummary,
    ProductIntelligenceLLMOutput,
)
from app.agents.state import ResearchState
from app.agents.tools.collection_tools import create_and_run_collection_job
from app.agents.tools.market_tools import save_evidence_references
from app.agents.tools.product_tools import read_product_observations
from app.models.agent_research import AgentRunStatus


async def run_product_node(state: ResearchState, runtime: AgentRuntime) -> dict[str, Any]:
    """Execute planned product collection tasks and synthesize normalized catalog records."""
    ctx = runtime.tool_ctx
    agent_name = "Product Intelligence Agent"
    node_name = "product"
    await enforce_execution_guards(runtime, state)

    retry_tasks = list(state.get("retry_tasks") or [])
    retry_count = int(state.get("retry_count") or 0)
    is_retry = bool(retry_tasks)
    attempt_num = retry_count + 1 if is_retry else 1

    if is_retry:
        tasks_to_run = retry_tasks
    else:
        plan = state.get("research_plan") or {}
        planned_tasks = list(plan.get("planned_tasks") or [])
        tasks_to_run = [t for t in planned_tasks if t.get("purpose") == "product_extraction"]

    run_id, started_mono = await begin_agent_run(
        runtime,
        agent_name=agent_name,
        node_name=node_name,
        attempt_number=attempt_num,
        current_task=(
            f"Executing {len(tasks_to_run)} product extraction task(s)"
            + (" (QA retry)" if is_retry else "")
        ),
        progress_percent=45,
        input_summary={"tasks_count": len(tasks_to_run), "is_retry": is_retry},
    )

    max_tasks = int(state.get("max_collection_tasks") or 6)
    tasks_used_before = int(state.get("collection_tasks_used") or 0)
    tasks_delta = 0
    job_ids: list[str] = []
    product_ids: list[str] = list(state.get("product_ids") or [])
    evidence_refs: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    usages = []

    try:
        for idx, task in enumerate(tasks_to_run):
            if tasks_used_before + tasks_delta >= max_tasks:
                await emit_event(
                    runtime,
                    run_id=run_id,
                    agent_name=agent_name,
                    event_type="warning",
                    message="Reached max_collection_tasks budget during product extraction",
                )
                break

            tasks_delta += 1
            try:
                job_res = await create_and_run_collection_job(
                    ctx,
                    source_key=task["source_key"],
                    country_code=task["country_code"],
                    collection_method=task.get("collection_method", "api"),
                    query=task.get("query"),
                    target_url=task.get("target_url"),
                    max_items=int(task.get("max_items") or 8),
                    idempotency_key=f"res-{ctx.execution_id}-prod-a{attempt_num}-{idx}",
                )
                if job_res.get("job_id"):
                    job_ids.append(job_res["job_id"])
                for pid in job_res.get("product_ids") or []:
                    if pid not in product_ids:
                        product_ids.append(pid)
                for ev in job_res.get("evidence_records") or []:
                    evidence_refs.append(
                        {
                            "collection_job_id": job_res.get("job_id"),
                            "raw_evidence_id": ev.get("raw_evidence_id"),
                            "source_key": job_res.get("source_key"),
                            "source_url": ev.get("source_url"),
                            "entity_type": "product_collection",
                            "evidence_summary": f"Product capture from {job_res.get('source_key')}",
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
                        "error_code": "PRODUCT_COLLECTION_FAILED",
                        "message": str(exc),
                    }
                )
                await emit_event(
                    runtime,
                    run_id=run_id,
                    agent_name=agent_name,
                    event_type="warning",
                    message=f"Product collection failed for {task['source_key']}: {exc}",
                )

        raw_products = await read_product_observations(
            ctx,
            product_ids=product_ids or None,
            country_codes=list(state.get("target_countries") or []) or None,
            limit=30,
        )
        summaries = [
            ExtractedProductSummary(
                product_id=p["product_id"],
                external_id=p["external_id"],
                title=p["title"],
                brand=p.get("brand"),
                model_number=p.get("model_number"),
                sku=p.get("sku"),
                gtin=p.get("gtin"),
                category=p.get("category"),
                country_code=p.get("country_code"),
                competitor_name=p.get("competitor_name"),
                product_url=p["product_url"],
                source_url=p["source_url"],
                source_key=p.get("source_key"),
                image_urls=p.get("image_urls") or [],
                variants_count=int(p.get("variants_count") or 0),
                specifications=p.get("specifications") or {},
                availability=p.get("availability"),
                collected_at=p["collected_at"],
                data_quality_status=p["data_quality_status"],
                qa_status="needs_review",
            )
            for p in raw_products
        ]

        for p in summaries:
            if p.product_id not in product_ids:
                product_ids.append(p.product_id)
            evidence_refs.append(
                {
                    "product_id": p.product_id,
                    "source_key": p.source_key,
                    "source_url": p.source_url,
                    "entity_type": "product",
                    "entity_id": p.product_id,
                    "evidence_summary": f"Normalized product '{p.title}'",
                    "captured_at": p.collected_at,
                }
            )
        await save_evidence_references(ctx, evidence_refs)

        llm_summary: dict[str, Any] = {
            "summary": "No normalized product records were collected for the target query.",
            "key_specifications_found": [],
            "identifier_coverage_notes": "No product records available to inspect identifiers.",
            "product_highlights": [],
        }
        if summaries:
            llm_out, usage = await invoke_structured_model(
                runtime,
                state,
                schema=ProductIntelligenceLLMOutput,
                system_prompt=PRODUCT_SYSTEM_PROMPT,
                user_prompt=json.dumps(
                    {
                        "objective": state.get("objective"),
                        "collected_products": [s.model_dump() for s in summaries[:20]],
                    },
                    ensure_ascii=False,
                ),
                node_name=node_name,
                agent_name=agent_name,
                run_id=run_id,
            )
            usages.append(usage)
            llm_summary = llm_out.model_dump()

        run_status = (
            AgentRunStatus.PARTIALLY_COMPLETED
            if errors and summaries
            else (AgentRunStatus.COMPLETED if not errors else AgentRunStatus.PARTIALLY_COMPLETED)
        )
        await finish_agent_run(
            runtime,
            run_id=run_id,
            started_mono=started_mono,
            agent_name=agent_name,
            node_name=node_name,
            status=run_status,
            progress_percent=52,
            usages=usages,
            output_summary={
                "products_count": len(summaries),
                "jobs_run": len(job_ids),
                "errors_count": len(errors),
            },
            current_task=f"Extracted {len(summaries)} normalized product record(s)",
        )

        prompt_tokens = sum(u.prompt_tokens for u in usages)
        completion_tokens = sum(u.completion_tokens for u in usages)
        total_tokens = sum(u.total_tokens for u in usages)
        cost_records = [
            str(u.estimated_cost_usd) for u in usages if u.estimated_cost_usd is not None
        ]

        return {
            "current_node": node_name,
            "progress_percent": 52,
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
            "retry_tasks": [],
            "node_statuses": {node_name: run_status.value},
            "product_summaries": [s.model_dump() for s in summaries],
            "product_llm_summary": llm_summary,
            "agent_events": [
                {
                    "agent_name": agent_name,
                    "event_type": "completed",
                    "message": f"Processed {len(summaries)} product record(s)",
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
            progress_percent=45,
            usages=usages,
            error_message=str(exc),
        )
        raise
