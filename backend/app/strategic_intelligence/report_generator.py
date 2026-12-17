"""Executive Strategy Report generator (JSON sections, Markdown brief, HTML export)."""

from __future__ import annotations

import html
from typing import Any

from app.strategic_intelligence.evidence import dedup_evidence
from app.strategic_intelligence.schemas import EvidenceItem, StrategicSynthesisBundle


class ExecutiveReportGenerator:
    """Formats verified StrategicSynthesisBundle outputs into structured executive reports."""

    def build(
        self,
        bundle: StrategicSynthesisBundle,
        *,
        title: str | None = None,
        report_type: str = "executive_strategy",
    ) -> dict[str, Any]:
        """Return structured report sections, Markdown content, evidence appendix, and limits."""
        scope_label = bundle.country_code or "All Monitored Markets"
        resolved_title = (
            title.strip()
            if title and title.strip()
            else f"CompeteX Strategic Intelligence Brief — {scope_label} ({bundle.window_days}d)"
        )

        all_ev: list[EvidenceItem] = []
        for comp in bundle.competitor_profiles[:8]:
            all_ev.extend(comp.evidence_refs)
        for ps in bundle.pricing_strategies[:10]:
            all_ev.extend(ps.evidence_refs)
        for rec in bundle.recommendations[:12]:
            all_ev.extend(rec.evidence_refs)
        for opp in bundle.market_opportunities[:8]:
            all_ev.extend(opp.evidence)
        evidence_appendix = dedup_evidence(all_ev, limit=25)

        sections: dict[str, Any] = {
            "scope": {
                "report_type": report_type,
                "country_code": bundle.country_code,
                "target_currency": bundle.target_currency,
                "window_days": bundle.window_days,
                "generated_at": bundle.generated_at.isoformat(),
                "overall_confidence": bundle.overall_confidence.model_dump(mode="json"),
            },
            "competitor_landscape": [
                {
                    "competitor_name": c.competitor_name,
                    "strengths": [s.claim for s in c.strengths],
                    "weaknesses": [w.claim for w in c.weaknesses],
                    "unobserved_count": len(c.unobserved_indicators),
                    "confidence_score": c.confidence.score,
                }
                for c in bundle.competitor_profiles
            ],
            "pricing_strategy": [
                {
                    "product_title": p.product_title,
                    "strategy_type": p.strategy_type.value,
                    "current_observed_price": f"{p.current_observed_price} {p.currency_code}",
                    "original_observed_price": (
                        f"{p.original_observed_price} {p.original_currency_code}"
                        if p.original_observed_price and p.original_currency_code
                        else f"{p.current_observed_price} {p.currency_code}"
                    ),
                    "original_currency_code": p.original_currency_code or p.currency_code,
                    "comparison_median_price": p.comparison_median_price,
                    "suggested_range": (
                        f"{p.suggested_price_low}–{p.suggested_price_high} {p.currency_code}"
                        if p.suggested_price_low and p.suggested_price_high
                        else None
                    ),
                    "fx_source": p.fx_source,
                    "exchange_rate_used": p.exchange_rate_used,
                    "exchange_rate_date": (
                        p.exchange_rate_date.isoformat() if p.exchange_rate_date else None
                    ),
                    "fx_rate_type": p.fx_rate_type,
                    "conversion_methodology": p.fx_conversion_methodology,
                    "rationale": p.rationale,
                    "confidence_score": p.confidence.score,
                }
                for p in bundle.pricing_strategies[:20]
            ],
            "product_positioning": [
                {
                    "title": pos.title,
                    "is_validated_match": pos.is_validated_match,
                    "equivalence_confidence": pos.equivalence_confidence,
                    "shared_features": pos.shared_features,
                    "explicit_gaps_by_product": pos.explicit_gaps_by_product,
                    "recommendations": [
                        r.model_dump(mode="json") for r in pos.positioning_recommendations
                    ],
                }
                for pos in bundle.product_positioning[:10]
            ],
            "customer_needs": bundle.customer_needs.model_dump(mode="json"),
            "market_opportunities": [
                {
                    "title": o.title,
                    "opportunity_type": o.opportunity_type,
                    "country_code": o.country_code,
                    "description": o.description,
                    "confidence_score": o.confidence.score,
                }
                for o in bundle.market_opportunities[:15]
            ],
            "recommendations": [
                {
                    "recommendation_key": r.recommendation_key,
                    "category": r.category.value,
                    "priority": r.priority.value,
                    "priority_score": r.priority_score,
                    "title": r.title,
                    "summary": r.summary,
                    "measured_facts": r.measured_facts,
                    "ai_rationale": r.ai_rationale,
                    "confidence_score": r.confidence.score,
                }
                for r in bundle.recommendations[:20]
            ],
            "data_quality": bundle.data_quality,
        }

        markdown = self._render_markdown(
            title=resolved_title,
            bundle=bundle,
            sections=sections,
            evidence_appendix=evidence_appendix,
        )

        return {
            "title": resolved_title,
            "report_type": report_type,
            "sections": sections,
            "markdown_content": markdown,
            "evidence_refs": [e.model_dump(mode="json") for e in evidence_appendix],
        }

    def _render_markdown(
        self,
        *,
        title: str,
        bundle: StrategicSynthesisBundle,
        sections: dict[str, Any],
        evidence_appendix: list[EvidenceItem],
    ) -> str:
        lines: list[str] = [
            f"# {title}",
            "",
            f"- **Generated (UTC):** {bundle.generated_at.isoformat()}",
            (
                f"- **Scope:** {bundle.country_code or 'All Markets'} | "
                f"**Window:** {bundle.window_days}d | "
                f"**Currency:** {bundle.target_currency or 'Native'}"
            ),
            (
                f"- **Overall Evidence Confidence:** {bundle.overall_confidence.score:.0%} "
                f"(`{bundle.overall_confidence.tier.value}`)"
            ),
            (
                "- **Synthesis Mode:** "
                + (
                    f"Deterministic + AI ({bundle.ai_provider or ''})"
                    if bundle.ai_used
                    else "100% Deterministic Engine"
                )
            ),
            "",
            "## Executive Summary",
            "",
            bundle.executive_summary,
            "",
            "## Prioritized Strategic Recommendations",
            "",
        ]
        if not bundle.recommendations:
            lines.append("_No strategic recommendations generated for the current filter scope._")
        else:
            for idx, rec in enumerate(bundle.recommendations[:15], start=1):
                lines.append(
                    f"### {idx}. [{rec.priority.value.upper()} · "
                    f"{rec.priority_score:.0f}/100] {rec.title}"
                )
                lines.append(
                    f"- **Category:** `{rec.category.value}` | "
                    f"**Confidence:** {rec.confidence.score:.0%}"
                )
                lines.append(f"- **Summary:** {rec.summary}")
                for fact in rec.measured_facts:
                    lines.append(f"  - Fact: {fact}")
                if rec.ai_rationale:
                    lines.append(f"  - Strategic Context: {rec.ai_rationale}")
                lines.append("")

        lines.extend(["## Competitor Strengths & Weaknesses", ""])
        if not bundle.competitor_profiles:
            lines.append("_No competitor profiles observed._")
        else:
            for comp in bundle.competitor_profiles:
                lines.append(
                    f"### {comp.competitor_name} (Confidence: {comp.confidence.score:.0%})"
                )
                if comp.strengths:
                    lines.append("- **Strengths:** " + "; ".join(s.claim for s in comp.strengths))
                if comp.weaknesses:
                    lines.append("- **Weaknesses:** " + "; ".join(w.claim for w in comp.weaknesses))
                if comp.unobserved_indicators:
                    lines.append(
                        "- **Unobserved / Excluded from Scoring:** "
                        + ", ".join(u.dimension for u in comp.unobserved_indicators)
                    )
                lines.append("")

        lines.extend(["## Pricing Strategy Postures", ""])
        if not bundle.pricing_strategies:
            lines.append("_No pricing observations available._")
        else:
            for ps in bundle.pricing_strategies[:15]:
                fx_note = ""
                if (
                    ps.original_currency_code
                    and ps.original_observed_price
                    and ps.original_currency_code != ps.currency_code
                ):
                    fx_date_str = (
                        ps.exchange_rate_date.isoformat() if ps.exchange_rate_date else "latest"
                    )
                    fx_note = (
                        f" [Original Price: {ps.original_observed_price} "
                        f"{ps.original_currency_code}; "
                        f"Rate: {ps.exchange_rate_used or 'N/A'} on {fx_date_str} "
                        f"via {ps.fx_source or 'FX'}]"
                    )
                lines.append(
                    f"- **{ps.product_title}** — `{ps.strategy_type.value}` at "
                    f"{ps.current_observed_price} {ps.currency_code}{fx_note} ({ps.rationale})"
                )

        lines.extend(["", "## Customer Needs & Review Intelligence", ""])
        cn = bundle.customer_needs
        lines.append(
            f"- **Status:** `{cn.availability_status}` | **Reviews:** "
            f"{cn.total_verified_reviews} ({cn.text_reviews_count} written)"
        )
        lines.append(f"- **Sample Caveat:** {cn.sample_size_limitation}")
        for need in cn.needs[:8]:
            lines.append(
                f"- **{need.label}** (`{need.need_type}`): {need.complaint_count} complaints, "
                f"{need.positive_count} positive mentions"
            )

        lines.extend(["", "## Methodological Limitations", ""])
        for lim in bundle.limitations:
            lines.append(f"- {lim}")

        lines.extend(["", "## Verified Evidence Appendix", ""])
        if not evidence_appendix:
            lines.append("_No external evidence references recorded._")
        else:
            for ev in evidence_appendix[:20]:
                url_part = f" — {ev.source_url}" if ev.source_url else ""
                lines.append(f"- `{ev.entity_type}` `{ev.entity_id}`: {ev.label}{url_part}")

        return "\n".join(lines)

    @staticmethod
    def render_html(*, title: str, markdown_content: str, executive_summary: str) -> str:
        """Render a clean printable self-contained HTML executive brief."""
        escaped_title = html.escape(title)
        escaped_summary = html.escape(executive_summary)
        body_lines: list[str] = []
        for raw_line in markdown_content.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            if line.startswith("# "):
                continue
            if line.startswith("## "):
                body_lines.append(f"<h2>{html.escape(line[3:])}</h2>")
            elif line.startswith("### "):
                body_lines.append(f"<h3>{html.escape(line[4:])}</h3>")
            elif line.startswith("- "):
                body_lines.append(f"<li>{html.escape(line[2:])}</li>")
            else:
                body_lines.append(f"<p>{html.escape(line)}</p>")

        return (
            "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'/>"
            f"<title>{escaped_title}</title>"
            "<style>body{font-family:system-ui,-apple-system,sans-serif;max-width:920px;"
            "margin:2rem auto;padding:0 1.5rem;color:#0f172a;line-height:1.55;}"
            "h1{font-size:1.75rem;border-bottom:2px solid #cbd5e1;padding-bottom:.5rem;}"
            "h2{font-size:1.25rem;margin-top:1.75rem;color:#1e293b;"
            "border-bottom:1px solid #e2e8f0;padding-bottom:.25rem;}"
            "h3{font-size:1.05rem;margin-top:1rem;color:#334155;}"
            ".summary{background:#f8fafc;border-left:4px solid #2563eb;padding:1rem;"
            "margin:1rem 0;border-radius:4px;}"
            "li{margin:.25rem 0;}</style></head><body>"
            f"<h1>{escaped_title}</h1>"
            f"<div class='summary'><strong>Executive Summary:</strong> "
            f"{escaped_summary}</div>" + "\n".join(body_lines) + "</body></html>"
        )
