"""Agent 4 — Pricing Intelligence: Phase 4 Decimal analytics, FX & gated Phase 9 forecasts."""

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


async def run_pricing_intelligence_agent(
    state: dict[str, Any], runtime: AutonomousAgentRuntime
) -> dict[str, Any]:
    """Evaluate historical pricing & FX provenance and run strictly eligible Phase 9 forecasts."""
    agent_key = "pricing_intelligence"

    async def _run(_run_id: UUID) -> dict[str, Any]:
        countries = state.get("target_countries") or []
        primary_country = countries[0] if len(countries) == 1 else None
        pricing_data = await runtime.invoke_tool(
            agent_key,
            "analyze_pricing_and_fx",
            country_code=primary_country,
        )
        anomalies = await runtime.invoke_tool(agent_key, "scan_market_anomalies")

        products_summary = list(pricing_data.get("summaries") or [])
        forecast_results: list[dict[str, Any]] = []
        findings: list[dict[str, Any]] = []
        ev_links: list[dict[str, Any]] = []

        # Deterministic pricing analytics findings per product series
        for idx, item in enumerate(products_summary[:15]):
            prod_id = item.get("product_id")
            curr = item.get("currency_code")
            latest = item.get("current_price") or item.get("latest_price")
            freshness = str(item.get("data_freshness") or "unknown")
            f_ref = f"price-summary-{idx}"
            findings.append(
                build_finding_dict(
                    execution_id=str(runtime.tool_ctx.execution_id),
                    finding_ref=f_ref,
                    agent_name="Pricing Intelligence Agent",
                    finding_category=FindingCategory.PRICING.value,
                    classification=EvidenceClassification.CALCULATED_RESULT.value,
                    title=f"Pricing statistics: {str(item.get('product_title') or prod_id)[:100]}",
                    claim_text=(
                        f"Current={latest} {curr}, median={item.get('median_price')} {curr}, "
                        f"range=[{item.get('lowest_price')}, {item.get('highest_price')}], "
                        f"observations={item.get('observation_count', 0)}."
                    ),
                    structured_payload={
                        "product_id": prod_id,
                        "latest_price": latest,
                        "median_price": item.get("median_price"),
                        "lowest_price": item.get("lowest_price"),
                        "highest_price": item.get("highest_price"),
                        "currency_code": curr,
                        "discount_percent": item.get("discount_percent"),
                        "freshness_status": freshness,
                    },
                    market_code=item.get("country_code"),
                    currency_code=curr,
                    confidence_score=0.90 if (item.get("observation_count") or 0) >= 2 else 0.72,
                    freshness_status=freshness,
                    canonical_key=f"pricing:{prod_id}:{curr}",
                )
            )
            if prod_id:
                ev_links.append(
                    build_evidence_link_dict(
                        finding_ref=f_ref,
                        source_type="pricing_analytics",
                        product_id=str(prod_id),
                        currency_code=curr,
                        market_code=item.get("country_code"),
                        evidence_excerpt=(
                            f"Latest {latest} {curr} (n={item.get('observation_count')})"
                        ),
                    )
                )

        # Gate Phase 9 forecasting strictly through assess_eligibility
        seen_prods: set[str] = set()
        for item in products_summary[:5]:
            prod_id = item.get("product_id")
            if not prod_id or str(prod_id) in seen_prods:
                continue
            seen_prods.add(str(prod_id))

            elig = await runtime.invoke_tool(
                agent_key,
                "assess_forecast_eligibility",
                product_id=str(prod_id),
                horizon_days=7,
            )
            if elig.get("overall_status") == "ELIGIBLE":
                fc = await runtime.invoke_tool(
                    agent_key,
                    "run_eligible_price_forecast",
                    product_id=str(prod_id),
                    horizon_days=7,
                )
                forecast_results.append(fc)
                if fc.get("executed"):
                    f_ref = f"price-forecast-{len(forecast_results)}"
                    findings.append(
                        build_finding_dict(
                            execution_id=str(runtime.tool_ctx.execution_id),
                            finding_ref=f_ref,
                            agent_name="Pricing Intelligence Agent",
                            finding_category=FindingCategory.PRICING.value,
                            classification=EvidenceClassification.CALCULATED_RESULT.value,
                            title=(
                                f"7-day price forecast ({fc['model_key']}): "
                                f"{fc['product_title'][:80]}"
                            ),
                            claim_text=(
                                "Eligible Phase 9 forecast predicts "
                                f"{fc.get('terminal_predicted_price')} {fc.get('currency_code')} "
                                f"at 7d (tier={fc.get('confidence_tier')})."
                            ),
                            structured_payload=fc,
                            currency_code=fc.get("currency_code"),
                            confidence_score=0.78,
                            freshness_status=str(elig.get("data_freshness") or "fresh"),
                            canonical_key=f"forecast:{fc['forecast_run_id']}",
                        )
                    )
                    ev_links.append(
                        build_evidence_link_dict(
                            finding_ref=f_ref,
                            source_type="phase9_forecast",
                            product_id=str(prod_id),
                            forecast_run_id=fc["forecast_run_id"],
                            currency_code=fc.get("currency_code"),
                        )
                    )
            else:
                forecast_results.append(
                    {
                        "executed": False,
                        "eligible": False,
                        "product_id": str(prod_id),
                        "eligibility_status": elig.get("overall_status"),
                        "reasons": elig.get("reasons", []),
                    }
                )
                f_ref = f"price-forecast-blocked-{len(forecast_results)}"
                findings.append(
                    build_finding_dict(
                        execution_id=str(runtime.tool_ctx.execution_id),
                        finding_ref=f_ref,
                        agent_name="Pricing Intelligence Agent",
                        finding_category=FindingCategory.PRICING.value,
                        classification=EvidenceClassification.ASSUMPTION.value,
                        title=(
                            f"Forecast refused ({elig.get('overall_status')}): "
                            f"{elig.get('product_title', prod_id)[:70]}"
                        ),
                        claim_text=(
                            "Phase 9 eligibility gate blocked forecasting "
                            f"({elig.get('overall_status')}): "
                            f"{'; '.join(elig.get('reasons') or [])}"
                        ),
                        structured_payload=elig,
                        currency_code=elig.get("currency_code"),
                        confidence_score=0.85,
                        freshness_status=str(elig.get("data_freshness") or "unknown"),
                        qa_status="incomplete",
                        canonical_key=f"forecast_refusal:{prod_id}",
                    )
                )
                ev_links.append(
                    build_evidence_link_dict(
                        finding_ref=f_ref,
                        source_type="phase9_eligibility_gate",
                        product_id=str(prod_id),
                        currency_code=elig.get("currency_code"),
                    )
                )

        await runtime.budget_tracker.reserve_evidence_capacity(len(ev_links))
        return {
            "pricing_output": {
                "products_count": len(products_summary),
                "products": products_summary[:15],
                "forecasts": forecast_results,
                "anomalies": anomalies,
                "currency_groups": pricing_data.get("currency_groups") or [],
            },
            "findings": findings,
            "evidence_links": ev_links,
            "_output_summary": {
                "pricing_series": len(products_summary),
                "eligible_forecasts_run": sum(1 for f in forecast_results if f.get("executed")),
                "ineligible_refusals": sum(1 for f in forecast_results if not f.get("executed")),
                "anomalies_detected": len(anomalies),
            },
        }

    return await run_tracked_agent(
        runtime,
        state,
        agent_key=agent_key,
        current_task="Computing Decimal pricing analytics and gated Phase 9 forecasts",
        coro_fn=_run,
    )
