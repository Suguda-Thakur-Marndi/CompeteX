"""Isolated PDF renderer formatting ExecutiveReportOut into publication-grade PDF briefs."""

from __future__ import annotations

from io import BytesIO
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.strategic_intelligence.schemas import ExecutiveReportOut

_NAVY = colors.HexColor("#0F172A")
_SLATE = colors.HexColor("#334155")
_MUTED = colors.HexColor("#64748B")
_BORDER = colors.HexColor("#CBD5E1")
_SURFACE = colors.HexColor("#F8FAFC")
_ACCENT = colors.HexColor("#1D4ED8")
_CALLOUT_BG = colors.HexColor("#EFF6FF")


class _NumberedCanvas(Canvas):
    """Two-pass ReportLab canvas rendering running headers and accurate 'Page X of Y' footers."""

    def __init__(
        self, *args: Any, report_title: str = "CompeteX AI Executive Brief", **kwargs: Any
    ):
        super().__init__(*args, **kwargs)
        self._saved_page_states: list[dict[str, Any]] = []
        self._report_title = report_title[:68]

    def showPage(self) -> None:  # noqa: N802 (ReportLab Canvas API name)
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        total_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_chrome(total_pages)
            super().showPage()
        super().save()

    def _draw_chrome(self, total_pages: int) -> None:
        width, height = LETTER
        page_num = self.getPageNumber()
        self.saveState()
        self.setStrokeColor(_BORDER)
        self.setLineWidth(0.6)

        # Header rule
        self.line(0.65 * inch, height - 0.55 * inch, width - 0.65 * inch, height - 0.55 * inch)
        self.setFont("Helvetica", 8)
        self.setFillColor(_MUTED)
        self.drawString(0.65 * inch, height - 0.45 * inch, "CompeteX AI · Strategic Intelligence")
        self.drawRightString(width - 0.65 * inch, height - 0.45 * inch, self._report_title)

        # Footer rule + exact Page X of Y
        self.line(0.65 * inch, 0.58 * inch, width - 0.65 * inch, 0.58 * inch)
        self.drawString(
            0.65 * inch,
            0.40 * inch,
            "Evidence-backed competitive decision support · No fabricated projections",
        )
        self.drawRightString(
            width - 0.65 * inch,
            0.40 * inch,
            f"Page {page_num} of {total_pages}",
        )
        self.restoreState()


def _safe(value: Any, *, default: str = "") -> str:
    """XML-escape arbitrary text cleanly so ReportLab Paragraph never fails on &, <, or >."""
    if value is None:
        return escape(default)
    text = str(value).strip()
    return escape(text if text else default)


def _build_styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle(
            "ReportTitle",
            parent=base["Heading1"],
            fontName="Helvetica-Bold",
            fontSize=18,
            leading=22,
            textColor=_NAVY,
            spaceAfter=6,
        ),
        "meta": ParagraphStyle(
            "ReportMeta",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=8.5,
            leading=12,
            textColor=_SLATE,
        ),
        "h2": ParagraphStyle(
            "SectionHeading",
            parent=base["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=12,
            leading=16,
            textColor=_NAVY,
            spaceBefore=12,
            spaceAfter=6,
        ),
        "body": ParagraphStyle(
            "BodyTextSafe",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=9.2,
            leading=13.5,
            textColor=_SLATE,
            spaceAfter=4,
        ),
        "bullet": ParagraphStyle(
            "BulletSafe",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=8.8,
            leading=12.5,
            leftIndent=12,
            textColor=_SLATE,
            spaceAfter=3,
        ),
        "cell": ParagraphStyle(
            "TableCell",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=8.0,
            leading=10.5,
            textColor=_SLATE,
        ),
        "cell_bold": ParagraphStyle(
            "TableCellBold",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=8.0,
            leading=10.5,
            textColor=_NAVY,
        ),
        "header_cell": ParagraphStyle(
            "TableHeaderCell",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=8.0,
            leading=10.5,
            textColor=colors.white,
        ),
    }


