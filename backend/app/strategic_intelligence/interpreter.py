"""Bounded AI interpretation layer grounded strictly in verified Phase 6 facts."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass

from pydantic import BaseModel, Field

from app.agents.llm.provider import BaseModelProvider, LangChainModelProvider, ModelProviderError
from app.core.config import Settings
from app.strategic_intelligence.schemas import (
    CompetitorStrategyProfileOut,
    CustomerNeedsReportOut,
    MarketOpportunitySignalOut,
    PricingStrategyItemOut,
    ProductPositioningOut,
    StrategicRecommendationOut,
)

logger = logging.getLogger(__name__)

_UNSUPPORTED_CLAIM_RE = re.compile(
    r"\b(market\s+share|estimated\s+revenue|annual\s+revenue|unit\s+sales|"
    r"units\s+sold|sales\s+volume|guaranteed\s+roi|projected\s+profit)\b",
    re.IGNORECASE,
)

INTERPRETER_SYSTEM_PROMPT = """You are a senior competitive strategy analyst for CompeteX AI.
Strict rules:
1. Rely ONLY on verified deterministic facts and identifiers provided in the JSON input.
2. NEVER invent prices, FX rates, reviews, features, sales volume, revenue, or market share.
3. Explicitly preserve uncertainty and limitations when observations are sparse.
4. Explain WHY each recommendation matters operationally without fabricating targets."""


class RecommendationRationaleItem(BaseModel):
    """Single AI-written explanation mapped back to an existing deterministic recommendation key."""

    recommendation_key: str
    rationale: str = Field(max_length=700)


class StrategicBriefLLMOutput(BaseModel):
    """Strict structured response expected from the configured LLM provider."""

    executive_summary: str = Field(max_length=1500)
    customer_needs_narrative: str | None = Field(default=None, max_length=700)
    recommendation_rationales: list[RecommendationRationaleItem] = Field(default_factory=list)


@dataclass(slots=True)
class InterpretationOutcome:
    """Result returned by StrategicInterpreter with deterministic fallback guarantee."""

    executive_summary: str
    customer_needs_narrative: str | None
    rationales_by_key: dict[str, str]
    ai_used: bool
    ai_provider: str | None
    ai_model: str | None
    fallback_note: str | None = None


class StrategicInterpreter:
    """Enhances deterministic results using a configurable LLM when permitted and available."""

    def __init__(
        self,
        *,
        settings: Settings,
        model_provider: BaseModelProvider | None = None,
    ) -> None:
        self.settings = settings
        self.model_provider = model_provider or LangChainModelProvider(settings)

    def build_deterministic_summary(
        self,
        *,
        competitors: list[CompetitorStrategyProfileOut],
        pricing_strategies: list[PricingStrategyItemOut],
        product_positioning: list[ProductPositioningOut],
        customer_needs: CustomerNeedsReportOut,
        market_opportunities: list[MarketOpportunitySignalOut],
        recommendations: list[StrategicRecommendationOut],
    ) -> str:
        """Build an audit-safe deterministic summary when AI is disabled or unavailable."""
        if not competitors and not pricing_strategies and not recommendations:
            return (
                "No verified competitive observations were available in the selected scope. "
                "Collect competitor listings or run research before synthesizing strategy."
            )

        parts = [
            f"Evaluated {len(competitors)} competitor profile(s), "
            f"{len(pricing_strategies)} pricing posture(s), "
            f"{len(product_positioning)} positioning matrix(es), and "
            f"{len(market_opportunities)} supply-side opportunity signal(s)."
        ]
        if recommendations:
            top = recommendations[0]
            parts.append(
                f"Top prioritized action ({top.priority.value.upper()}, "
                f"{top.confidence.score:.0%} confidence): {top.title}."
            )
        if customer_needs.availability_status in ("unavailable", "insufficient_data"):
            parts.append(
                f"Customer review needs status: {customer_needs.availability_status} "
                f"({customer_needs.text_reviews_count}/"
                f"{customer_needs.minimum_sample_threshold} written reviews)."
            )
        else:
            parts.append(
                f"Analyzed {customer_needs.total_verified_reviews} collected review observation(s)."
            )
        return " ".join(parts)

    async def interpret(
        self,
        *,
        competitors: list[CompetitorStrategyProfileOut],
        pricing_strategies: list[PricingStrategyItemOut],
        product_positioning: list[ProductPositioningOut],
        customer_needs: CustomerNeedsReportOut,
        market_opportunities: list[MarketOpportunitySignalOut],
        recommendations: list[StrategicRecommendationOut],
        use_ai: bool = True,
    ) -> InterpretationOutcome:
        """Generate structured executive narrative strictly over verified deterministic results."""
        det_summary = self.build_deterministic_summary(
            competitors=competitors,
            pricing_strategies=pricing_strategies,
            product_positioning=product_positioning,
            customer_needs=customer_needs,
            market_opportunities=market_opportunities,
            recommendations=recommendations,
        )
        if (
            not use_ai
            or not self.settings.strategic_ai_enabled
            or (not competitors and not recommendations)
        ):
            return InterpretationOutcome(
                executive_summary=det_summary,
                customer_needs_narrative=None,
                rationales_by_key={},
                ai_used=False,
                ai_provider=None,
                ai_model=None,
            )

        payload = {
            "competitors": [
                {
                    "name": c.competitor_name,
                    "strengths": [s.claim for s in c.strengths[:3]],
                    "weaknesses": [w.claim for w in c.weaknesses[:3]],
                    "unobserved_count": len(c.unobserved_indicators),
                    "confidence": c.confidence.score,
                }
                for c in competitors[:10]
            ],
            "pricing_postures": [
                {
                    "product": p.product_title,
                    "strategy": p.strategy_type.value,
                    "price": f"{p.current_observed_price} {p.currency_code}",
                    "peer_median": p.comparison_median_price,
                    "rationale": p.rationale,
                }
                for p in pricing_strategies[:12]
            ],
            "positioning_gaps": [
                {
                    "title": pos.title,
                    "validated": pos.is_validated_match,
                    "shared_count": len(pos.shared_features),
                    "explicit_gaps": pos.explicit_gaps_by_product,
                }
                for pos in product_positioning[:6]
            ],
            "customer_needs": {
                "status": customer_needs.availability_status,
                "total_reviews": customer_needs.total_verified_reviews,
                "top_needs": [
                    {
                        "label": n.label,
                        "type": n.need_type,
                        "complaints": n.complaint_count,
                        "positives": n.positive_count,
                    }
                    for n in customer_needs.needs[:6]
                ],
            },
            "recommendations": [
                {
                    "recommendation_key": r.recommendation_key,
                    "title": r.title,
                    "category": r.category.value,
                    "priority": r.priority.value,
                    "measured_facts": r.measured_facts,
                    "limitations": r.limitations[:2],
                }
                for r in recommendations[:10]
            ],
        }

        try:
            response = await self.model_provider.generate_structured(
                schema=StrategicBriefLLMOutput,
                system_prompt=INTERPRETER_SYSTEM_PROMPT,
                user_prompt=json.dumps(payload, ensure_ascii=False),
                node_name="strategic_intelligence_interpreter",
                temperature=0.0,
            )
        except ModelProviderError as exc:
            logger.info(
                "Strategic AI interpreter skipped (%s); using deterministic summary", exc.code
            )
            return InterpretationOutcome(
                executive_summary=det_summary,
                customer_needs_narrative=None,
                rationales_by_key={},
                ai_used=False,
                ai_provider=exc.provider,
                ai_model=exc.model_name,
                fallback_note=(
                    f"AI interpretation unavailable ({exc.code}); deterministic summary served."
                ),
            )

        parsed = response.parsed
        exec_summary = (
            det_summary
            if _UNSUPPORTED_CLAIM_RE.search(parsed.executive_summary)
            else parsed.executive_summary.strip() or det_summary
        )

        cust_narrative: str | None = None
        if (
            customer_needs.availability_status in ("available", "partial")
            and parsed.customer_needs_narrative
            and not _UNSUPPORTED_CLAIM_RE.search(parsed.customer_needs_narrative)
        ):
            cust_narrative = parsed.customer_needs_narrative.strip()

        valid_keys = {r.recommendation_key for r in recommendations}
        rationales: dict[str, str] = {}
        for item in parsed.recommendation_rationales:
            if (
                item.recommendation_key in valid_keys
                and item.rationale.strip()
                and not _UNSUPPORTED_CLAIM_RE.search(item.rationale)
            ):
                rationales[item.recommendation_key] = item.rationale.strip()

        return InterpretationOutcome(
            executive_summary=exec_summary,
            customer_needs_narrative=cust_narrative,
            rationales_by_key=rationales,
            ai_used=True,
            ai_provider=response.usage.provider,
            ai_model=response.usage.model_name,
        )
