"""Agent 9 — Research Synthesis: persist validated findings, recommendations & executive report."""

from __future__ import annotations

import json
from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import select

from app.autonomous_research.evidence_qa import has_unsupported_business_claim
from app.autonomous_research.runtime import (
    AutonomousAgentRuntime,
    build_evidence_link_dict,
    build_finding_dict,
    run_tracked_agent,
)
from app.models.agent_research import QAStatus, ResearchExecutionStatus
from app.models.autonomous_research import (
    AutonomousResearchReport,
    EvidenceClassification,
    FindingCategory,
    RecommendationApprovalStatus,
    ResearchEvidenceLink,
    ResearchFinding,
    ResearchRecommendation,
)
from app.repositories.agent_research import ResearchExecutionRepository


class SynthesisSummaryLLMOutput(BaseModel):
    """Structured executive synthesis strictly labeled AI_INTERPRETATION."""

    executive_summary: str = Field(max_length=1500)
    key_limitations: list[str] = Field(default_factory=list, max_length=5)


_SYNTHESIS_PROMPT = """You are the CompeteX Research Synthesis Agent.
Synthesize ONLY verified findings and recommendations supplied in the JSON payload.
Never invent numbers, URLs, market share, revenue, or unit sales. State limitations honestly."""


_TENANT_SCOPED_LINK_TABLES: tuple[tuple[str, str], ...] = (
    ("product_id", "products"),
    ("competitor_id", "competitors"),
    ("price_observation_id", "price_observations"),
    ("review_observation_id", "review_observations"),
    ("collection_job_id", "collection_jobs"),
    ("raw_evidence_id", "raw_evidence_metadata"),
    ("forecast_run_id", "forecast_runs"),
    ("simulation_run_id", "simulation_runs"),
)


async def _collect_owned_entity_ids(
    session: Any,
    *,
    organization_id: UUID,
    links: list[dict[str, Any]],
    recommendations: list[dict[str, Any]],
) -> dict[str, set[str]]:
    """Verify referenced FK IDs actually belong to the target organization cleanly."""
    metadata = ResearchEvidenceLink.metadata
    owned: dict[str, set[str]] = {}
    for field_name, table_name in _TENANT_SCOPED_LINK_TABLES:
        raw_vals: set[UUID] = set()
        for row in [*links, *recommendations]:
            val = row.get(field_name)
            if val:
                try:
                    raw_vals.add(UUID(str(val)))
                except ValueError:
                    continue
        if not raw_vals:
            owned[field_name] = set()
            continue
        tbl = metadata.tables[table_name]
        rows = (
            (
                await session.execute(
                    select(tbl.c.id).where(
                        tbl.c.organization_id == organization_id,
                        tbl.c.id.in_(list(raw_vals)),
                    )
                )
            )
            .scalars()
            .all()
        )
        owned[field_name] = {str(r) for r in rows}
    return owned