def _styled_table(
    headers: list[str],
    rows: list[list[Any]],
    col_widths: list[float],
    styles: dict[str, ParagraphStyle],
) -> Table:
    header_row = [Paragraph(_safe(h), styles["header_cell"]) for h in headers]
    body_rows = [[Paragraph(_safe(cell), styles["cell"]) for cell in row] for row in rows]
    tbl = Table([header_row, *body_rows], colWidths=col_widths, repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), _NAVY),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, _SURFACE]),
                ("GRID", (0, 0), (-1, -1), 0.4, _BORDER),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    return tbl


class ExecutivePdfRenderer:
    """Renders persisted ExecutiveReportOut documents into paginated PDF bytes."""

    def render(self, report: ExecutiveReportOut) -> bytes:
        """Build a complete, self-contained executive PDF from verified report fields."""
        buffer = BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=LETTER,
            leftMargin=0.65 * inch,
            rightMargin=0.65 * inch,
            topMargin=0.72 * inch,
            bottomMargin=0.72 * inch,
            title=report.title,
            author="CompeteX AI",
        )
        styles = _build_styles()
        sections = report.sections if isinstance(report.sections, dict) else {}
        usable_w = LETTER[0] - 1.3 * inch
        story: list[Any] = []

        # 1. Cover / Scope Metadata
        story.append(Paragraph(_safe(report.title), styles["title"]))
        scope_label = report.country_code or "All Monitored Markets"
        curr_label = report.target_currency or "Native Currencies"
        mode_label = (
            f"Deterministic + AI ({report.ai_provider or 'configured'}"
            f"{'/' + report.ai_model if report.ai_model else ''})"
            if report.ai_enhanced
            else "100% Deterministic Engine"
        )
        meta_rows = [
            ["Organization ID", str(report.organization_id), "Report Type", report.report_type],
            ["Market Scope", scope_label, "Currency Scope", curr_label],
            [
                "Window",
                f"{report.window_days} days",
                "Generated (UTC)",
                report.generated_at.isoformat(),
            ],
            [
                "Confidence",
                f"{round(report.overall_confidence * 100)}%",
                "Synthesis Mode",
                mode_label,
            ],
        ]
        meta_table = Table(
            [
                [
                    Paragraph(_safe(r[0]), styles["cell_bold"]),
                    Paragraph(_safe(r[1]), styles["cell"]),
                    Paragraph(_safe(r[2]), styles["cell_bold"]),
                    Paragraph(_safe(r[3]), styles["cell"]),
                ]
                for r in meta_rows
            ],
            colWidths=[1.1 * inch, 2.4 * inch, 1.2 * inch, usable_w - 4.7 * inch],
        )
        meta_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), _SURFACE),
                    ("GRID", (0, 0), (-1, -1), 0.4, _BORDER),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        story.extend([meta_table, Spacer(1, 10)])

        # 2. Executive Summary Callout
        story.append(Paragraph("Executive Summary", styles["h2"]))
        summary_box = Table(
            [[Paragraph(_safe(report.executive_summary), styles["body"])]],
            colWidths=[usable_w],
        )
        summary_box.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), _CALLOUT_BG),
                    ("LINEBEFORE", (0, 0), (0, -1), 3.0, _ACCENT),
                    ("TOPPADDING", (0, 0), (-1, -1), 8),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                    ("LEFTPADDING", (0, 0), (-1, -1), 10),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ]
            )
        )
        story.extend([summary_box, Spacer(1, 8)])

        # 3. Strategic Recommendations
        story.append(Paragraph("Strategic Recommendations", styles["h2"]))
        recs = sections.get("recommendations") or []
        if not recs:
            story.append(
                Paragraph(
                    "No prioritized strategic recommendations in current scope.", styles["body"]
                )
            )
        else:
            rec_rows = [
                [
                    f"{str(r.get('priority', '')).upper()} ({r.get('priority_score', '')})",
                    str(r.get("category", "")).replace("_", " "),
                    r.get("title", ""),
                    f"{round(float(r.get('confidence_score') or 0) * 100)}%",
                ]
                for r in recs[:15]
            ]
            story.append(
                _styled_table(
                    ["Priority", "Category", "Recommendation", "Conf."],
                    rec_rows,
                    [1.05 * inch, 1.2 * inch, usable_w - 2.9 * inch, 0.65 * inch],
                    styles,
                )
            )
            for idx, r in enumerate(recs[:10], start=1):
                story.append(
                    Paragraph(
                        f"<b>{idx}. {_safe(r.get('title'))}:</b> {_safe(r.get('summary'))}",
                        styles["bullet"],
                    )
                )
                for fact in (r.get("measured_facts") or [])[:4]:
                    story.append(Paragraph(f"• Fact: {_safe(fact)}", styles["bullet"]))
                if r.get("ai_rationale"):
                    story.append(
                        Paragraph(f"• Context: {_safe(r.get('ai_rationale'))}", styles["bullet"])
                    )

        # 4. Competitor Strengths & Weaknesses
        story.append(Paragraph("Competitor Strengths & Weaknesses", styles["h2"]))
        comps = sections.get("competitor_landscape") or []
        if not comps:
            story.append(Paragraph("No competitor profiles recorded.", styles["body"]))
        else:
            comp_rows = [
                [
                    c.get("competitor_name", ""),
                    "; ".join(c.get("strengths") or []) or "None verified",
                    "; ".join(c.get("weaknesses") or []) or "None verified",
                    str(c.get("unobserved_count", 0)),
                    f"{round(float(c.get('confidence_score') or 0) * 100)}%",
                ]
                for c in comps[:15]
            ]
            story.append(
                _styled_table(
                    ["Competitor", "Verified Strengths", "Verified Weaknesses", "Unobs.", "Conf."],
                    comp_rows,
                    [1.2 * inch, 2.2 * inch, 2.2 * inch, 0.55 * inch, usable_w - 6.15 * inch],
                    styles,
                )
            )

        # 5. Pricing Intelligence
        story.append(Paragraph("Pricing Intelligence & Postures", styles["h2"]))
        pricing = sections.get("pricing_strategy") or []
        if not pricing:
            story.append(Paragraph("No pricing strategy observations available.", styles["body"]))
        else:
            price_rows = [
                [
                    p.get("product_title", ""),
                    str(p.get("strategy_type", "")).replace("_", " "),
                    p.get("original_observed_price") or p.get("current_observed_price", ""),
                    p.get("current_observed_price", ""),
                    p.get("comparison_median_price") or "N/A",
                    (
                        f"{p.get('fx_source')} ({p.get('exchange_rate_used')}, "
                        f"{p.get('exchange_rate_date') or 'latest'})"
                        if p.get("fx_source") and p.get("exchange_rate_used")
                        else (p.get("suggested_range") or "Native / N/A")
                    ),
                ]
                for p in pricing[:18]
            ]
            col_widths = [
                1.5 * inch,
                1.15 * inch,
                0.9 * inch,
                0.9 * inch,
                0.8 * inch,
                usable_w - 5.25 * inch,
            ]
            story.append(
                _styled_table(
                    ["Product", "Posture", "Orig. Price", "Compared", "Median", "FX / Band"],
                    price_rows,
                    col_widths,
                    styles,
                )
            )
            story.append(
                Paragraph(
                    "Conversion Note: Cross-currency comparisons apply Decimal multiplication "
                    "using date-matched Frankfurter API v2 / configured FX reference rates without "
                    "overwriting original merchant currency values.",
                    styles["bullet"],
                )
            )

        # 6. Product Positioning & Feature Gaps
        story.append(Paragraph("Product Positioning & Feature Gaps", styles["h2"]))
        pos_list = sections.get("product_positioning") or []
        if not pos_list:
            story.append(
                Paragraph("No comparable product positioning cohorts available.", styles["body"])
            )
        else:
            for pos in pos_list[:8]:
                shared = ", ".join(pos.get("shared_features") or []) or "None"
                gaps_map = pos.get("explicit_gaps_by_product") or {}
                gap_parts = [
                    f"{pid[:8]}: {', '.join(vals)}" for pid, vals in gaps_map.items() if vals
                ]
                eq_flag = (
                    "Validated Match"
                    if pos.get("is_validated_match")
                    else "Category Fallback (Unmatched)"
                )
                story.append(
                    Paragraph(
                        f"<b>{_safe(pos.get('title'))}</b> [{_safe(eq_flag)}, "
                        f"{round(float(pos.get('equivalence_confidence') or 0) * 100)}% eq.] — "
                        f"Shared: {_safe(shared)} | Explicit gaps: "
                        f"{_safe('; '.join(gap_parts) or 'None reported')}",
                        styles["bullet"],
                    )
                )

        # 7. Customer Needs & Supply-Side Market Opportunities
        story.append(Paragraph("Customer Needs & Market Opportunities", styles["h2"]))
        cn = sections.get("customer_needs") or {}
        if cn:
            cn_status = cn.get("availability_status", "unavailable")
            story.append(
                Paragraph(
                    f"<b>Review Availability:</b> {_safe(cn_status)} | "
                    f"Total reviews: {_safe(cn.get('total_verified_reviews', 0))} "
                    f"(written: {_safe(cn.get('text_reviews_count', 0))}, "
                    f"threshold: {_safe(cn.get('minimum_sample_threshold', 3))})",
                    styles["body"],
                )
            )
            if cn.get("unavailable_reason"):
                story.append(
                    Paragraph(f"• Notice: {_safe(cn.get('unavailable_reason'))}", styles["bullet"])
                )
            if cn.get("sample_size_limitation"):
                story.append(
                    Paragraph(
                        f"• Caveat: {_safe(cn.get('sample_size_limitation'))}", styles["bullet"]
                    )
                )
            for need in (cn.get("needs") or [])[:8]:
                story.append(
                    Paragraph(
                        f"• <b>{_safe(need.get('label'))}</b> ({_safe(need.get('need_type'))}): "
                        f"{_safe(need.get('complaint_count', 0))} complaints, "
                        f"{_safe(need.get('positive_count', 0))} positives",
                        styles["bullet"],
                    )
                )

        opps = sections.get("market_opportunities") or []
        if opps:
            opp_rows = [
                [
                    o.get("title", ""),
                    str(o.get("opportunity_type", "")).replace("_", " "),
                    o.get("country_code") or "All",
                    f"{round(float(o.get('confidence_score') or 0) * 100)}%",
                ]
                for o in opps[:10]
            ]
            story.append(Spacer(1, 4))
            story.append(
                _styled_table(
                    ["Opportunity Signal", "Type", "Market", "Conf."],
                    opp_rows,
                    [2.9 * inch, 1.8 * inch, 0.9 * inch, usable_w - 5.6 * inch],
                    styles,
                )
            )

        # 8. Confidence, Methodology, Data Quality & Limitations
        story.append(Paragraph("Methodology, Data Quality & Limitations", styles["h2"]))
        story.append(Paragraph(f"<b>Methodology:</b> {_safe(report.methodology)}", styles["body"]))
        dq = sections.get("data_quality") or {}
        if isinstance(dq, dict) and dq.get("trust_tier"):
            story.append(
                Paragraph(
                    f"<b>Data Quality Trust:</b> {_safe(dq.get('overall_trust_score'))} "
                    f"({_safe(dq.get('trust_tier'))})",
                    styles["body"],
                )
            )
        for lim in report.limitations or []:
            story.append(Paragraph(f"• {_safe(lim)}", styles["bullet"]))

        # 9. Verified Evidence Appendix
        story.append(Paragraph("Verified Evidence References", styles["h2"]))
        if not report.evidence_refs:
            story.append(
                Paragraph(
                    "No external source evidence URLs attached to this report.", styles["body"]
                )
            )
        else:
            ev_rows = [
                [
                    ev.entity_type,
                    ev.label,
                    ev.source_url or "Database observation record",
                ]
                for ev in report.evidence_refs[:25]
            ]
            story.append(
                _styled_table(
                    ["Entity Type", "Evidence Label", "Source Reference / URL"],
                    ev_rows,
                    [1.2 * inch, 2.5 * inch, usable_w - 3.7 * inch],
                    styles,
                )
            )

        doc.build(
            story,
            canvasmaker=lambda *args, **kwargs: _NumberedCanvas(
                *args, report_title=report.title, **kwargs
            ),
        )
        return buffer.getvalue()
