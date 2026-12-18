"""Isolated JSON & ReportLab PDF export builder for Phase 10 AutonomousResearchReport."""

from __future__ import annotations

import json
import re
from io import BytesIO
from typing import Any

from reportlab.lib.pagesizes import LETTER
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from app.strategic_intelligence.pdf_renderer import (
    _build_styles,
    _NumberedCanvas,
    _safe,
    _styled_table,
)


def safe_export_filename(title: str, report_id: str) -> str:
    """Build a sanitized ASCII Content-Disposition base filename."""
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", title.lower()).strip("_")[:48]
    short_id = str(report_id)[:8]
    return f"competex_autonomous_{cleaned or 'report'}_{short_id}"


def build_autonomous_report_json_payload(bundle: dict[str, Any]) -> str:
    """Serialize consolidated report, findings, provenance, recommendations, & approvals cleanly."""
    report = bundle["report"]
    payload = {
        "report": {
            "id": str(report.id),
            "organization_id": str(report.organization_id),
            "autonomous_project_id": str(report.autonomous_project_id),
            "execution_id": str(report.execution_id),
            "title": report.title,
            "executive_summary": report.executive_summary,
            "methodology": report.methodology,
            "taxonomy_counts": {
                "OBSERVED_FACT": int(report.fact_count),
                "CALCULATED_RESULT": int(report.calculated_count),
                "ASSUMPTION": int(report.assumption_count),
                "AI_INTERPRETATION": int(report.interpretation_count),
            },
            "sections": dict(report.sections_json or {}),
            "limitations": list(report.limitations_json or []),
            "confidence_breakdown": dict(report.confidence_breakdown or {}),
            "created_at": report.created_at.isoformat(),
        },
        "objective": bundle.get("objective_summary"),
        "markets": bundle.get("markets") or [],
        "findings": bundle.get("findings") or [],
        "evidence_links": bundle.get("evidence_links") or [],
        "recommendations": bundle.get("recommendations") or [],
        "approvals": bundle.get("approvals") or [],
    }
    return json.dumps(payload, indent=2, default=str)


