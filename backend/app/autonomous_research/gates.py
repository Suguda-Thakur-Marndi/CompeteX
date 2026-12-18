"""LangGraph Human-in-the-Loop interrupt gates for Stage 5 approval governance."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from langgraph.types import interrupt
from sqlalchemy import desc, select

from app.agents.llm.provider import _sanitize_error_message
from app.autonomous_research.approvals import (
    EVENT_EXECUTION_RESUMED,
    ApprovalGovernanceService,
    record_audit_event,
    sanitize_approval_payload,
)
from app.autonomous_research.runtime import (
    AutonomousAgentRuntime,
    build_evidence_link_dict,
    build_finding_dict,
)
from app.models.agent_research import ResearchExecutionStatus
from app.models.autonomous_research import (
    ApprovalStatus,
    ApprovalType,
    EvidenceClassification,
    FindingCategory,
    RecommendationApprovalStatus,
    ResearchApproval,
)
from app.repositories.agent_research import ResearchExecutionRepository


def requires_plan_gate(state: dict[str, Any]) -> bool:
    """Return True when planner output triggers plan_scope, budget_exceeded, or scope_change."""
    if state.get("plan_gate_outcome"):
        return False
    return bool(
        state.get("require_plan_approval")
        or state.get("require_budget_approval")
        or state.get("require_scope_change_approval")
        or state.get("proposed_scope_changes")
    )


def requires_action_gate(state: dict[str, Any]) -> bool:
    """Return True when downstream consequential actions or gated strategies await approval."""
    if state.get("action_gate_outcome"):
        return False
    has_actions = bool(state.get("consequential_actions")) and bool(
        state.get("require_action_approval", True)
    )
    has_rec_gate = bool(state.get("require_recommendation_approval")) and bool(
        state.get("recommendations")
    )
    has_action_budget = bool(state.get("require_action_budget_approval"))
    return has_actions or has_rec_gate or has_action_budget


def _resolve_plan_gate_type(state: dict[str, Any]) -> ApprovalType:
    if state.get("require_scope_change_approval") or state.get("proposed_scope_changes"):
        return ApprovalType.SCOPE_CHANGE
    if state.get("require_budget_approval"):
        return ApprovalType.BUDGET_EXCEEDED
    return ApprovalType.PLAN_SCOPE


def _collect_safe_evidence_refs(state: dict[str, Any]) -> list[dict[str, Any]]:
    refs: list[dict[str, Any]] = []
    seen: set[str] = set()
    for lk in (state.get("evidence_links") or [])[:20]:
        entry: dict[str, Any] = {}
        for k in ("product_id", "competitor_id", "simulation_run_id", "forecast_run_id"):
            if lk.get(k):
                entry[k] = str(lk[k])
        if lk.get("source_url") and str(lk["source_url"]).startswith(("http://", "https://")):
            entry["source_url"] = str(lk["source_url"])[:1000]
        if entry:
            key = str(sorted(entry.items()))
            if key not in seen:
                seen.add(key)
                refs.append(entry)
    return refs[:15]


async def _prepare_gate_interrupt(
    *,
    runtime: AutonomousAgentRuntime,
    gov: ApprovalGovernanceService,
    state: dict[str, Any],
    gate_node: str,
    app_type: ApprovalType,
    subject_type: str,
    subject_id: UUID,
    summary: str,
    details: dict[str, Any],
) -> tuple[bool, dict[str, Any], UUID | None]:
    """Return `(should_interrupt, interrupt_payload, pre_approved_id)` idempotently."""
    ctx = runtime.tool_ctx
    async with ctx.session_factory() as session:
        exec_approvals = list(
            (
                await session.execute(
                    select(ResearchApproval)
                    .where(
                        ResearchApproval.organization_id == ctx.organization_id,
                        ResearchApproval.execution_id == ctx.execution_id,
                    )
                    .order_by(desc(ResearchApproval.created_at))
                )
            )
            .scalars()
            .all()
        )
        gate_row = next(
            (
                a
                for a in exec_approvals
                if (a.details_json or {}).get("gate_node") == gate_node
                and (a.details_json or {}).get("consumed_at") is None
            ),
            None,
        )
        if gate_row is not None:
            det = dict(gate_row.details_json or {})
            if gate_row.status == ApprovalStatus.APPROVED.value and not det.get("interrupt_issued"):
                # Pre-approved out of band prior to graph pause: verify & consume directly
                exec_row = await ResearchExecutionRepository(session).get_by_id(ctx.execution_id)
                if exec_row is not None:
                    verified = await gov.verify_approval_for_resume(
                        session,
                        execution=exec_row,
                        gate_node=gate_node,
                        approval_id_hint=gate_row.id,
                        allow_rejected_redirect=False,
                        consume=True,
                    )
                    await session.commit()
                    return False, {}, verified.id

            # Existing gate row (pending pause or interrupted & decided -> re-enter interrupt)
            payload = {
                "gate": gate_node,
                "approval_id": str(gate_row.id),
                "approval_type": gate_row.approval_type,
                "subject_type": gate_row.subject_type,
                "subject_id": str(gate_row.subject_id),
                "plan_hash": det.get("plan_hash"),
                "summary": gate_row.summary,
                "expires_at": gate_row.expires_at.isoformat(),
            }
            return True, payload, None

        full_details = {**details, "gate_node": gate_node, "interrupt_issued": True}
        approval, _ = await gov.create_approval_request(
            session,
            organization_id=ctx.organization_id,
            autonomous_project_id=(
                UUID(str(state["autonomous_project_id"]))
                if state.get("autonomous_project_id")
                else None
            ),
            execution_id=ctx.execution_id,
            approval_type=app_type,
            subject_type=subject_type,
            subject_id=subject_id,
            summary=summary,
            requested_by_id=ctx.user_id,
            details=full_details,
            evidence_refs=_collect_safe_evidence_refs(state),
            pause_execution=True,
            pause_node_name=gate_node,
            require_separation_of_duties=bool(state.get("require_separation_of_duties")),
        )
        await session.commit()
        payload = {
            "gate": gate_node,
            "approval_id": str(approval.id),
            "approval_type": approval.approval_type,
            "subject_type": approval.subject_type,
            "subject_id": str(approval.subject_id),
            "plan_hash": full_details.get("plan_hash"),
            "summary": approval.summary,
            "expires_at": approval.expires_at.isoformat(),
        }
        return True, payload, None


async def run_plan_approval_gate(
    state: dict[str, Any], runtime: AutonomousAgentRuntime
) -> dict[str, Any]:
    """Pause LangGraph at plan/budget/scope gate until human approval or rejection/expiry."""
    ctx = runtime.tool_ctx
    gov = ApprovalGovernanceService(
        settings=ctx.settings,
        session_factory=ctx.session_factory,
    )
    app_type = _resolve_plan_gate_type(state)
    plan = dict(state.get("plan") or {})
    plan_id = plan.get("execution_plan_id")
    plan_hash = plan.get("plan_hash")
    if app_type == ApprovalType.PLAN_SCOPE and plan_id:
        subject_type = "research_execution_plan"
        subject_id = UUID(str(plan_id))
    else:
        subject_type = "research_execution"
        subject_id = ctx.execution_id

    summary_map = {
        ApprovalType.PLAN_SCOPE: (
            f"Approve research plan scope for: {str(state.get('objective_title') or '')[:180]}"
        ),
        ApprovalType.BUDGET_EXCEEDED: (
            "Approve autonomous research execution exceeding auto-approval budget limits."
        ),
        ApprovalType.SCOPE_CHANGE: (
            "Approve proposed research scope expansion (countries/URLs/agents)."
        ),
    }
    details: dict[str, Any] = {
        "plan_hash": plan_hash,
        "selected_agents": list(state.get("selected_agents") or []),
        "budget": dict(state.get("budget_limits") or {}),
    }
    if state.get("proposed_scope_changes"):
        details["proposed_scope_changes"] = sanitize_approval_payload(
            state["proposed_scope_changes"]
        )
    if state.get("baseline_scope"):
        details["baseline_scope"] = sanitize_approval_payload(state["baseline_scope"])
    if state.get("require_separation_of_duties"):
        details["require_separation_of_duties"] = True

    should_interrupt, approval_payload, pre_approved_id = await _prepare_gate_interrupt(
        runtime=runtime,
        gov=gov,
        state=state,
        gate_node="plan_approval_gate",
        app_type=app_type,
        subject_type=subject_type,
        subject_id=subject_id,
        summary=summary_map[app_type],
        details=details,
    )

    if should_interrupt:
        resume_val = interrupt(approval_payload)
        approval_hint = (
            UUID(str(resume_val["approval_id"]))
            if isinstance(resume_val, dict) and resume_val.get("approval_id")
            else UUID(str(approval_payload["approval_id"]))
        )
        async with ctx.session_factory() as session:
            exec_row = await ResearchExecutionRepository(session).get_by_id(ctx.execution_id)
            if exec_row is None:
                raise RuntimeError(f"Execution {ctx.execution_id} vanished during gate resume.")
            verified = await gov.verify_approval_for_resume(
                session,
                execution=exec_row,
                gate_node="plan_approval_gate",
                approval_id_hint=approval_hint,
                allow_rejected_redirect=True,
                consume=True,
            )
            verified_status = verified.status
            verified_type = verified.approval_type
            verified_id = verified.id
            verified_reason = verified.decision_reason
            if verified_status == ApprovalStatus.APPROVED.value:
                exec_row.status = ResearchExecutionStatus.RUNNING.value
                exec_row.paused_at = None
                exec_row.pause_reason = None
                await record_audit_event(
                    session,
                    organization_id=ctx.organization_id,
                    execution_id=ctx.execution_id,
                    event_type=EVENT_EXECUTION_RESUMED,
                    message=(
                        f"Checkpoint resumed past plan_approval_gate via approval {verified_id}."
                    ),
                    details={"approval_id": str(verified_id), "gate_node": "plan_approval_gate"},
                )
            elif verified_type == ApprovalType.SCOPE_CHANGE.value:
                exec_row.status = ResearchExecutionStatus.RUNNING.value
                exec_row.paused_at = None
                exec_row.pause_reason = None
                await record_audit_event(
                    session,
                    organization_id=ctx.organization_id,
                    execution_id=ctx.execution_id,
                    event_type=EVENT_EXECUTION_RESUMED,
                    message="Scope expansion rejected; continuing with approved baseline scope.",
                    details={"approval_id": str(verified_id), "gate_node": "plan_approval_gate"},
                )
            else:
                exec_row.status = ResearchExecutionStatus.CANCELLED.value
                exec_row.cancelled_at = exec_row.cancelled_at or datetime.now(UTC)
                exec_row.paused_at = None
                exec_row.pause_reason = None
                exec_row.error_summary = (
                    f"Terminated cleanly: {verified_type} approval {verified_id} rejected."
                )
            await session.commit()
    else:
        verified_id = pre_approved_id
        verified_status = ApprovalStatus.APPROVED.value
        verified_type = app_type.value
        verified_reason = None

    if verified_status == ApprovalStatus.APPROVED.value:
        out: dict[str, Any] = {
            "plan_gate_outcome": "approved",
            "pending_approval_id": None,
            "active_approval_type": None,
            "gate_decisions": {
                "plan_approval_gate": {
                    "approval_id": str(verified_id),
                    "decision": "approved",
                    "approval_type": verified_type,
                }
            },
        }
        proposed = dict(state.get("proposed_scope_changes") or {})
        if proposed:
            if proposed.get("target_countries"):
                out["target_countries"] = [
                    str(c).strip().upper() for c in proposed["target_countries"]
                ]
            if proposed.get("target_urls"):
                out["target_urls"] = list(proposed["target_urls"])
            if proposed.get("selected_agents"):
                out["selected_agents"] = list(proposed["selected_agents"])
        return out

    if verified_type == ApprovalType.SCOPE_CHANGE.value:
        baseline = dict(state.get("baseline_scope") or {})
        f_ref = "gate-scope-redirect"
        note = (
            f"Scope expansion rejected ({_sanitize_error_message(verified_reason) or 'declined'}); "
            "safely redirected to approved baseline scope."
        )
        return {
            "plan_gate_outcome": "redirect_narrow_scope",
            "pending_approval_id": None,
            "active_approval_type": None,
            "target_countries": list(
                baseline.get("target_countries") or state.get("target_countries") or ["US"]
            ),
            "target_urls": list(baseline.get("target_urls") or []),
            "selected_agents": list(
                baseline.get("selected_agents") or state.get("selected_agents") or []
            ),
            "proposed_scope_changes": {},
            "warnings": [note],
            "findings": [
                build_finding_dict(
                    execution_id=str(ctx.execution_id),
                    finding_ref=f_ref,
                    agent_name="Approval Governance",
                    finding_category=FindingCategory.MARKET.value,
                    classification=EvidenceClassification.ASSUMPTION.value,
                    title="Scope expansion rejected; narrow baseline enforced",
                    claim_text=note,
                    confidence_score=0.90,
                    qa_status="verified",
                )
            ],
            "evidence_links": [
                build_evidence_link_dict(
                    finding_ref=f_ref,
                    source_type="approval_gate",
                    source_url="internal://autonomous-research/governance/scope-redirect",
                    evidence_excerpt=note,
                )
            ],
            "gate_decisions": {
                "plan_approval_gate": {
                    "approval_id": str(verified_id),
                    "decision": "rejected",
                    "redirect": "narrow_scope",
                }
            },
        }

    return {
        "plan_gate_outcome": "rejected_terminate",
        "final_status": ResearchExecutionStatus.CANCELLED.value,
        "pending_approval_id": None,
        "gate_decisions": {
            "plan_approval_gate": {
                "approval_id": str(verified_id),
                "decision": "rejected",
                "terminated": True,
            }
        },
    }


async def run_action_approval_gate(
    state: dict[str, Any], runtime: AutonomousAgentRuntime
) -> dict[str, Any]:
    """Pause before synthesis/action execution for consequential actions or strategic recs."""
    ctx = runtime.tool_ctx
    gov = ApprovalGovernanceService(
        settings=ctx.settings,
        session_factory=ctx.session_factory,
    )
    recs = [dict(r) for r in (state.get("recommendations") or [])]
    actions = [sanitize_approval_payload(a) for a in (state.get("consequential_actions") or [])]

    if actions:
        app_type = ApprovalType.CONSEQUENTIAL_ACTION
        subject_type = "consequential_action_batch"
        summary = f"Approve {len(actions)} consequential action(s) before applying."
    elif state.get("require_recommendation_approval") and recs:
        app_type = ApprovalType.STRATEGIC_RECOMMENDATION
        subject_type = "research_recommendation_batch"
        summary = f"Approve {len(recs)} strategic recommendation(s) prior to finalization."
    else:
        app_type = ApprovalType.BUDGET_EXCEEDED
        subject_type = "research_execution"
        summary = "Approve extended execution budget before final decision synthesis."

    subject_id = ctx.execution_id
    details = {
        "plan_hash": (state.get("plan") or {}).get("plan_hash"),
        "consequential_actions": actions,
        "recommendation_titles": [str(r.get("title") or "")[:120] for r in recs[:10]],
        "require_separation_of_duties": bool(state.get("require_separation_of_duties")),
    }

    should_interrupt, approval_payload, pre_approved_id = await _prepare_gate_interrupt(
        runtime=runtime,
        gov=gov,
        state=state,
        gate_node="action_approval_gate",
        app_type=app_type,
        subject_type=subject_type,
        subject_id=subject_id,
        summary=summary,
        details=details,
    )

    if should_interrupt:
        resume_val = interrupt(approval_payload)
        approval_hint = (
            UUID(str(resume_val["approval_id"]))
            if isinstance(resume_val, dict) and resume_val.get("approval_id")
            else UUID(str(approval_payload["approval_id"]))
        )
        async with ctx.session_factory() as session:
            exec_row = await ResearchExecutionRepository(session).get_by_id(ctx.execution_id)
            if exec_row is None:
                raise RuntimeError(f"Execution {ctx.execution_id} vanished during action gate.")
            verified = await gov.verify_approval_for_resume(
                session,
                execution=exec_row,
                gate_node="action_approval_gate",
                approval_id_hint=approval_hint,
                allow_rejected_redirect=True,
                consume=True,
            )
            exec_row.status = ResearchExecutionStatus.RUNNING.value
            exec_row.paused_at = None
            exec_row.pause_reason = None
            await record_audit_event(
                session,
                organization_id=ctx.organization_id,
                execution_id=ctx.execution_id,
                event_type=EVENT_EXECUTION_RESUMED,
                message=(
                    f"Checkpoint resumed past action_approval_gate ({verified.status}) "
                    f"via approval {verified.id}."
                ),
                details={"approval_id": str(verified.id), "decision": verified.status},
            )
            await session.commit()
            verified_status = verified.status
            verified_reason = verified.decision_reason
            verified_id = verified.id
    else:
        verified_status = ApprovalStatus.APPROVED.value
        verified_reason = None
        verified_id = pre_approved_id

    if verified_status == ApprovalStatus.APPROVED.value:
        approved_recs = [
            {**r, "approval_status": RecommendationApprovalStatus.APPROVED.value} for r in recs
        ]
        return {
            "action_gate_outcome": "approved",
            "recommendations": approved_recs,
            "pending_approval_id": None,
            "active_approval_type": None,
            "gate_decisions": {
                "action_approval_gate": {
                    "approval_id": str(verified_id),
                    "decision": "approved",
                    "actions_authorized": len(actions),
                }
            },
        }

    rejected_recs = [
        {**r, "approval_status": RecommendationApprovalStatus.REJECTED.value} for r in recs
    ]
    note = (
        f"Consequential actions/recommendations rejected by human reviewer "
        f"({_sanitize_error_message(verified_reason) or 'declined'}); "
        "read-only research synthesis preserved with zero external actions executed."
    )
    return {
        "action_gate_outcome": "rejected",
        "consequential_actions": [],
        "recommendations": rejected_recs,
        "pending_approval_id": None,
        "active_approval_type": None,
        "warnings": [note],
        "gate_decisions": {
            "action_approval_gate": {
                "approval_id": str(verified_id),
                "decision": "rejected",
                "actions_blocked": len(actions),
            }
        },
    }
