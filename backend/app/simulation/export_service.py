"""Deterministic JSON and publication-grade PDF exporter for Phase 7 simulation runs."""

from __future__ import annotations

from io import BytesIO
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.simulation.schemas import SimulationRunOut
from app.strategic_intelligence.pdf_renderer import _build_styles, _NumberedCanvas, _safe


def render_simulation_json(run: SimulationRunOut) -> str:
    """Export canonical reproducible simulation run payload preserving Decimal strings."""
    return run.model_dump_json(indent=2)


def render_simulation_pdf(run: SimulationRunOut) -> bytes:
    """Render an auditable multi-section PDF simulation brief cleanly separated from engine math."""
    styles = _build_styles()
    buf = BytesIO()
    title_label = run.scenario_name or f"Simulation Run {str(run.id)[:8]}"
    doc = SimpleDocTemplate(
        buf,
        pagesize=LETTER,
        leftMargin=0.65 * inch,
        rightMargin=0.65 * inch,
        topMargin=0.72 * inch,
        bottomMargin=0.72 * inch,
        title=f"CompeteX Simulation: {title_label}",
        author="CompeteX AI Simulation Engine",
    )

    story: list[Any] = []
    story.append(Paragraph(_safe(title_label), styles["title"]))
    story.append(Spacer(1, 4))

    meta_rows = [
        [
            "Run ID",
            str(run.id),
            "Scenario Type",
            run.scenario_type.value if run.scenario_type else "—",
        ],
        ["Organization ID", str(run.organization_id), "Status", run.status.value],
        [
            "Calculation Ver.",
            run.calculation_version,
            "Completed (UTC)",
            run.completed_at.isoformat() if run.completed_at else "—",
        ],
        [
            "Confidence",
            f"{run.confidence_score:.0%} ({run.confidence_tier})"
            if run.confidence_score is not None
            else "N/A",
            "Target Currency",
            run.baseline_snapshot.target_currency
            or run.baseline_snapshot.observed_currency
            or "Native",
        ],
    ]
    meta_tbl = Table(meta_rows, colWidths=[1.15 * inch, 2.35 * inch, 1.2 * inch, 2.35 * inch])
    meta_tbl.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
                ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#E2E8F0")),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(meta_tbl)
    story.append(Spacer(1, 8))

    disclaimer = (
        "Conditional Simulation Estimate: Calculated metrics depend strictly on observed baseline "
        "records and explicitly attributed user assumptions. Hypothetical outputs do not prove or "
        "forecast actual sales volume, demand elasticity, conversion, or market share."
    )
    notice_tbl = Table(
        [[Paragraph(f"<b>Methodology Notice:</b> {_safe(disclaimer)}", styles["body"])]],
        colWidths=[7.05 * inch],
    )
    notice_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#EFF6FF")),
                ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#93C5FD")),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(notice_tbl)
    story.append(Spacer(1, 8))

    # 1. Explanation / Summary
    story.append(Paragraph("Simulation Summary & Interpretation", styles["h2"]))
    if run.ai_interpretation:
        story.append(Paragraph(_safe(run.ai_interpretation.summary), styles["body"]))
        if run.ai_interpretation.fallback_note:
            story.append(
                Paragraph(f"<i>{_safe(run.ai_interpretation.fallback_note)}</i>", styles["meta"])
            )
    else:
        story.append(Paragraph("No narrative interpretation attached.", styles["body"]))

    # 2. Baseline Facts vs User Assumptions
    story.append(Paragraph("Baseline Observations vs. User Assumptions", styles["h2"]))
    bl = run.baseline_snapshot
    story.append(
        Paragraph(
            _safe(
                f"Product: {bl.product_title or 'Custom Scope'} | Observed Price: "
                f"{bl.observed_price or 'Unavailable'} {bl.observed_currency or ''} | "
                f"Validated Peers: {bl.validated_peer_count} (Freshness: {bl.data_freshness})"
            ),
            styles["body"],
        )
    )
    if run.assumptions_snapshot:
        assump_data = [["Key", "Value", "Source Type", "Reference"]]
        for a in run.assumptions_snapshot:
            val_txt = f"{a.assumption_value} {a.currency or a.unit or ''}".strip()
            assump_data.append(
                [
                    Paragraph(_safe(a.assumption_key), styles["cell"]),
                    Paragraph(_safe(val_txt), styles["cell"]),
                    Paragraph(_safe(a.source_type.value), styles["cell"]),
                    Paragraph(_safe(a.source_reference or "—"), styles["cell"]),
                ]
            )
        atbl = Table(
            assump_data, colWidths=[1.6 * inch, 1.5 * inch, 1.35 * inch, 2.6 * inch], repeatRows=1
        )
        atbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, 0), 8),
                    (
                        "ROWBACKGROUNDS",
                        (0, 1),
                        (-1, -1),
                        [colors.white, colors.HexColor("#F8FAFC")],
                    ),
                    ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                    ("INNERGRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#E2E8F0")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]
            )
        )
        story.append(atbl)

    # 3. Deterministic Results Table
    story.append(Paragraph("Calculated Outcomes & Unavailable Guards", styles["h2"]))
    if run.results:
        res_data = [["Metric", "Baseline", "Simulated", "Delta (%)", "Status / Rounding"]]
        for r in run.results:
            unit_lbl = r.currency or r.unit or ""
            base_s = (
                f"{r.baseline_value} {unit_lbl}".strip() if r.baseline_value is not None else "—"
            )
            sim_s = (
                f"{r.simulated_value} {unit_lbl}".strip()
                if r.simulated_value is not None
                else (r.display_value or "Unavailable")
            )
            delta_s = (
                f"{r.difference_value or '—'} ({r.percentage_difference}%)"
                if r.percentage_difference is not None
                else (r.difference_value or "—")
            )
            status_s = f"{r.value_status.value} · {r.rounding_policy or 'exact'}"
            res_data.append(
                [
                    Paragraph(_safe(r.metric_label), styles["cell"]),
                    Paragraph(_safe(base_s), styles["cell"]),
                    Paragraph(_safe(sim_s), styles["cell"]),
                    Paragraph(_safe(delta_s), styles["cell"]),
                    Paragraph(_safe(status_s), styles["cell"]),
                ]
            )
        rtbl = Table(
            res_data,
            colWidths=[1.85 * inch, 1.15 * inch, 1.45 * inch, 1.2 * inch, 1.4 * inch],
            repeatRows=1,
        )
        rtbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, 0), 8),
                    (
                        "ROWBACKGROUNDS",
                        (0, 1),
                        (-1, -1),
                        [colors.white, colors.HexColor("#F8FAFC")],
                    ),
                    ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                    ("INNERGRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#E2E8F0")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]
            )
        )
        story.append(rtbl)

    # 4. FX Provenance & Confidence Limitations
    if run.fx_provenance:
        story.append(Paragraph("FX Provenance (Frankfurter API v2 / Configured FX)", styles["h2"]))
        for fx in run.fx_provenance[:8]:
            story.append(
                Paragraph(
                    _safe(
                        f"• {fx.label or 'FX'}: {fx.original_amount} {fx.original_currency} -> "
                        f"{fx.converted_amount or 'Unavailable'} {fx.target_currency} "
                        f"(Rate: {fx.exchange_rate or 'N/A'}, Date: {fx.observation_date or 'N/A'}"
                        f", Source: {fx.fx_source or 'N/A'}, Policy: {fx.fallback_policy})"
                    ),
                    styles["bullet"],
                )
            )

    story.append(Paragraph("Confidence Breakdown, Warnings & Evidence References", styles["h2"]))
    if run.warnings:
        for w in run.warnings:
            story.append(Paragraph(_safe(f"Warning: {w}"), styles["bullet"]))
    else:
        story.append(Paragraph("No confidence warnings emitted.", styles["bullet"]))

    for lim in bl.limitations[:8]:
        story.append(Paragraph(_safe(f"Limitation: {lim}"), styles["meta"]))

    if bl.evidence_refs:
        ev_data = [["Entity", "Label", "Source Reference"]]
        for ev in bl.evidence_refs[:16]:
            ev_data.append(
                [
                    Paragraph(_safe(ev.entity_type), styles["cell"]),
                    Paragraph(_safe(ev.label[:90]), styles["cell"]),
                    Paragraph(_safe(ev.source_url or ev.entity_id), styles["cell"]),
                ]
            )
        etbl = Table(ev_data, colWidths=[1.15 * inch, 2.55 * inch, 3.35 * inch], repeatRows=1)
        etbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E293B")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, 0), 8),
                    (
                        "ROWBACKGROUNDS",
                        (0, 1),
                        (-1, -1),
                        [colors.white, colors.HexColor("#F8FAFC")],
                    ),
                    ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                    ("INNERGRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#E2E8F0")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]
            )
        )
        story.append(Spacer(1, 6))
        story.append(etbl)

    doc.build(
        story,
        canvasmaker=lambda *args, **kwargs: _NumberedCanvas(
            *args, report_title=f"Simulation: {title_label}", **kwargs
        ),
    )
    return buf.getvalue()
