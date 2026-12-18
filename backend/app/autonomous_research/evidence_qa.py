"""Agent 8 — Evidence & Quality Assurance: provenance, contradictions, numeric & claim audit."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any
from urllib.parse import urlparse
from uuid import UUID

from app.autonomous_research.agent_registry import PARALLEL_RESEARCH_AGENT_KEYS
from app.autonomous_research.runtime import (
    AutonomousAgentRuntime,
    run_tracked_agent,
)
from app.models.agent_research import QAStatus
from app.models.autonomous_research import EvidenceClassification
from app.strategic_intelligence.interpreter import _UNSUPPORTED_CLAIM_RE

PHASE10_UNSUPPORTED_CLAIM_RE = re.compile(
    r"\b(conversion\s+rate|projected\s+demand|demand\s+forecast|forecasted\s+demand|"
    r"estimated\s+demand|predicted\s+revenue|total\s+revenue|guaranteed\s+return|"
    r"expected\s+roi)\b",
    re.IGNORECASE,
)


def has_unsupported_business_claim(text: str) -> bool:
    """Detect hallucinated market-share, revenue, demand, conversion, sales, or ROI claims."""
    return bool(_UNSUPPORTED_CLAIM_RE.search(text) or PHASE10_UNSUPPORTED_CLAIM_RE.search(text))


def _has_real_provenance_anchor(link: dict[str, Any]) -> bool:
    """Verify link contains at least one concrete DB entity or external HTTP(S) source."""
    if any(
        link.get(k)
        for k in (
            "raw_evidence_id",
            "price_observation_id",
            "review_observation_id",
            "forecast_run_id",
            "simulation_run_id",
            "product_id",
            "competitor_id",
        )
    ):
        return True
    url = str(link.get("source_url") or "").strip()
    if not url:
        return False
    parsed = urlparse(url)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


async def run_evidence_qa_agent(
    state: dict[str, Any],
    runtime: AutonomousAgentRuntime,
    *,
    pass_number: int = 1,
) -> dict[str, Any]:
    """Audit provenance, tenant entity ownership, contradictions, and numeric accuracy."""
    agent_key = "evidence_qa"
    node_name = "qa_gate_1" if pass_number == 1 else "qa_gate_2"

    async def _run(_run_id: UUID) -> dict[str, Any]:
        findings = [dict(f) for f in (state.get("findings") or [])]
        links = [dict(ev) for ev in (state.get("evidence_links") or [])]
        recommendations = [dict(r) for r in (state.get("recommendations") or [])]

        links_by_finding: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for lk in links:
            fref = lk.get("finding_ref")
            if fref:
                links_by_finding[str(fref)].append(lk)

        prod_ids = sorted({str(lk["product_id"]) for lk in links if lk.get("product_id")})
        price_ids = sorted(
            {str(lk["price_observation_id"]) for lk in links if lk.get("price_observation_id")}
        )
        sim_ids = sorted(
            {
                str(x)
                for x in (
                    [lk.get("simulation_run_id") for lk in links]
                    + [r.get("simulation_run_id") for r in recommendations]
                )
                if x
            }
        )
        fc_ids = sorted(
            {
                str(x)
                for x in (
                    [lk.get("forecast_run_id") for lk in links]
                    + [r.get("forecast_run_id") for r in recommendations]
                )
                if x
            }
        )

        verified_entities = await runtime.invoke_tool(
            agent_key,
            "verify_evidence_records",
            product_ids=prod_ids,
            price_observation_ids=price_ids,
        )
        valid_products = set(verified_entities.get("valid_product_ids") or [])
        sim_map = await runtime.invoke_tool(
            agent_key, "verify_simulation_results", simulation_run_ids=sim_ids
        )
        fc_map = await runtime.invoke_tool(
            agent_key, "verify_forecast_runs", forecast_run_ids=fc_ids
        )

        rejected_refs: list[str] = []
        contradictions: list[tuple[str, str]] = []
        by_product_claim: dict[str, dict[str, Any]] = {}

        audited_findings: list[dict[str, Any]] = []
        for f in findings:
            fref = str(f.get("finding_ref") or "")
            classification = str(f.get("classification") or "")
            f_links = links_by_finding.get(fref, [])
            claim_text = str(f.get("claim_text") or "")

            # Reject cross-tenant / missing product references cleanly
            bad_prod = any(
                lk.get("product_id") and str(lk["product_id"]) not in valid_products
                for lk in f_links
            )
            if bad_prod:
                f["qa_status"] = QAStatus.REJECTED.value
                f["qa_notes"] = "Rejected: referenced product missing from tenant scope."
                rejected_refs.append(fref)
                audited_findings.append(f)
                continue

            # OBSERVED_FACT requires at least one concrete provenance anchor
            if classification == EvidenceClassification.OBSERVED_FACT.value and not any(
                _has_real_provenance_anchor(lk) for lk in f_links
            ):
                f["qa_status"] = QAStatus.REJECTED.value
                f["qa_notes"] = "Rejected MISSING_EVIDENCE_LINK for OBSERVED_FACT."
                rejected_refs.append(fref)
                audited_findings.append(f)
                continue

            # Reject fabricated market-share / revenue / conversion / demand / ROI hallucinations
            if has_unsupported_business_claim(claim_text):
                f["qa_status"] = QAStatus.REJECTED.value
                f["qa_notes"] = "Rejected unsupported demand/revenue/market-share claim."
                rejected_refs.append(fref)
                audited_findings.append(f)
                continue

            # Verify SimulationRun existence if cited
            cited_sims = [
                str(lk["simulation_run_id"]) for lk in f_links if lk.get("simulation_run_id")
            ]
            if any(sid not in sim_map for sid in cited_sims):
                f["qa_status"] = QAStatus.REJECTED.value
                f["qa_notes"] = "Rejected: cited Phase 7 simulation_run_id not verified in DB."
                rejected_refs.append(fref)
                audited_findings.append(f)
                continue

            # Verify ForecastRun if cited and confirm not fabricated when blocked
            cited_fcs = [str(lk["forecast_run_id"]) for lk in f_links if lk.get("forecast_run_id")]
            if any(fid not in fc_map for fid in cited_fcs):
                f["qa_status"] = QAStatus.REJECTED.value
                f["qa_notes"] = "Rejected: cited Phase 9 forecast_run_id not verified in DB."
                rejected_refs.append(fref)
                audited_findings.append(f)
                continue

            # Simple contradiction detection across findings citing the same product price
            payload = dict(f.get("structured_payload") or {})
            pid = payload.get("product_id")
            if pid and f.get("finding_category") == "pricing" and payload.get("latest_price"):
                prev = by_product_claim.get(str(pid))
                if (
                    prev
                    and prev.get("price") != payload.get("latest_price")
                    and prev.get("currency") == payload.get("currency_code")
                ):
                    f["contradicts_finding_ref"] = prev["finding_ref"]
                    contradictions.append((fref, prev["finding_ref"]))
                else:
                    by_product_claim[str(pid)] = {
                        "finding_ref": fref,
                        "price": payload.get("latest_price"),
                        "currency": payload.get("currency_code"),
                    }

            if f.get("qa_status") == QAStatus.NEEDS_REVIEW.value and not payload.get(
                "needs_human_review"
            ):
                # Preserve needs_review for uncertain matches; otherwise verify grounded items
                f["qa_status"] = QAStatus.VERIFIED.value

            if f.get("freshness_status") == "stale":
                score = max(0.25, float(f.get("confidence_score") or 0.5) - 0.15)
                f["confidence_score"] = f"{score:.3f}"
                f["qa_notes"] = (
                    (f.get("qa_notes") or "") + " Marked stale; confidence reduced."
                ).strip()

            audited_findings.append(f)

        # Audit recommendations on Pass 2 (and any existing on Pass 1)
        valid_finding_refs = {
            str(f.get("finding_ref"))
            for f in audited_findings
            if f.get("qa_status") != QAStatus.REJECTED.value
        }
        audited_recs: list[dict[str, Any]] = []
        for rec in recommendations:
            sim_id = rec.get("simulation_run_id")
            sim_ok = sim_id is None or str(sim_id) in sim_map
            text_blob = f"{rec.get('action_summary', '')} {rec.get('rationale', '')}"
            unsupported = has_unsupported_business_claim(text_blob)
            has_supporting = any(
                str(ref) in valid_finding_refs for ref in (rec.get("supporting_finding_refs") or [])
            )
            if not sim_ok or unsupported or not has_supporting:
                rec["qa_status"] = QAStatus.REJECTED.value
                rec["approval_status"] = "rejected"
            else:
                # Verify simulated_price matches Phase 7 DB calculation cleanly
                assump = dict(rec.get("assumptions_json") or {})
                expected_sim = assump.get("simulated_price")
                if sim_id and expected_sim is not None:
                    db_metrics = (sim_map.get(str(sim_id)) or {}).get("metrics") or {}
                    db_prop = (db_metrics.get("proposed_price") or {}).get("simulated")
                    if db_prop is not None and str(db_prop) != str(expected_sim):
                        rec["qa_status"] = QAStatus.REJECTED.value
                        rec["approval_status"] = "rejected"
                    else:
                        rec["qa_status"] = QAStatus.VERIFIED.value
                else:
                    rec["qa_status"] = QAStatus.VERIFIED.value
            audited_recs.append(rec)

        # Bounded retry evaluation on Pass 1 only
        retry_count = int(state.get("retry_count") or 0)
        max_retries = int(state.get("max_retries") or runtime.budget_tracker.budget.max_retries)
        retry_targets: list[str] = []
        if pass_number == 1 and retry_count < max_retries:
            node_statuses = dict(state.get("node_statuses") or {})
            selected = set(state.get("selected_agents") or [])
            failed_branches = [
                k
                for k in PARALLEL_RESEARCH_AGENT_KEYS
                if k in selected
                and node_statuses.get(
                    {
                        "product_intelligence": "product",
                        "pricing_intelligence": "pricing",
                        "customer_intelligence": "customer",
                        "market_intelligence": "market",
                    }[k]
                )
                == "failed"
            ]
            if failed_branches:
                await runtime.budget_tracker.consume_retry()
                retry_targets = [
                    {
                        "product_intelligence": "product",
                        "pricing_intelligence": "pricing",
                        "customer_intelligence": "customer",
                        "market_intelligence": "market",
                    }[k]
                    for k in failed_branches
                ]
                retry_count += 1

        verified_cnt = sum(
            1 for f in audited_findings if f.get("qa_status") != QAStatus.REJECTED.value
        )
        return {
            "findings": audited_findings,
            "recommendations": audited_recs,
            "qa_pass_count": pass_number,
            "retry_count": retry_count,
            "retry_targets": retry_targets,
            "qa_output": {
                "pass_number": pass_number,
                "total_findings": len(audited_findings),
                "verified_or_accepted": verified_cnt,
                "rejected_count": len(rejected_refs),
                "rejected_refs": rejected_refs,
                "contradictions_count": len(contradictions),
                "retry_targets": retry_targets,
            },
            "_output_summary": {
                "pass_number": pass_number,
                "verified_findings": verified_cnt,
                "rejected_findings": len(rejected_refs),
                "retry_targets": retry_targets,
            },
        }

    return await run_tracked_agent(
        runtime,
        state,
        agent_key=agent_key,
        node_name=node_name,
        attempt_number=pass_number,
        current_task=f"Auditing evidence provenance and calculations (QA pass {pass_number})",
        allow_partial_failure=False,
        coro_fn=_run,
    )
