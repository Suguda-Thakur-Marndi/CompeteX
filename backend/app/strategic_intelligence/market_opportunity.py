"""Market Opportunity Synthesizer composing Phase 4 gaps with Phase 5 monitoring signals."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analytics.common import ensure_utc
from app.analytics.fx_provider import BaseExchangeRateProvider
from app.analytics.opportunities import OPPORTUNITY_LIMITATIONS_NOTE, OpportunityDetectionEngine
from app.models.monitoring import DetectedChange
from app.strategic_intelligence.confidence import compute_evidence_confidence
from app.strategic_intelligence.evidence import (
    dedup_evidence,
    make_change_evidence,
    parse_timestamp,
)
from app.strategic_intelligence.schemas import EvidenceItem, MarketOpportunitySignalOut

MARKET_SYNTHESIS_METHODOLOGY = (
    "Composes deterministic Phase 4 OpportunityDetectionEngine signals (price dispersion, "
    "repeated negative reviews, feature absences, stockout gaps, regional absences) with Phase 5 "
    "verified catalog/availability/pricing DetectedChange observations. Strictly reflects "
    "supply-side signals without inferring unproven demand or market share."
)


class MarketOpportunitySynthesizer:
    """Combines Phase 4 opportunities with recent Phase 5 verified market shifts."""

    def __init__(
        self,
        *,
        fx_provider: BaseExchangeRateProvider,
        stale_days: int = 30,
    ) -> None:
        self.stale_days = stale_days
        self.opportunity_engine = OpportunityDetectionEngine(
            fx_provider=fx_provider, stale_days=stale_days
        )

    async def synthesize(
        self,
        session: AsyncSession,
        *,
        organization_id: UUID,
        country_code: str | None = None,
        target_currency: str | None = None,
        window_days: int = 30,
        recent_changes: list[DetectedChange] | None = None,
        limit: int = 50,
    ) -> list[MarketOpportunitySignalOut]:
        """Return deduplicated, evidence-grounded opportunity signals."""
        norm_country = country_code.strip().upper() if country_code else None
        raw = await self.opportunity_engine.detect_opportunities(
            session,
            organization_id=organization_id,
            country_code=norm_country,
            target_currency=target_currency,
            limit=limit,
            offset=0,
        )

        signals: list[MarketOpportunitySignalOut] = []
        for opp in raw.get("opportunities", []):
            obs_ts = parse_timestamp(opp.get("observed_at"))
            ev_items: list[EvidenceItem] = []
            for idx, url in enumerate(opp.get("evidence_urls") or []):
                p_refs = opp.get("product_references") or []
                ent_id = (
                    str(p_refs[idx]["product_id"])
                    if idx < len(p_refs)
                    else str(opp.get("opportunity_type"))
                )
                ev_items.append(
                    EvidenceItem(
                        entity_type="source_url",
                        entity_id=ent_id,
                        label=str(opp.get("title") or "Observed source evidence")[:120],
                        source_url=str(url),
                        observed_at=obs_ts,
                    )
                )

            base_conf = float(opp.get("confidence_score") or 0.65)
            conf = compute_evidence_confidence(
                sample_count=max(1, len(opp.get("supporting_observations") or [])),
                target_sample_count=3,
                match_confidence=base_conf,
                observed_timestamps=[obs_ts],
                source_count=max(1, len(opp.get("evidence_urls") or [])),
                stale_days=self.stale_days,
                extra_limitations=list(opp.get("limitations") or [OPPORTUNITY_LIMITATIONS_NOTE]),
            )
            key_seed = f"{opp.get('opportunity_type')}|{opp.get('title')}|{opp.get('country_code')}"
            opp_key = hashlib.sha256(key_seed.encode("utf-8")).hexdigest()[:24]
            signals.append(
                MarketOpportunitySignalOut(
                    opportunity_key=opp_key,
                    opportunity_type=str(opp["opportunity_type"]),
                    title=str(opp["title"]),
                    description=str(opp["description"]),
                    country_code=opp.get("country_code"),
                    freshness=str(opp.get("data_freshness") or "unknown"),
                    signal_sources=["phase4_opportunity_engine"],
                    competitor_references=[
                        {
                            "competitor_id": str(c.get("competitor_id", "")),
                            "competitor_name": str(c.get("competitor_name", "")),
                        }
                        for c in (opp.get("competitor_references") or [])
                    ],
                    product_references=[
                        {
                            "product_id": str(p.get("product_id", "")),
                            "title": str(p.get("title", "")),
                        }
                        for p in (opp.get("product_references") or [])
                    ],
                    evidence=dedup_evidence(ev_items, limit=6),
                    confidence=conf,
                    limitations=list(dict.fromkeys(conf.limiting_factors)),
                    observed_at=obs_ts,
                )
            )

        if recent_changes is None:
            since = datetime.now(UTC) - timedelta(days=max(1, window_days))
            chg_stmt = select(DetectedChange).where(
                DetectedChange.organization_id == organization_id,
                DetectedChange.verification_status == "verified",
                DetectedChange.detected_at >= since,
            )
            recent_changes = list((await session.execute(chg_stmt)).scalars().all())

        # Surface verified Phase 5 competitor stockout / assortment expansions cleanly
        for chg in recent_changes:
            if chg.change_type not in (
                "product_became_unavailable",
                "new_product_discovered",
                "product_removed_from_catalog",
            ):
                continue
            chg_ts = ensure_utc(chg.observation_timestamp) or ensure_utc(chg.detected_at)
            ev = [make_change_evidence(chg)]
            conf = compute_evidence_confidence(
                sample_count=1,
                target_sample_count=2,
                match_confidence=float(chg.confidence),
                observed_timestamps=[chg_ts],
                source_count=1,
                stale_days=self.stale_days,
                extra_limitations=[OPPORTUNITY_LIMITATIONS_NOTE],
            )
            signals.append(
                MarketOpportunitySignalOut(
                    opportunity_key=f"chg-{str(chg.id)[:16]}",
                    opportunity_type=f"monitoring_{chg.change_type}",
                    title=f"Verified Shift: {chg.change_type.replace('_', ' ').title()}",
                    description=chg.summary,
                    country_code=norm_country,
                    freshness="fresh",
                    signal_sources=["phase5_monitoring_change"],
                    competitor_references=(
                        [
                            {
                                "competitor_id": str(chg.competitor_id),
                                "competitor_name": "Monitored competitor",
                            }
                        ]
                        if chg.competitor_id
                        else []
                    ),
                    product_references=(
                        [{"product_id": str(chg.product_id), "title": chg.target_id}]
                        if chg.product_id
                        else []
                    ),
                    evidence=ev,
                    confidence=conf,
                    limitations=list(dict.fromkeys(conf.limiting_factors)),
                    observed_at=chg_ts,
                )
            )

        return signals[:limit]