def render_autonomous_report_pdf(bundle: dict[str, Any]) -> bytes:
    """Render an AutonomousResearchReport bundle into a paginated ReportLab executive PDF."""
    report = bundle["report"]
    findings: list[dict[str, Any]] = list(bundle.get("findings") or [])
    evidence_links: list[dict[str, Any]] = list(bundle.get("evidence_links") or [])
    recommendations: list[dict[str, Any]] = list(bundle.get("recommendations") or [])
    approvals: list[dict[str, Any]] = list(bundle.get("approvals") or [])
    markets: list[str] = list(bundle.get("markets") or [])

    styles = _build_styles()
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=LETTER,
        leftMargin=0.65 * inch,
        rightMargin=0.65 * inch,
        topMargin=0.78 * inch,
        bottomMargin=0.75 * inch,
        title=report.title[:120],
        author="CompeteX AI Autonomous Decision Engine",
    )

    story: list[Any] = []
    story.append(Paragraph(_safe(report.title), styles["title"]))
    meta_parts = [
        f"Report ID: {report.id}",
        f"Execution ID: {report.execution_id}",
        f"Generated UTC: {report.created_at.isoformat()}",
        f"Markets: {', '.join(markets) if markets else 'Not specified'}",
    ]
    story.append(Paragraph(_safe(" | ".join(meta_parts)), styles["meta"]))
    story.append(Spacer(1, 10))

    story.append(Paragraph("Executive Summary", styles["h2"]))
    story.append(Paragraph(_safe(report.executive_summary), styles["body"]))

    if bundle.get("objective_summary"):
        story.append(Paragraph("Research Objective & Scope", styles["h2"]))
        story.append(Paragraph(_safe(bundle["objective_summary"]), styles["body"]))

    story.append(Paragraph("Evidence Taxonomy & Verification Counts", styles["h2"]))
    tax_rows = [
        ["OBSERVED_FACT", str(report.fact_count), "Directly anchored source/DB records"],
        [
            "CALCULATED_RESULT",
            str(report.calculated_count),
            "Deterministic Phase 4/6/7/9 calculations",
        ],
        ["ASSUMPTION", str(report.assumption_count), "Explicit boundaries & unavailable notices"],
        ["AI_INTERPRETATION", str(report.interpretation_count), "Non-factual LLM framing only"],
    ]
    story.append(
        _styled_table(
            ["Classification", "Verified Count", "Epistemic Boundary"],
            tax_rows,
            [1.6 * inch, 1.1 * inch, 4.5 * inch],
            styles,
        )
    )

    story.append(Paragraph("Methodology & Confidence", styles["h2"]))
    story.append(Paragraph(_safe(report.methodology), styles["body"]))
    conf = dict(report.confidence_breakdown or {})
    if conf:
        conf_line = "; ".join(f"{k}: {v}" for k, v in list(conf.items())[:8])
        story.append(Paragraph(_safe(f"Confidence Metrics: {conf_line}"), styles["meta"]))

    story.append(Paragraph("Domain Findings (Verified & Reviewed)", styles["h2"]))
    if findings:
        f_rows = [
            [
                f.get("finding_category", "-"),
                f.get("classification", "-"),
                f.get("title", "-")[:75],
                f"{f.get('confidence_score', '-')} ({f.get('qa_status', '-')})",
            ]
            for f in findings[:30]
        ]
        story.append(
            _styled_table(
                ["Category", "Class", "Finding Title", "Confidence / QA"],
                f_rows,
                [0.95 * inch, 1.35 * inch, 3.6 * inch, 1.3 * inch],
                styles,
            )
        )
    else:
        story.append(Paragraph("No domain findings persisted for this execution.", styles["body"]))

    story.append(Paragraph("Strategic Recommendations", styles["h2"]))
    if recommendations:
        r_rows = [
            [
                r.get("priority", "-"),
                r.get("title", "-")[:68],
                r.get("action_summary", "-")[:130],
                f"{r.get('approval_status', '-')} / conf={r.get('confidence_score', '-')}",
            ]
            for r in recommendations[:20]
        ]
        story.append(
            _styled_table(
                ["Priority", "Recommendation", "Proposed Action", "Status / Conf"],
                r_rows,
                [0.75 * inch, 2.0 * inch, 2.95 * inch, 1.5 * inch],
                styles,
            )
        )
    else:
        story.append(
            Paragraph("No actionable recommendations produced under current scope.", styles["body"])
        )

    story.append(Paragraph("Provenance & Evidence Anchors", styles["h2"]))
    if evidence_links:
        ev_rows = [
            [
                lk.get("connector_key") or lk.get("source_type") or "-",
                lk.get("source_url") or lk.get("evidence_excerpt") or "Persisted entity ID",
                f"{lk.get('market_code') or '-'} / {lk.get('currency_code') or '-'}",
                str(lk.get("collected_at") or "-")[:19],
            ]
            for lk in evidence_links[:25]
        ]
        story.append(
            _styled_table(
                ["Source", "URL / Excerpt", "Market / Currency", "Collected UTC"],
                ev_rows,
                [1.3 * inch, 3.4 * inch, 1.2 * inch, 1.3 * inch],
                styles,
            )
        )
    else:
        story.append(
            Paragraph("No external evidence links attached to this execution.", styles["body"])
        )

    if approvals:
        story.append(Paragraph("Human Approval Decision History", styles["h2"]))
        ap_rows = [
            [
                a.get("approval_type", "-"),
                a.get("status", "-"),
                a.get("summary", "-")[:110],
                a.get("decision_reason") or "-",
            ]
            for a in approvals[:15]
        ]
        story.append(
            _styled_table(
                ["Gate Type", "Status", "Summary", "Decision Rationale"],
                ap_rows,
                [1.35 * inch, 0.9 * inch, 2.75 * inch, 2.2 * inch],
                styles,
            )
        )

    story.append(Paragraph("Data Coverage & Limitations", styles["h2"]))
    limitations = list(report.limitations_json or [])
    if limitations:
        for item in limitations[:20]:
            story.append(Paragraph(_safe(f"• {item}"), styles["bullet"]))
    else:
        story.append(
            Paragraph("• No explicit data gaps or warnings flagged by QA.", styles["bullet"])
        )

    doc.build(
        story,
        canvasmaker=lambda *args, **kwargs: _NumberedCanvas(
            *args, report_title=report.title, **kwargs
        ),
    )
    return buf.getvalue()
