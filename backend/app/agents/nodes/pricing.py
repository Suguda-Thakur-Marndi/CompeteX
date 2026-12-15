"""Pricing Intelligence Agent node (runs in parallel with Review Intelligence)."""

from __future__ import annotations

import json
from typing import Any

from app.agents.nodes.base import (
    AgentRuntime,
    begin_agent_run,
    enforce_execution_guards,
    finish_agent_run,
    invoke_structured_model,
)
from app.agents.prompts.pricing import PRICING_SYSTEM_PROMPT
from app.agents.schemas.pricing import PricingIntelligenceLLMOutput
from app.agents.state import ResearchState
from app.agents.tools.market_tools import save_evidence_references
from app.agents.tools.pricing_tools import read_historical_prices
from app.models.agent_research import AgentRunStatus
from app.repositories.agent_research import ResearchExecutionRepository


async def run_pricing_node(state: ResearchState, runtime: AgentRuntime) -> dict[str, Any]:
    """Analyze historical and current price observations preserving original currencies."""
    ctx = runtime.tool_ctx
    agent_name = "Pricing Intelligence Agent"
    node_name = "pricing"
    await enforce_execution_guards(runtime, state)

    run_id, started_mono = await begin_agent_run(
        runtime,
        agent_name=agent_name,
        node_name=node_name,
        attempt_number=1,
        current_task="Reading historical price ledger and checking price anomalies",
        progress_percent=62,
        input_summary={"product_ids_count": len(state.get("product_ids") or [])},
        update_execution_node=False,
    )

    usages = []
    evidence_refs: list[dict[str, Any]] = []

    try:
        product_ids = list(state.get("product_ids") or [])
        pricing_data = await read_historical_prices(ctx, product_ids=product_ids or None)
        snapshots = list(pricing_data.get("snapshots") or [])
        anomalies = list(pricing_data.get("anomalies") or [])
        currencies = list(pricing_data.get("currencies_observed") or [])

        for snap in snapshots:
            evidence_refs.append(
                {
                    "product_id": snap.get("product_id"),
                    "price_observation_id": snap.get("price_observation_id"),
                    "source_url": snap.get("source_url"),
                    "entity_type": "price_observation",
                    "entity_id": snap.get("price_observation_id"),
                    "evidence_summary": (
                        f"{snap.get('latest_price')} {snap.get('currency_code')} "
                        f"for {snap.get('product_title')}"
                    ),
                    "captured_at": snap.get("observed_at"),
                }
            )
        await save_evidence_references(ctx, evidence_refs)

        summary_payload: dict[str, Any] = {
            "summary": "No price observations were available for the collected products.",
            "regional_pricing_observations": [],
            "price_change_notes": [],
            "currency_notes": "No currencies observed.",
            "snapshots_count": len(snapshots),
            "anomalies_count": len(anomalies),
            "currencies_observed": currencies,
        }

        if snapshots:
            llm_out, usage = await invoke_structured_model(
                runtime,
                state,
                schema=PricingIntelligenceLLMOutput,
                system_prompt=PRICING_SYSTEM_PROMPT,
                user_prompt=json.dumps(
                    {
                        "objective": state.get("objective"),
                        "pricing_snapshots": snapshots[:25],
                        "price_anomalies": anomalies[:15],
                        "currencies_observed": currencies,
                    },
                    ensure_ascii=False,
                ),
                node_name=node_name,
                agent_name=agent_name,
                run_id=run_id,
            )
            usages.append(usage)
            summary_payload = {
                **llm_out.model_dump(),
                "snapshots_count": len(snapshots),
                "anomalies_count": len(anomalies),
                "currencies_observed": currencies,
                "anomalies": anomalies,
                "snapshots": snapshots,
            }

        async with ctx.session_factory() as session:
            repo = ResearchExecutionRepository(session)
            execution = await repo.get_by_id(ctx.execution_id)
            if execution is not None:
                execution.pricing_summary_payload = summary_payload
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
                "snapshots_count": len(snapshots),
                "anomalies_count": len(anomalies),
                "currencies": currencies,
            },
            current_task=(
                f"Analyzed {len(snapshots)} price series across {len(currencies)} currenc(y/ies)"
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
            "pricing_snapshots": snapshots,
            "price_anomalies": anomalies,
            "currencies_observed": currencies,
            "pricing_summary": summary_payload,
            "agent_events": [
                {
                    "agent_name": agent_name,
                    "event_type": "completed",
                    "message": (
                        f"Evaluated {len(snapshots)} price snapshot(s) "
                        f"and {len(anomalies)} anomaly flag(s)"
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
            progress_percent=62,
            usages=usages,
            error_message=str(exc),
        )
        raise
