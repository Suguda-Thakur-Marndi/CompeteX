"""Controlled tools for persisting plans, competitors, matches, insights, and evidence."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from app.agents.schemas.competitor import CompetitorCandidate
from app.agents.schemas.insight import MarketInsightCandidate
from app.agents.schemas.product import ProductMatchAssessment
from app.agents.schemas.research_plan import ResearchPlan
from app.agents.tools.context import AgentToolContext
from app.repositories.agent_research import (
    ResearchExecutionRepository,
    ResearchResultsRepository,
    to_decimal_score,
)
from app.repositories.collection import resolve_market_by_country_code


async def save_research_plan(ctx: AgentToolContext, plan: ResearchPlan) -> None:
    """Persist validated ResearchPlan linked to the current ResearchExecution."""
    async with ctx.session_factory() as session:
        repo = ResearchExecutionRepository(session)
        await repo.upsert_plan(
            organization_id=ctx.organization_id,
            execution_id=ctx.execution_id,
            fields={
                "product_category": plan.product_category,
                "interpreted_objective": plan.interpreted_objective,
                "target_countries": list(plan.target_countries),
                "research_depth": plan.research_depth,
                "required_data_types": list(plan.required_data_types),
                "selected_sources": list(plan.selected_sources),
                "planned_tasks": [task.model_dump() for task in plan.planned_tasks],
                "unsupported_requests": list(plan.unsupported_requests),
                "estimated_tasks_count": plan.estimated_tasks_count,
                "plan_payload": plan.model_dump(),
            },
        )
        await session.commit()


async def save_discovered_competitors(
    ctx: AgentToolContext,
    competitors: list[CompetitorCandidate],
    *,
    observed_map: dict[str, dict[str, Any]],
) -> list[str]:
    """Persist QA-attributed discovered competitors and return created record IDs."""
    async with ctx.session_factory() as session:
        repo = ResearchResultsRepository(session)
        market_cache: dict[str, UUID | None] = {}
        payloads: list[dict[str, Any]] = []

        for comp in competitors:
            obs = observed_map.get(comp.name.strip().lower(), {})
            market_id: UUID | None = None
            raw_market_id = obs.get("market_id")
            if raw_market_id:
                market_id = UUID(str(raw_market_id))
            elif comp.country_codes:
                code = comp.country_codes[0]
                if code not in market_cache:
                    mkt = await resolve_market_by_country_code(session, code)
                    market_cache[code] = mkt.id if mkt else None
                market_id = market_cache[code]

            evidence_url = (
                comp.evidence_urls[0]
                if comp.evidence_urls
                else (comp.website_url or "https://prices.openfoodfacts.org")
            )
            payloads.append(
                {
                    "competitor_id": (
                        UUID(str(obs["competitor_id"])) if obs.get("competitor_id") else None
                    ),
                    "market_id": market_id,
                    "name": comp.name[:200],
                    "competitor_type": comp.competitor_type,
                    "domain": comp.domain[:255] if comp.domain else None,
                    "website_url": comp.website_url[:500] if comp.website_url else None,
                    "categories": list(comp.categories),
                    "confidence_score": to_decimal_score(comp.confidence_score),
                    "qa_status": comp.qa_status,
                    "discovery_rationale": comp.discovery_rationale,
                    "source_key": comp.source_key,
                    "source_url": evidence_url[:1000],
                }
            )

        rows = await repo.replace_discovered_competitors(
            organization_id=ctx.organization_id,
            execution_id=ctx.execution_id,
            items=payloads,
        )
        await session.commit()
        return [str(row.id) for row in rows]


async def save_product_matches(
    ctx: AgentToolContext,
    matches: list[ProductMatchAssessment],
) -> list[str]:
    """Persist cross-competitor product equivalence assessments."""
    async with ctx.session_factory() as session:
        repo = ResearchResultsRepository(session)
        items = [
            {
                "primary_product_id": UUID(m.primary_product_id),
                "matched_product_id": UUID(m.matched_product_id),
                "match_confidence": to_decimal_score(m.match_confidence),
                "validation_status": m.validation_status,
                "qa_status": m.qa_status,
                "matched_identifiers": list(m.matched_identifiers),
                "differences": list(m.differences),
                "matching_explanation": m.matching_explanation,
            }
            for m in matches
        ]
        rows = await repo.replace_product_matches(
            organization_id=ctx.organization_id,
            execution_id=ctx.execution_id,
            items=items,
        )
        await session.commit()
        return [str(row.id) for row in rows]


async def save_validated_insights(
    ctx: AgentToolContext,
    insights: list[MarketInsightCandidate],
    *,
    qa_status: str = "verified",
) -> list[str]:
    """Persist validated market insights separating measured facts from interpretation."""
    now = datetime.now(UTC)
    async with ctx.session_factory() as session:
        repo = ResearchResultsRepository(session)
        items = [
            {
                "insight_type": ins.insight_type,
                "title": ins.title[:300],
                "summary": ins.summary,
                "measured_facts": list(ins.measured_facts),
                "interpretations": list(ins.interpretations),
                "confidence_score": to_decimal_score(ins.confidence_score),
                "qa_status": qa_status,
                "countries_covered": list(ins.countries_covered),
                "supporting_product_ids": list(ins.supporting_product_ids),
                "supporting_price_ids": list(ins.supporting_price_ids),
                "evidence_urls": list(ins.evidence_urls),
                "data_limitations": list(ins.data_limitations),
                "generated_at": now,
            }
            for ins in insights
        ]
        rows = await repo.replace_insights(
            organization_id=ctx.organization_id,
            execution_id=ctx.execution_id,
            items=items,
        )
        await session.commit()
        return [str(row.id) for row in rows]


async def save_evidence_references(
    ctx: AgentToolContext,
    refs: list[dict[str, Any]],
) -> int:
    """Persist deduplicated traceable evidence references for an execution."""
    if not refs:
        return 0
    async with ctx.session_factory() as session:
        repo = ResearchResultsRepository(session)
        normalized: list[dict[str, Any]] = []
        for ref in refs:
            source_url = str(ref.get("source_url") or "").strip()
            if not source_url:
                continue
            captured_raw = ref.get("captured_at")
            captured_at: datetime | None = None
            if isinstance(captured_raw, datetime):
                captured_at = captured_raw
            elif isinstance(captured_raw, str) and captured_raw.strip():
                try:
                    captured_at = datetime.fromisoformat(captured_raw.replace("Z", "+00:00"))
                except ValueError:
                    captured_at = None
            normalized.append(
                {
                    "collection_job_id": _opt_uuid(ref.get("collection_job_id")),
                    "raw_evidence_id": _opt_uuid(ref.get("raw_evidence_id")),
                    "product_id": _opt_uuid(ref.get("product_id")),
                    "price_observation_id": _opt_uuid(ref.get("price_observation_id")),
                    "source_key": ref.get("source_key"),
                    "source_url": source_url[:1000],
                    "entity_type": str(ref.get("entity_type") or "observation")[:48],
                    "entity_id": _opt_uuid(ref.get("entity_id")),
                    "evidence_summary": ref.get("evidence_summary"),
                    "captured_at": captured_at,
                }
            )
        created = await repo.add_evidence_references(
            organization_id=ctx.organization_id,
            execution_id=ctx.execution_id,
            items=normalized,
        )
        await session.commit()
        return len(created)


def _opt_uuid(value: Any) -> UUID | None:
    if value is None or value == "":
        return None
    if isinstance(value, UUID):
        return value
    try:
        return UUID(str(value))
    except ValueError:
        return None
