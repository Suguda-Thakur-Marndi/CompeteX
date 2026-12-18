"""Agent 3 — Product Intelligence: attribute comparison & Phase 8 cross-source entity matching."""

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


async def run_product_intelligence_agent(
    state: dict[str, Any], runtime: AutonomousAgentRuntime
) -> dict[str, Any]:
    """Compare collected product specifications & flag uncertain matches via Phase 8 resolver."""
    agent_key = "product_intelligence"

    async def _run(_run_id: UUID) -> dict[str, Any]:
        products = await runtime.invoke_tool(
            agent_key,
            "read_product_observations",
            country_codes=state.get("target_countries"),
            limit=30,
        )
        matches = await runtime.invoke_tool(
            agent_key,
            "evaluate_cross_source_matches",
            product_ids=[p["product_id"] for p in products],
            max_pairs=40,
        )

        findings: list[dict[str, Any]] = []
        ev_links: list[dict[str, Any]] = []

        for idx, prod in enumerate(products[:20]):
            specs = dict(prod.get("specifications") or {})
            f_ref = f"prod-obs-{idx}"
            findings.append(
                build_finding_dict(
                    execution_id=str(runtime.tool_ctx.execution_id),
                    finding_ref=f_ref,
                    agent_name="Product Intelligence Agent",
                    finding_category=FindingCategory.PRODUCT.value,
                    classification=EvidenceClassification.OBSERVED_FACT.value,
                    title=f"Product specification snapshot: {prod['title'][:120]}",
                    claim_text=(
                        f"{prod['title']} (brand={prod.get('brand') or 'unknown'}, "
                        f"gtin={prod.get('gtin') or 'missing'}, "
                        f"specs={len(specs)}, variants={prod.get('variants_count', 0)}, "
                        f"availability={prod.get('availability') or 'unknown'})."
                    ),
                    structured_payload={
                        "product_id": prod["product_id"],
                        "brand": prod.get("brand"),
                        "sku": prod.get("sku"),
                        "gtin": prod.get("gtin"),
                        "specifications_count": len(specs),
                        "variants_count": prod.get("variants_count", 0),
                    },
                    market_code=prod.get("country_code"),
                    confidence_score=0.90 if prod.get("gtin") or specs else 0.72,
                    freshness_status="fresh",
                    canonical_key=f"product:{prod['product_id']}",
                )
            )
            ev_links.append(
                build_evidence_link_dict(
                    finding_ref=f_ref,
                    source_type="product_observation",
                    connector_key=prod.get("source_key"),
                    source_url=prod.get("product_url") or prod.get("source_url"),
                    product_id=prod["product_id"],
                    competitor_id=prod.get("competitor_id"),
                    market_code=prod.get("country_code"),
                    observed_at=prod.get("collected_at"),
                )
            )

        uncertain_matches = [m for m in matches if m.get("needs_human_review")]
        for m_idx, match in enumerate(matches[:15]):
            f_ref = f"prod-match-{m_idx}"
            is_uncertain = bool(match.get("needs_human_review"))
            match_label = "Uncertain match (flagged review)" if is_uncertain else "Verified match"
            findings.append(
                build_finding_dict(
                    execution_id=str(runtime.tool_ctx.execution_id),
                    finding_ref=f_ref,
                    agent_name="Product Intelligence Agent",
                    finding_category=FindingCategory.PRODUCT.value,
                    classification=EvidenceClassification.CALCULATED_RESULT.value,
                    title=(
                        f"{match_label}: "
                        f"{match['primary_title'][:60]} vs {match['candidate_title'][:60]}"
                    ),
                    claim_text=(
                        f"Entity resolution classified pair as {match['classification']} "
                        f"(confidence={match['confidence_score']}, "
                        f"identifiers={match['matched_identifiers']}, "
                        f"conflicts={match['conflicts']})."
                    ),
                    structured_payload=match,
                    confidence_score=float(match["confidence_score"]),
                    qa_status="needs_review" if is_uncertain else "verified",
                    qa_notes="Flagged POSSIBLE_MATCH for human review." if is_uncertain else None,
                    canonical_key=(
                        f"match:{match['primary_product_id']}:{match['candidate_product_id']}"
                    ),
                )
            )
            ev_links.append(
                build_evidence_link_dict(
                    finding_ref=f_ref,
                    source_type="entity_resolution",
                    product_id=match["primary_product_id"],
                    evidence_excerpt=f"Matched identifiers: {match['matched_identifiers']}",
                    lineage_metadata={"candidate_product_id": match["candidate_product_id"]},
                )
            )

        await runtime.budget_tracker.reserve_evidence_capacity(len(ev_links))
        return {
            "product_output": {
                "products_count": len(products),
                "products": products[:20],
                "matches": matches,
                "uncertain_matches_count": len(uncertain_matches),
            },
            "findings": findings,
            "evidence_links": ev_links,
            "_output_summary": {
                "products_analyzed": len(products),
                "matches_evaluated": len(matches),
                "uncertain_matches_flagged": len(uncertain_matches),
            },
        }

    return await run_tracked_agent(
        runtime,
        state,
        agent_key=agent_key,
        current_task="Analyzing product attributes and running cross-source entity resolution",
        coro_fn=_run,
    )
