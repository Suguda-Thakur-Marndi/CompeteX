"""Quality Assurance Agent node with deterministic validation and bounded retry routing."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import select

from app.agents.nodes.base import (
    AgentRuntime,
    begin_agent_run,
    enforce_execution_guards,
    finish_agent_run,
    invoke_structured_model,
)
from app.agents.prompts.quality import QUALITY_SYSTEM_PROMPT
from app.agents.schemas.insight import (
    QualityAssuranceAssessment,
    QualityAssuranceLLMOutput,
    QualityIssue,
)
from app.agents.state import ResearchState
from app.models.agent_research import (
    AgentRunStatus,
    DiscoveredCompetitor,
    ProductMatchResult,
    QAStatus,
)
from app.repositories.agent_research import ResearchExecutionRepository


async def run_quality_node(state: ResearchState, runtime: AgentRuntime) -> dict[str, Any]:
    """Audit collected observations, reject unsupported claims, and determine retry need."""
    ctx = runtime.tool_ctx
    agent_name = "Quality Assurance Agent"
    node_name = "quality"
    await enforce_execution_guards(runtime, state)

    retry_count = int(state.get("retry_count") or 0)
    run_id, started_mono = await begin_agent_run(
        runtime,
        agent_name=agent_name,
        node_name=node_name,
        attempt_number=retry_count + 1,
        current_task="Validating attribution, identifiers, prices, freshness, and conflicts",
        progress_percent=84,
        input_summary={
            "competitors_count": len(state.get("discovered_competitors") or []),
            "products_count": len(state.get("product_summaries") or []),
            "prices_count": len(state.get("pricing_snapshots") or []),
            "matches_count": len(state.get("product_matches") or []),
        },
    )

    usages = []
    try:
        stale_days = int(state.get("stale_observation_days") or 30)
        issues, comp_statuses, prod_statuses, match_statuses = _run_deterministic_qa(
            state=state,
            stale_days=stale_days,
        )

        # Call LLM for structured QA review grounded in deterministic findings
        llm_out, usage = await invoke_structured_model(
            runtime,
            state,
            schema=QualityAssuranceLLMOutput,
            system_prompt=QUALITY_SYSTEM_PROMPT,
            user_prompt=json.dumps(
                {
                    "retry_count": retry_count,
                    "max_retries": int(state.get("max_retries") or 2),
                    "collection_tasks_used": int(state.get("collection_tasks_used") or 0),
                    "max_collection_tasks": int(state.get("max_collection_tasks") or 6),
                    "iterations_used": int(state.get("iterations_used") or 0),
                    "max_iterations": int(state.get("max_iterations") or 12),
                    "counts": {
                        "competitors": len(state.get("discovered_competitors") or []),
                        "products": len(state.get("product_summaries") or []),
                        "pricing_snapshots": len(state.get("pricing_snapshots") or []),
                        "matches": len(state.get("product_matches") or []),
                        "errors": len(state.get("errors") or []),
                    },
                    "deterministic_issues": [i.model_dump() for i in issues[:30]],
                },
                ensure_ascii=False,
            ),
            node_name=node_name,
            agent_name=agent_name,
            run_id=run_id,
        )
        usages.append(usage)

        rejected_refs = set(llm_out.rejected_references)
        for issue in issues:
            if issue.recommended_status == QAStatus.REJECTED.value:
                rejected_refs.add(issue.entity_ref)

        # Apply explicit rejections back onto entity status maps
        updated_competitors = []
        for comp in state.get("discovered_competitors") or []:
            c_copy = dict(comp)
            status = comp_statuses.get(c_copy["name"], QAStatus.VERIFIED.value)
            if c_copy["name"] in rejected_refs:
                status = QAStatus.REJECTED.value
            c_copy["qa_status"] = status
            updated_competitors.append(c_copy)

        updated_products = []
        for prod in state.get("product_summaries") or []:
            p_copy = dict(prod)
            status = prod_statuses.get(p_copy["product_id"], QAStatus.VERIFIED.value)
            if p_copy["product_id"] in rejected_refs:
                status = QAStatus.REJECTED.value
            p_copy["qa_status"] = status
            updated_products.append(p_copy)

        updated_matches = []
        for match in state.get("product_matches") or []:
            m_copy = dict(match)
            key = f"{m_copy['primary_product_id']}::{m_copy['matched_product_id']}"
            status = match_statuses.get(key, m_copy.get("qa_status", QAStatus.NEEDS_REVIEW.value))
            if key in rejected_refs:
                status = QAStatus.REJECTED.value
            m_copy["qa_status"] = status
            updated_matches.append(m_copy)

        all_statuses = (
            [c["qa_status"] for c in updated_competitors]
            + [p["qa_status"] for p in updated_products]
            + [m["qa_status"] for m in updated_matches]
        )
        verified_cnt = sum(1 for s in all_statuses if s == QAStatus.VERIFIED.value)
        needs_review_cnt = sum(1 for s in all_statuses if s == QAStatus.NEEDS_REVIEW.value)
        rejected_cnt = sum(1 for s in all_statuses if s == QAStatus.REJECTED.value)
        incomplete_cnt = sum(1 for s in all_statuses if s == QAStatus.INCOMPLETE.value)

        overall_status = llm_out.overall_status
        if not updated_products and not updated_competitors:
            overall_status = QAStatus.INCOMPLETE.value
        elif rejected_cnt > 0 and verified_cnt == 0:
            overall_status = QAStatus.REJECTED.value
        elif (
            overall_status == QAStatus.VERIFIED.value
            and (incomplete_cnt > 0 or needs_review_cnt > 0)
            and verified_cnt == 0
        ):
            overall_status = QAStatus.NEEDS_REVIEW.value

        # Persist QA statuses to PostgreSQL
        await _persist_entity_qa_statuses(
            ctx,
            comp_statuses={c["name"]: c["qa_status"] for c in updated_competitors},
            match_statuses={
                (m["primary_product_id"], m["matched_product_id"]): m["qa_status"]
                for m in updated_matches
            },
        )

        # Evaluate bounded conditional retry
        max_retries = int(state.get("max_retries") or 2)
        max_tasks = int(state.get("max_collection_tasks") or 6)
        tasks_used = int(state.get("collection_tasks_used") or 0)
        max_iterations = int(state.get("max_iterations") or 12)
        iterations_used = int(state.get("iterations_used") or 0)

        can_retry = (
            retry_count < max_retries
            and tasks_used < max_tasks
            and iterations_used < max_iterations - 3
        )
        retry_tasks: list[dict[str, Any]] = []
        should_retry = False

        if can_retry and (
            llm_out.should_retry or (not updated_products and bool(state.get("errors")))
        ):
            plan_tasks = list((state.get("research_plan") or {}).get("planned_tasks") or [])
            if plan_tasks:
                retry_tasks = [
                    {**t, "purpose": "product_extraction"}
                    for t in plan_tasks[: max(1, min(2, max_tasks - tasks_used))]
                ]
                should_retry = bool(retry_tasks)

        assessment = QualityAssuranceAssessment(
            overall_status=overall_status,
            should_retry=should_retry,
            retry_reason=llm_out.retry_reason if should_retry else None,
            retry_focus=llm_out.retry_focus if should_retry else [],
            issues=issues,
            verified_summary=llm_out.verified_summary,
            rejected_references=sorted(rejected_refs),
            verified_count=verified_cnt,
            needs_review_count=needs_review_cnt,
            rejected_count=rejected_cnt,
            incomplete_count=incomplete_cnt,
        )

        assessment_payload = assessment.model_dump()
        async with ctx.session_factory() as session:
            repo = ResearchExecutionRepository(session)
            execution = await repo.get_by_id(ctx.execution_id)
            if execution is not None:
                execution.qa_summary_payload = assessment_payload
                if should_retry:
                    execution.retries_used += 1
                await session.commit()

        await finish_agent_run(
            runtime,
            run_id=run_id,
            started_mono=started_mono,
            agent_name=agent_name,
            node_name=node_name,
            status=AgentRunStatus.COMPLETED,
            progress_percent=88,
            usages=usages,
            output_summary={
                "overall_status": overall_status,
                "should_retry": should_retry,
                "verified_count": verified_cnt,
                "rejected_count": rejected_cnt,
                "issues_count": len(issues),
            },
            current_task=(
                f"QA status '{overall_status}' ({verified_cnt} verified, {rejected_cnt} rejected)"
            ),
        )

        prompt_tokens = sum(u.prompt_tokens for u in usages)
        completion_tokens = sum(u.completion_tokens for u in usages)
        total_tokens = sum(u.total_tokens for u in usages)
        cost_records = [
            str(u.estimated_cost_usd) for u in usages if u.estimated_cost_usd is not None
        ]

        return {
            "current_node": node_name,
            "progress_percent": 88,
            "iterations_used": 1,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total_tokens,
            "cost_records": cost_records,
            "retry_count": retry_count + 1 if should_retry else retry_count,
            "retry_tasks": retry_tasks,
            "node_statuses": {node_name: AgentRunStatus.COMPLETED.value},
            "discovered_competitors": updated_competitors,
            "product_summaries": updated_products,
            "product_matches": updated_matches,
            "qa_assessment": assessment_payload,
            "agent_events": [
                {
                    "agent_name": agent_name,
                    "event_type": "retry" if should_retry else "completed",
                    "message": (
                        f"QA triggered bounded retry ({retry_count + 1}/{max_retries}): "
                        f"{assessment.retry_reason}"
                        if should_retry
                        else f"QA completed with status '{overall_status}'"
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
            progress_percent=84,
            usages=usages,
            error_message=str(exc),
        )
        raise


def _is_http_url(url: str | None) -> bool:
    if not url:
        return False
    parsed = urlparse(url.strip())
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def _run_deterministic_qa(
    *,
    state: ResearchState,
    stale_days: int,
) -> tuple[list[QualityIssue], dict[str, str], dict[str, str], dict[str, str]]:
    """Run deterministic attribution, currency, duplicate, staleness, and conflict checks."""
    issues: list[QualityIssue] = []
    comp_statuses: dict[str, str] = {}
    prod_statuses: dict[str, str] = {}
    match_statuses: dict[str, str] = {}
    now = datetime.now(UTC)
    stale_cutoff = now - timedelta(days=stale_days)

    # 1. Competitors check
    seen_domains: dict[str, str] = {}
    for comp in state.get("discovered_competitors") or []:
        name = comp["name"]
        evidence_urls = comp.get("evidence_urls") or []
        valid_urls = [u for u in evidence_urls if _is_http_url(u)]
        if not valid_urls:
            comp_statuses[name] = QAStatus.REJECTED.value
            issues.append(
                QualityIssue(
                    entity_type="competitor",
                    entity_ref=name,
                    severity="critical",
                    issue_code="MISSING_EVIDENCE_URL",
                    message=f"Competitor '{name}' has no valid source evidence URL",
                    recommended_status=QAStatus.REJECTED.value,
                )
            )
            continue

        domain = (comp.get("domain") or "").strip().lower()
        if domain and domain in seen_domains:
            issues.append(
                QualityIssue(
                    entity_type="competitor",
                    entity_ref=name,
                    severity="warning",
                    issue_code="DUPLICATE_DOMAIN",
                    message=(
                        f"Competitor '{name}' shares domain '{domain}' "
                        f"with '{seen_domains[domain]}'"
                    ),
                    recommended_status=QAStatus.NEEDS_REVIEW.value,
                )
            )
            comp_statuses[name] = QAStatus.NEEDS_REVIEW.value
        else:
            if domain:
                seen_domains[domain] = name
            comp_statuses[name] = QAStatus.VERIFIED.value

    # 2. Products check + GTIN brand conflict check
    gtin_brands: dict[str, set[str]] = defaultdict(set)
    seen_ext_ids: set[tuple[str, str]] = set()
    for prod in state.get("product_summaries") or []:
        pid = prod["product_id"]
        if not _is_http_url(prod.get("source_url")) or not _is_http_url(prod.get("product_url")):
            prod_statuses[pid] = QAStatus.REJECTED.value
            issues.append(
                QualityIssue(
                    entity_type="product",
                    entity_ref=pid,
                    severity="critical",
                    issue_code="INVALID_SOURCE_URL",
                    message=f"Product '{prod.get('title')}' has invalid source/product URL",
                    recommended_status=QAStatus.REJECTED.value,
                )
            )
            continue

        if prod.get("data_quality_status") == "invalid":
            prod_statuses[pid] = QAStatus.REJECTED.value
            issues.append(
                QualityIssue(
                    entity_type="product",
                    entity_ref=pid,
                    severity="critical",
                    issue_code="INVALID_PRODUCT_QUALITY",
                    message=f"Product '{prod.get('title')}' failed Phase 2 quality validation",
                    recommended_status=QAStatus.REJECTED.value,
                )
            )
            continue

        ext_key = (str(prod.get("source_key") or ""), str(prod.get("external_id") or ""))
        if ext_key in seen_ext_ids:
            issues.append(
                QualityIssue(
                    entity_type="product",
                    entity_ref=pid,
                    severity="warning",
                    issue_code="DUPLICATE_PRODUCT",
                    message=f"Duplicate product external_id '{ext_key[1]}' from '{ext_key[0]}'",
                    recommended_status=QAStatus.NEEDS_REVIEW.value,
                )
            )
        seen_ext_ids.add(ext_key)

        if prod.get("gtin") and prod.get("brand"):
            gtin_brands[str(prod["gtin"])].add(str(prod["brand"]).strip().lower())

        is_stale = False
        raw_ts = prod.get("collected_at")
        if isinstance(raw_ts, str):
            try:
                parsed_ts = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
                if parsed_ts < stale_cutoff:
                    is_stale = True
            except ValueError:
                is_stale = True

        if is_stale:
            prod_statuses[pid] = QAStatus.NEEDS_REVIEW.value
            issues.append(
                QualityIssue(
                    entity_type="product",
                    entity_ref=pid,
                    severity="warning",
                    issue_code="STALE_OBSERVATION",
                    message=(
                        f"Product '{prod.get('title')}' observation is older than {stale_days} days"
                    ),
                    recommended_status=QAStatus.NEEDS_REVIEW.value,
                )
            )
        elif prod.get("data_quality_status") == "partial":
            prod_statuses[pid] = QAStatus.INCOMPLETE.value
            issues.append(
                QualityIssue(
                    entity_type="product",
                    entity_ref=pid,
                    severity="info",
                    issue_code="PARTIAL_METADATA",
                    message=(
                        f"Product '{prod.get('title')}' has partial metadata "
                        "(e.g., missing brand or price)"
                    ),
                    recommended_status=QAStatus.INCOMPLETE.value,
                )
            )
        else:
            prod_statuses[pid] = QAStatus.VERIFIED.value

    for gtin, brands in gtin_brands.items():
        if len(brands) > 1:
            issues.append(
                QualityIssue(
                    entity_type="product",
                    entity_ref=gtin,
                    severity="warning",
                    issue_code="CONFLICTING_BRAND_FOR_GTIN",
                    message=f"Conflicting brand values {sorted(brands)} observed for GTIN {gtin}",
                    recommended_status=QAStatus.NEEDS_REVIEW.value,
                )
            )

    # 3. Price observations check
    for snap in state.get("pricing_snapshots") or []:
        ref = str(snap.get("price_observation_id") or snap.get("product_id"))
        currency = str(snap.get("currency_code") or "")
        if len(currency) != 3 or not currency.isalpha() or not _is_http_url(snap.get("source_url")):
            issues.append(
                QualityIssue(
                    entity_type="price",
                    entity_ref=ref,
                    severity="critical",
                    issue_code="INVALID_PRICE_ATTRIBUTION",
                    message=f"Invalid currency or source URL for price snapshot '{ref}'",
                    recommended_status=QAStatus.REJECTED.value,
                )
            )
            continue
        try:
            amt = Decimal(str(snap.get("latest_price")))
            if amt < 0:
                issues.append(
                    QualityIssue(
                        entity_type="price",
                        entity_ref=ref,
                        severity="critical",
                        issue_code="NEGATIVE_PRICE",
                        message=f"Negative price amount detected on '{ref}'",
                        recommended_status=QAStatus.REJECTED.value,
                    )
                )
        except InvalidOperation:
            issues.append(
                QualityIssue(
                    entity_type="price",
                    entity_ref=ref,
                    severity="critical",
                    issue_code="MALFORMED_PRICE",
                    message=f"Non-numeric price value detected on '{ref}'",
                    recommended_status=QAStatus.REJECTED.value,
                )
            )

    # 4. Product matching check
    for match in state.get("product_matches") or []:
        key = f"{match['primary_product_id']}::{match['matched_product_id']}"
        matched_ids = match.get("matched_identifiers") or []
        if match.get("validation_status") == "matched" and not matched_ids:
            match_statuses[key] = QAStatus.REJECTED.value
            issues.append(
                QualityIssue(
                    entity_type="match",
                    entity_ref=key,
                    severity="critical",
                    issue_code="UNSUPPORTED_EXACT_MATCH",
                    message="Exact match claimed without matching GTIN, SKU, or model identifier",
                    recommended_status=QAStatus.REJECTED.value,
                )
            )
        elif match.get("validation_status") == "matched":
            match_statuses[key] = QAStatus.VERIFIED.value
        else:
            match_statuses[key] = QAStatus.NEEDS_REVIEW.value

    return issues, comp_statuses, prod_statuses, match_statuses


async def _persist_entity_qa_statuses(
    ctx,
    *,
    comp_statuses: dict[str, str],
    match_statuses: dict[tuple[str, str], str],
) -> None:
    async with ctx.session_factory() as session:
        comp_rows = (
            (
                await session.execute(
                    select(DiscoveredCompetitor).where(
                        DiscoveredCompetitor.execution_id == ctx.execution_id
                    )
                )
            )
            .scalars()
            .all()
        )
        for row in comp_rows:
            if row.name in comp_statuses:
                row.qa_status = comp_statuses[row.name]

        match_rows = (
            (
                await session.execute(
                    select(ProductMatchResult).where(
                        ProductMatchResult.execution_id == ctx.execution_id
                    )
                )
            )
            .scalars()
            .all()
        )
        for row in match_rows:
            key = (str(row.primary_product_id), str(row.matched_product_id))
            if key in match_statuses:
                row.qa_status = match_statuses[key]

        await session.commit()
