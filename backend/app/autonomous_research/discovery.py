"""Agent 2 — Competitor Discovery: Phase 8 permitted connectors & verified competitor records."""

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


async def run_discovery_agent(
    state: dict[str, Any], runtime: AutonomousAgentRuntime
) -> dict[str, Any]:
    """Discover competitors strictly via permitted Phase 8 connectors and observed records."""
    agent_key = "competitor_discovery"

    async def _run(_run_id: UUID) -> dict[str, Any]:
        permitted = await runtime.invoke_tool(agent_key, "list_permitted_org_connectors")
        collection_notes: list[dict[str, Any]] = []

        if state.get("allow_live_collection") and permitted:
            target_countries = [
                str(c).strip().upper() for c in (state.get("target_countries") or ["US"])
            ]
            target_urls = list(state.get("target_urls") or [])
            for idx, conn in enumerate(permitted[:2]):
                target_url = target_urls[idx] if idx < len(target_urls) else None
                res = await runtime.invoke_tool(
                    agent_key,
                    "run_governed_collection",
                    source_key=conn["connector_key"],
                    country_code=target_countries[0] if target_countries else "US",
                    collection_method="api",
                    query=state.get("brand_or_product") or state.get("category"),
                    target_url=target_url,
                    max_items=6,
                    idempotency_key=f"p10-{runtime.tool_ctx.execution_id}-disc-{idx}",
                )
                collection_notes.append(res)

        observed = await runtime.invoke_tool(agent_key, "read_observed_competitor_evidence")
        deduped: dict[str, dict[str, Any]] = {}
        for comp in observed:
            key = str(comp["name"]).strip().lower()
            if key and key not in deduped:
                deduped[key] = comp

        findings: list[dict[str, Any]] = []
        ev_links: list[dict[str, Any]] = []

        for idx, comp in enumerate(list(deduped.values())[:25]):
            f_ref = f"disc-comp-{idx}"
            urls = list(comp.get("evidence_urls") or [])
            primary_url = urls[0] if urls else comp.get("website_url")
            findings.append(
                build_finding_dict(
                    execution_id=str(runtime.tool_ctx.execution_id),
                    finding_ref=f_ref,
                    agent_name="Competitor Discovery Agent",
                    finding_category=FindingCategory.COMPETITOR.value,
                    classification=EvidenceClassification.OBSERVED_FACT.value,
                    title=f"Observed competitor: {comp['name']}",
                    claim_text=(
                        f"{comp['name']} ({comp.get('competitor_type', 'store')}) observed across "
                        f"{comp.get('product_count', 0)} product(s) in "
                        f"{comp.get('country_codes') or ['configured']}."
                    ),
                    structured_payload=comp,
                    market_code=(comp["country_codes"][0] if comp.get("country_codes") else None),
                    confidence_score=0.88 if primary_url or comp.get("competitor_id") else 0.55,
                    freshness_status="fresh",
                    canonical_key=f"competitor:{comp.get('competitor_id') or comp['name']}",
                )
            )
            ev_links.append(
                build_evidence_link_dict(
                    finding_ref=f_ref,
                    source_type="competitor_discovery",
                    connector_key=comp.get("source_key"),
                    source_url=primary_url,
                    competitor_id=comp.get("competitor_id"),
                    evidence_excerpt=f"Discovered competitor {comp['name']}",
                )
            )

        if not deduped:
            f_ref = "disc-none"
            findings.append(
                build_finding_dict(
                    execution_id=str(runtime.tool_ctx.execution_id),
                    finding_ref=f_ref,
                    agent_name="Competitor Discovery Agent",
                    finding_category=FindingCategory.COMPETITOR.value,
                    classification=EvidenceClassification.ASSUMPTION.value,
                    title="No observed competitors available in current tenant scope",
                    claim_text=(
                        "Zero competitor brands or stores were observed from permitted connectors "
                        "or stored catalog records; no competitor identities fabricated."
                    ),
                    confidence_score=0.75,
                    qa_status="incomplete",
                )
            )
            ev_links.append(
                build_evidence_link_dict(
                    finding_ref=f_ref,
                    source_type="discovery_unavailable",
                    source_url="internal://autonomous-research/discovery/empty",
                    evidence_excerpt="Permitted connectors count: " + str(len(permitted)),
                )
            )

        await runtime.budget_tracker.reserve_evidence_capacity(len(ev_links))
        return {
            "discovery_output": {
                "competitors": list(deduped.values()),
                "permitted_connectors": [c["connector_key"] for c in permitted],
                "collection_runs": collection_notes,
            },
            "findings": findings,
            "evidence_links": ev_links,
            "_output_summary": {
                "competitors_discovered": len(deduped),
                "permitted_connectors": len(permitted),
            },
        }

    return await run_tracked_agent(
        runtime,
        state,
        agent_key=agent_key,
        current_task="Discovering authorized competitors via permitted Phase 8 connectors",
        coro_fn=_run,
    )