async def run_synthesis_agent(
    state: dict[str, Any], runtime: AutonomousAgentRuntime
) -> dict[str, Any]:
    """Consolidate validated findings, generate executive report, and persist results."""
    agent_key = "research_synthesis"

    async def _run(run_id: UUID) -> dict[str, Any]:
        all_findings = [dict(f) for f in (state.get("findings") or [])]
        valid_findings = [f for f in all_findings if f.get("qa_status") != QAStatus.REJECTED.value]
        all_recs = [dict(r) for r in (state.get("recommendations") or [])]
        valid_recs = [r for r in all_recs if r.get("qa_status") != QAStatus.REJECTED.value]
        all_links = [dict(ev) for ev in (state.get("evidence_links") or [])]
        errors = list(state.get("errors") or [])

        # Count verified taxonomy classes before adding AI_INTERPRETATION narrative finding
        class_counts = Counter(str(f.get("classification")) for f in valid_findings)
        fact_cnt = class_counts[EvidenceClassification.OBSERVED_FACT.value]
        calc_cnt = class_counts[EvidenceClassification.CALCULATED_RESULT.value]
        assump_cnt = class_counts[EvidenceClassification.ASSUMPTION.value]

        det_summary = (
            f"Completed autonomous research over {len(state.get('selected_agents') or [])} "
            f"selected agent module(s): verified {fact_cnt} observed fact(s), "
            f"{calc_cnt} deterministic calculation(s), {assump_cnt} explicit assumption(s), and "
            f"{len(valid_recs)} grounded recommendation(s)."
        )
        limitations: list[str] = list((state.get("plan") or {}).get("missing_information") or [])
        for warn in state.get("warnings") or []:
            w_str = str(warn).strip()
            if w_str and w_str not in limitations:
                limitations.append(w_str)
        for err in errors[:5]:
            msg = str(err.get("message") or "").strip()
            if msg and msg not in limitations:
                limitations.append(msg)

        llm_out, usage, fallback_note = await runtime.invoke_structured_llm(
            agent_key=agent_key,
            run_id=run_id,
            schema=SynthesisSummaryLLMOutput,
            system_prompt=_SYNTHESIS_PROMPT,
            user_prompt=json.dumps(
                {
                    "objective": state.get("objective_text"),
                    "verified_counts": {
                        "observed_fact": fact_cnt,
                        "calculated_result": calc_cnt,
                        "assumption": assump_cnt,
                    },
                    "sample_findings": [
                        {
                            "title": f["title"],
                            "claim": f["claim_text"],
                            "class": f["classification"],
                        }
                        for f in valid_findings[:12]
                    ],
                    "recommendations": [
                        {"title": r["title"], "summary": r["action_summary"]}
                        for r in valid_recs[:5]
                    ],
                    "limitations": limitations,
                },
                ensure_ascii=False,
            ),
            state=state,
        )
        if fallback_note:
            limitations.append(f"AI narrative fallback applied cleanly: {fallback_note}")

        exec_summary = det_summary
        if llm_out is not None and not has_unsupported_business_claim(llm_out.executive_summary):
            exec_summary = llm_out.executive_summary
            for item in llm_out.key_limitations:
                if item and item not in limitations:
                    limitations.append(item)
        elif llm_out is not None:
            limitations.append(
                "AI synthesis executive narrative rejected by claim guard; "
                "deterministic verified summary preserved."
            )

        # Add explicit AI_INTERPRETATION finding preserving strict taxonomy boundary
        interp_ref = "synth-ai-summary"
        interp_finding = build_finding_dict(
            execution_id=str(runtime.tool_ctx.execution_id),
            finding_ref=interp_ref,
            agent_name="Research Synthesis Agent",
            finding_category=FindingCategory.DECISION.value,
            classification=EvidenceClassification.AI_INTERPRETATION.value,
            title="Consolidated Executive Synthesis",
            claim_text=exec_summary,
            structured_payload={
                "deterministic_counts": {
                    "fact_count": fact_cnt,
                    "calculated_count": calc_cnt,
                    "assumption_count": assump_cnt,
                },
                "ai_generated": llm_out is not None,
            },
            confidence_score=(
                sum(float(f.get("confidence_score") or 0.5) for f in valid_findings)
                / max(1, len(valid_findings))
                if valid_findings
                else 0.40
            ),
            qa_status="verified",
        )
        all_findings.append(interp_finding)
        all_links.append(
            build_evidence_link_dict(
                finding_ref=interp_ref,
                source_type="synthesis_consolidation",
                source_url="internal://autonomous-research/synthesis/summary",
                evidence_excerpt=det_summary,
            )
        )
        interp_cnt = class_counts[EvidenceClassification.AI_INTERPRETATION.value] + 1

        avg_conf = (
            round(
                sum(float(f.get("confidence_score") or 0.5) for f in valid_findings)
                / max(1, len(valid_findings)),
                3,
            )
            if valid_findings
            else 0.40
        )
        qa_pass_ratio = round(len(valid_findings) / max(1, len(all_findings) - 1), 3)
        conf_breakdown = {
            "overall": avg_conf,
            "qa_pass_ratio": qa_pass_ratio,
            "verified_findings_count": len(valid_findings),
            "rejected_findings_count": len(all_findings) - 1 - len(valid_findings),
        }

        final_status = (
            ResearchExecutionStatus.PARTIALLY_COMPLETED.value
            if errors
            else ResearchExecutionStatus.COMPLETED.value
        )
        error_summary = (
            "; ".join(str(e.get("message") or "") for e in errors[:3]) if errors else None
        )

        # Persist findings, recommendations, evidence links, optional project report, & execution
        ctx = runtime.tool_ctx
        now = datetime.now(UTC)
        report_id: str | None = None

        async with ctx.session_factory() as session:
            from sqlalchemy import delete as sql_delete

            # Ensure idempotent clean persistence for this execution's synthesized artifacts
            await session.execute(
                sql_delete(ResearchEvidenceLink).where(
                    ResearchEvidenceLink.execution_id == ctx.execution_id
                )
            )
            await session.execute(
                sql_delete(ResearchRecommendation).where(
                    ResearchRecommendation.execution_id == ctx.execution_id
                )
            )
            await session.execute(
                sql_delete(ResearchFinding).where(ResearchFinding.execution_id == ctx.execution_id)
            )
            await session.flush()

            finding_id_by_ref: dict[str, UUID] = {}
            rec_id_by_ref: dict[str, UUID] = {}
            seen_fps: set[str] = set()
            owned_ids = await _collect_owned_entity_ids(
                session,
                organization_id=ctx.organization_id,
                links=all_links,
                recommendations=all_recs,
            )

            # First pass inserts ResearchFinding rows cleanly
            for f in all_findings:
                fp = str(f["dedup_fingerprint"])[:64]
                if fp in seen_fps:
                    continue
                seen_fps.add(fp)
                f_row = ResearchFinding(
                    organization_id=ctx.organization_id,
                    execution_id=ctx.execution_id,
                    agent_name=str(f["agent_name"])[:80],
                    finding_category=f["finding_category"],
                    classification=f["classification"],
                    title=str(f["title"])[:300],
                    claim_text=str(f["claim_text"]),
                    structured_payload=dict(f.get("structured_payload") or {}),
                    market_code=f.get("market_code"),
                    currency_code=f.get("currency_code"),
                    confidence_score=Decimal(str(f["confidence_score"])),
                    confidence_breakdown=dict(f.get("confidence_breakdown") or {}),
                    freshness_status=str(f.get("freshness_status") or "unknown"),
                    qa_status=f["qa_status"],
                    qa_notes=f.get("qa_notes"),
                    dedup_fingerprint=str(f["dedup_fingerprint"])[:64],
                )
                session.add(f_row)
                await session.flush()
                finding_id_by_ref[str(f["finding_ref"])] = f_row.id

            # Wire contradiction self-references after all finding UUIDs exist
            for f in all_findings:
                cref = f.get("contradicts_finding_ref")
                if cref and cref in finding_id_by_ref:
                    fid = finding_id_by_ref[str(f["finding_ref"])]
                    target_row = await session.get(ResearchFinding, fid)
                    if target_row is not None:
                        target_row.contradicts_finding_id = finding_id_by_ref[str(cref)]

            for rec in all_recs:
                support_uuids = [
                    str(finding_id_by_ref[ref])
                    for ref in (rec.get("supporting_finding_refs") or [])
                    if ref in finding_id_by_ref
                ]
                r_row = ResearchRecommendation(
                    organization_id=ctx.organization_id,
                    execution_id=ctx.execution_id,
                    simulation_run_id=(
                        UUID(str(rec["simulation_run_id"]))
                        if rec.get("simulation_run_id")
                        and str(rec["simulation_run_id"]) in owned_ids["simulation_run_id"]
                        else None
                    ),
                    forecast_run_id=(
                        UUID(str(rec["forecast_run_id"]))
                        if rec.get("forecast_run_id")
                        and str(rec["forecast_run_id"]) in owned_ids["forecast_run_id"]
                        else None
                    ),
                    title=str(rec["title"])[:300],
                    action_summary=str(rec["action_summary"]),
                    rationale=str(rec["rationale"]),
                    priority=rec["priority"],
                    expected_tradeoffs=list(rec.get("expected_tradeoffs") or []),
                    risks=list(rec.get("risks") or []),
                    assumptions_json=dict(rec.get("assumptions_json") or {}),
                    supporting_finding_ids=support_uuids,
                    confidence_score=Decimal(str(rec["confidence_score"])),
                    qa_status=rec["qa_status"],
                    approval_status=rec["approval_status"],
                    applied_at=(
                        now
                        if rec["approval_status"] == RecommendationApprovalStatus.APPROVED.value
                        else None
                    ),
                    applied_result_json=(
                        {
                            "decision": "approved",
                            "action_gate_outcome": state.get("action_gate_outcome"),
                        }
                        if rec["approval_status"] == RecommendationApprovalStatus.APPROVED.value
                        else None
                    ),
                )
                session.add(r_row)
                await session.flush()
                rec_id_by_ref[str(rec["recommendation_ref"])] = r_row.id

            # Persist normalized ResearchEvidenceLink records (skipping cross-tenant FK links)
            for lk in all_links:
                cross_tenant_ref = any(
                    lk.get(field_name) and str(lk[field_name]) not in owned_ids[field_name]
                    for field_name, _ in _TENANT_SCOPED_LINK_TABLES
                )
                if cross_tenant_ref:
                    continue
                fid = (
                    finding_id_by_ref.get(str(lk["finding_ref"])) if lk.get("finding_ref") else None
                )
                rid = (
                    rec_id_by_ref.get(str(lk["recommendation_ref"]))
                    if lk.get("recommendation_ref")
                    else None
                )
                if fid is None and rid is None:
                    continue
                session.add(
                    ResearchEvidenceLink(
                        organization_id=ctx.organization_id,
                        execution_id=ctx.execution_id,
                        finding_id=fid,
                        recommendation_id=rid,
                        source_id=UUID(str(lk["source_id"])) if lk.get("source_id") else None,
                        connector_key=lk.get("connector_key"),
                        source_type=str(lk["source_type"]),
                        source_url=lk.get("source_url"),
                        collection_job_id=(
                            UUID(str(lk["collection_job_id"]))
                            if lk.get("collection_job_id")
                            else None
                        ),
                        raw_evidence_id=(
                            UUID(str(lk["raw_evidence_id"])) if lk.get("raw_evidence_id") else None
                        ),
                        product_id=UUID(str(lk["product_id"])) if lk.get("product_id") else None,
                        competitor_id=(
                            UUID(str(lk["competitor_id"])) if lk.get("competitor_id") else None
                        ),
                        price_observation_id=(
                            UUID(str(lk["price_observation_id"]))
                            if lk.get("price_observation_id")
                            else None
                        ),
                        review_observation_id=(
                            UUID(str(lk["review_observation_id"]))
                            if lk.get("review_observation_id")
                            else None
                        ),
                        forecast_run_id=(
                            UUID(str(lk["forecast_run_id"])) if lk.get("forecast_run_id") else None
                        ),
                        simulation_run_id=(
                            UUID(str(lk["simulation_run_id"]))
                            if lk.get("simulation_run_id")
                            else None
                        ),
                        market_code=lk.get("market_code"),
                        currency_code=lk.get("currency_code"),
                        evidence_excerpt=lk.get("evidence_excerpt"),
                        lineage_metadata=dict(lk.get("lineage_metadata") or {}),
                    )
                )

            exec_row = await ResearchExecutionRepository(session).get_by_id(ctx.execution_id)
            if exec_row is not None:
                if exec_row.autonomous_project_id is not None:
                    report_row = AutonomousResearchReport(
                        organization_id=ctx.organization_id,
                        autonomous_project_id=exec_row.autonomous_project_id,
                        execution_id=ctx.execution_id,
                        title=(
                            "Autonomous Decision Report: "
                            f"{str(state.get('objective_title') or exec_row.objective)[:220]}"
                        ),
                        executive_summary=exec_summary,
                        methodology=(
                            "Conditional 9-agent LangGraph research with deterministic "
                            "Phase 4/6/7/9 analytics, strict 4-class taxonomy, and Agent 8 QA."
                        ),
                        fact_count=fact_cnt,
                        calculated_count=calc_cnt,
                        assumption_count=assump_cnt,
                        interpretation_count=interp_cnt,
                        sections_json={
                            "plan": state.get("plan") or {},
                            "qa": state.get("qa_output") or {},
                            "recommendations_count": len(valid_recs),
                        },
                        limitations_json=limitations,
                        confidence_breakdown=conf_breakdown,
                    )
                    session.add(report_row)
                    await session.flush()
                    report_id = str(report_row.id)

                exec_row.status = final_status
                exec_row.current_node = "completed"
                exec_row.progress_percent = 100
                exec_row.verified_observations_count = len(valid_findings)
                exec_row.error_summary = error_summary[:2000] if error_summary else None
                exec_row.completed_at = now
            await session.commit()

        return {
            "report_id": report_id,
            "report_summary": {
                "executive_summary": exec_summary,
                "fact_count": fact_cnt,
                "calculated_count": calc_cnt,
                "assumption_count": assump_cnt,
                "interpretation_count": interp_cnt,
                "recommendations_count": len(valid_recs),
                "limitations": limitations,
                "confidence_breakdown": conf_breakdown,
            },
            "final_status": final_status,
            "error_summary": error_summary,
            "verified_findings_count": len(valid_findings),
            "_model_usage": usage,
            "_output_summary": {
                "report_id": report_id,
                "final_status": final_status,
                "verified_findings": len(valid_findings),
                "recommendations": len(valid_recs),
            },
        }

    return await run_tracked_agent(
        runtime,
        state,
        agent_key=agent_key,
        current_task="Consolidating validated findings, recommendations, and research report",
        allow_partial_failure=False,
        coro_fn=_run,
    )
