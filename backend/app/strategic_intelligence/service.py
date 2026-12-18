"""Tenant-isolated application service for Phase 6 Strategic Intelligence & Executive Reports."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from redis.asyncio import Redis
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.llm.provider import BaseModelProvider
from app.analytics.common import ensure_utc
from app.analytics.fx_provider import BaseExchangeRateProvider, build_exchange_rate_provider
from app.core.config import Settings
from app.core.exceptions import AppError
from app.database.session import get_session_factory
from app.models.membership import OrganizationRole
from app.models.strategic_intelligence import (
    CompetitorStrategyProfile,
    ExecutiveReport,
    PricingStrategyRecommendation,
    ProductPositioningAnalysis,
    RecommendationCategory,
    RecommendationPriority,
    RecommendationStatus,
    StrategicAnalysisRun,
    StrategicRecommendation,
)
from app.models.user import User
from app.repositories.organization import OrganizationRepository
from app.services.common import require_organization_membership
from app.strategic_intelligence.confidence import CONFIDENCE_METHODOLOGY
from app.strategic_intelligence.engine import (
    STRATEGIC_ENGINE_METHODOLOGY,
    StrategicIntelligenceEngine,
)
from app.strategic_intelligence.evidence import serialize_evidence
from app.strategic_intelligence.pdf_renderer import ExecutivePdfRenderer
from app.strategic_intelligence.report_generator import ExecutiveReportGenerator
from app.strategic_intelligence.schemas import (
    ConfidenceBreakdown,
    CustomerNeedsReportOut,
    EvidenceItem,
    ExecutiveReportCreateRequest,
    ExecutiveReportOut,
    RecommendationTriageRequest,
    StrategicRecommendationOut,
    StrategicRefreshRequest,
    StrategicSynthesisBundle,
)

WRITE_ROLES = {OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MEMBER}


class StrategicIntelligenceService:
    """Enforces multi-tenant isolation, RBAC, and clean persistence for Phase 6 workflows."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        settings: Settings,
        redis_client: Redis | None = None,
        fx_provider: BaseExchangeRateProvider | None = None,
        model_provider: BaseModelProvider | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.redis_client = redis_client
        self.fx_provider = fx_provider or build_exchange_rate_provider(
            settings,
            redis_client=redis_client,
            session_factory=get_session_factory(),
        )
        self.model_provider = model_provider
        self.org_repo = OrganizationRepository(session)
        self.engine = StrategicIntelligenceEngine(
            settings=settings,
            fx_provider=self.fx_provider,
            model_provider=model_provider,
        )
        self.report_generator = ExecutiveReportGenerator()
        self.pdf_renderer = ExecutivePdfRenderer()

    async def _resolve_org(
        self,
        user: User,
        organization_id: UUID | None,
        *,
        allowed_roles: set[OrganizationRole] | None = None,
    ) -> UUID | None:
        if organization_id is not None:
            await require_organization_membership(
                self.session,
                organization_id=organization_id,
                user_id=user.id,
                allowed_roles=allowed_roles,
            )
            return organization_id

        rows = await self.org_repo.list_for_user(user.id)
        if not rows:
            return None
        first_org, membership = rows[0]
        if allowed_roles is not None and membership.role not in allowed_roles:
            await require_organization_membership(
                self.session,
                organization_id=first_org.id,
                user_id=user.id,
                allowed_roles=allowed_roles,
            )
        return first_org.id

    @staticmethod
    def _validate_date_range(date_from: datetime | None, date_to: datetime | None) -> None:
        dt_from = ensure_utc(date_from)
        dt_to = ensure_utc(date_to)
        if dt_from is not None and dt_to is not None and dt_from > dt_to:
            raise AppError(
                "date_from must be less than or equal to date_to",
                code="INVALID_DATE_RANGE",
                status_code=422,
            )

    async def refresh_and_persist(
        self,
        user: User,
        payload: StrategicRefreshRequest,
    ) -> dict[str, Any]:
        """Execute synthesis and persist atomic StrategicAnalysisRun + recommendation snapshots."""
        org_id = await self._resolve_org(user, payload.organization_id, allowed_roles=WRITE_ROLES)
        assert org_id is not None

        bundle = await self.engine.synthesize(
            self.session,
            organization_id=org_id,
            country_code=payload.country_code,
            target_currency=payload.target_currency,
            window_days=payload.window_days,
            include_ai_interpretation=payload.include_ai_interpretation,
        )
        run = await self._persist_bundle(org_id=org_id, user_id=user.id, bundle=bundle)
        await self.session.commit()
        return self._format_overview_response(bundle=bundle, run_id=run.id)

    async def _persist_bundle(
        self,
        *,
        org_id: UUID,
        user_id: UUID | None,
        bundle: StrategicSynthesisBundle,
    ) -> StrategicAnalysisRun:
        # Preserve prior human review status & notes across refreshes by recommendation_key
        prev_recs_stmt = (
            select(StrategicRecommendation)
            .where(StrategicRecommendation.organization_id == org_id)
            .order_by(desc(StrategicRecommendation.updated_at))
        )
        prior_triage: dict[str, StrategicRecommendation] = {}
        for prev in (await self.session.execute(prev_recs_stmt)).scalars().all():
            if prev.recommendation_key not in prior_triage:
                prior_triage[prev.recommendation_key] = prev

        run = StrategicAnalysisRun(
            organization_id=org_id,
            created_by_id=user_id,
            market_country_code=bundle.country_code,
            target_currency=bundle.target_currency,
            window_days=bundle.window_days,
            status="completed",
            ai_used=bundle.ai_used,
            ai_provider=bundle.ai_provider,
            ai_model=bundle.ai_model,
            executive_summary=bundle.executive_summary,
            overall_confidence=Decimal(str(bundle.overall_confidence.score)),
            competitors_analyzed=len(bundle.competitor_profiles),
            products_analyzed=len(bundle.pricing_strategies),
            recommendations_count=len(bundle.recommendations),
            methodology=bundle.methodology,
            limitations=bundle.limitations,
            generated_at=bundle.generated_at,
        )
        self.session.add(run)
        await self.session.flush()

        for comp in bundle.competitor_profiles:
            self.session.add(
                CompetitorStrategyProfile(
                    organization_id=org_id,
                    analysis_run_id=run.id,
                    competitor_id=UUID(comp.competitor_id),
                    competitor_name=comp.competitor_name,
                    country_code=comp.country_code,
                    target_currency=comp.target_currency,
                    strengths=[s.model_dump(mode="json") for s in comp.strengths],
                    weaknesses=[w.model_dump(mode="json") for w in comp.weaknesses],
                    unobserved_indicators=[
                        u.model_dump(mode="json") for u in comp.unobserved_indicators
                    ],
                    metrics_summary=comp.metrics_summary,
                    recent_change_count=comp.recent_change_count,
                    confidence_score=Decimal(str(comp.confidence.score)),
                    confidence_tier=comp.confidence.tier.value,
                    evidence_refs=serialize_evidence(comp.evidence_refs),
                    limitations=comp.limitations,
                    methodology=comp.methodology,
                    latest_observed_at=comp.latest_observed_at,
                )
            )

        for ps in bundle.pricing_strategies:
            self.session.add(
                PricingStrategyRecommendation(
                    organization_id=org_id,
                    analysis_run_id=run.id,
                    product_id=UUID(ps.product_id),
                    competitor_id=UUID(ps.competitor_id) if ps.competitor_id else None,
                    product_title=ps.product_title,
                    competitor_name=ps.competitor_name,
                    market_country_code=ps.market_country_code,
                    match_group_key=ps.match_group_key,
                    strategy_type=ps.strategy_type.value,
                    current_observed_price=Decimal(ps.current_observed_price),
                    comparison_median_price=(
                        Decimal(ps.comparison_median_price)
                        if ps.comparison_median_price is not None
                        else None
                    ),
                    comparison_min_price=(
                        Decimal(ps.comparison_min_price)
                        if ps.comparison_min_price is not None
                        else None
                    ),
                    comparison_max_price=(
                        Decimal(ps.comparison_max_price)
                        if ps.comparison_max_price is not None
                        else None
                    ),
                    currency_code=ps.currency_code,
                    fx_source=ps.fx_source,
                    exchange_rate_used=(
                        Decimal(ps.exchange_rate_used)
                        if ps.exchange_rate_used is not None
                        else None
                    ),
                    exchange_rate_timestamp=ps.exchange_rate_timestamp,
                    exchange_rate_date=ps.exchange_rate_date,
                    fx_rate_type=ps.fx_rate_type,
                    fx_provider_key=ps.fx_provider_key,
                    suggested_price_low=(
                        Decimal(ps.suggested_price_low)
                        if ps.suggested_price_low is not None
                        else None
                    ),
                    suggested_price_high=(
                        Decimal(ps.suggested_price_high)
                        if ps.suggested_price_high is not None
                        else None
                    ),
                    target_omitted_reason=ps.target_omitted_reason,
                    volatility_cv_percent=(
                        Decimal(ps.volatility_cv_percent)
                        if ps.volatility_cv_percent is not None
                        else None
                    ),
                    price_trend_percent=(
                        Decimal(ps.price_trend_percent)
                        if ps.price_trend_percent is not None
                        else None
                    ),
                    discount_frequency_ratio=(
                        Decimal(ps.discount_frequency_ratio)
                        if ps.discount_frequency_ratio is not None
                        else None
                    ),
                    historical_window_days=ps.historical_window_days,
                    rationale=ps.rationale,
                    confidence_score=Decimal(str(ps.confidence.score)),
                    confidence_tier=ps.confidence.tier.value,
                    evidence_refs=serialize_evidence(ps.evidence_refs),
                    limitations=ps.limitations,
                    methodology=ps.methodology,
                    observed_at=ps.observed_at,
                )
            )

        for pos in bundle.product_positioning:
            self.session.add(
                ProductPositioningAnalysis(
                    organization_id=org_id,
                    analysis_run_id=run.id,
                    comparison_key=pos.comparison_key,
                    title=pos.title,
                    equivalence_confidence=Decimal(str(pos.equivalence_confidence)),
                    is_validated_match=pos.is_validated_match,
                    product_ids=[str(c["product_id"]) for c in pos.products],
                    feature_matrix=[r.model_dump(mode="json") for r in pos.feature_matrix],
                    shared_features=pos.shared_features,
                    unique_features_by_product=pos.unique_features_by_product,
                    explicit_gaps_by_product=pos.explicit_gaps_by_product,
                    unverified_attributes_by_product=pos.unverified_attributes_by_product,
                    positioning_recommendations=[
                        r.model_dump(mode="json") for r in pos.positioning_recommendations
                    ],
                    confidence_score=Decimal(str(pos.confidence.score)),
                    evidence_refs=serialize_evidence(pos.evidence_refs),
                    limitations=pos.limitations,
                    methodology=pos.methodology,
                )
            )

        for rec in bundle.recommendations:
            prev = prior_triage.get(rec.recommendation_key)
            rec_row = StrategicRecommendation(
                organization_id=org_id,
                analysis_run_id=run.id,
                recommendation_key=rec.recommendation_key,
                category=rec.category.value,
                action_type=rec.action_type,
                priority=rec.priority.value,
                priority_score=Decimal(str(rec.priority_score)),
                status=prev.status if prev else RecommendationStatus.OPEN.value,
                title=rec.title,
                summary=rec.summary,
                measured_facts=rec.measured_facts,
                ai_rationale=rec.ai_rationale,
                country_code=rec.country_code,
                competitor_id=_safe_uuid(rec.competitor_id),
                product_id=_safe_uuid(rec.product_id),
                confidence_score=Decimal(str(rec.confidence.score)),
                confidence_tier=rec.confidence.tier.value,
                evidence_refs=serialize_evidence(rec.evidence_refs),
                limitations=rec.limitations,
                methodology=rec.methodology,
                reviewed_by_id=prev.reviewed_by_id if prev else None,
                reviewed_at=prev.reviewed_at if prev else None,
                review_note=prev.review_note if prev else None,
            )
            self.session.add(rec_row)
            await self.session.flush()
            rec.id = rec_row.id
            rec.status = RecommendationStatus(rec_row.status)
            rec.reviewed_at = rec_row.reviewed_at
            rec.review_note = rec_row.review_note

        return run

    async def get_overview(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
        country_code: str | None = None,
        target_currency: str | None = None,
        window_days: int = 30,
        include_ai_interpretation: bool = False,
    ) -> dict[str, Any]:
        """Compute live strategic overview without mutating persisted triage unless refreshed."""
        org_id = await self._resolve_org(user, organization_id)
        if org_id is None:
            return self._empty_overview(window_days=window_days)

        bundle = await self.engine.synthesize(
            self.session,
            organization_id=org_id,
            country_code=country_code,
            target_currency=target_currency,
            window_days=window_days,
            include_ai_interpretation=include_ai_interpretation,
        )
        latest_run_id = (
            await self.session.execute(
                select(StrategicAnalysisRun.id)
                .where(StrategicAnalysisRun.organization_id == org_id)
                .order_by(desc(StrategicAnalysisRun.generated_at))
                .limit(1)
            )
        ).scalar_one_or_none()
        return self._format_overview_response(bundle=bundle, run_id=latest_run_id)

    async def get_competitors(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
        country_code: str | None = None,
        target_currency: str | None = None,
        window_days: int = 30,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        org_id = await self._resolve_org(user, organization_id)
        if org_id is None:
            return {
                "organization_id": None,
                "total_count": 0,
                "limit": limit,
                "offset": offset,
                "profiles": [],
            }
        bundle = await self.engine.synthesize(
            self.session,
            organization_id=org_id,
            country_code=country_code,
            target_currency=target_currency,
            window_days=window_days,
            include_ai_interpretation=False,
        )
        total = len(bundle.competitor_profiles)
        return {
            "organization_id": org_id,
            "total_count": total,
            "limit": limit,
            "offset": offset,
            "profiles": [
                p.model_dump(mode="json")
                for p in bundle.competitor_profiles[offset : offset + limit]
            ],
        }

    async def get_pricing_strategies(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
        country_code: str | None = None,
        target_currency: str | None = None,
        strategy_type: str | None = None,
        window_days: int = 30,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        org_id = await self._resolve_org(user, organization_id)
        if org_id is None:
            return {
                "organization_id": None,
                "total_count": 0,
                "limit": limit,
                "offset": offset,
                "strategies": [],
            }
        bundle = await self.engine.synthesize(
            self.session,
            organization_id=org_id,
            country_code=country_code,
            target_currency=target_currency,
            window_days=window_days,
            include_ai_interpretation=False,
        )
        items = bundle.pricing_strategies
        if strategy_type:
            norm = strategy_type.strip().lower()
            items = [i for i in items if i.strategy_type.value == norm]
        total = len(items)
        return {
            "organization_id": org_id,
            "total_count": total,
            "limit": limit,
            "offset": offset,
            "strategies": [s.model_dump(mode="json") for s in items[offset : offset + limit]],
        }

    async def get_product_positioning(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
        country_code: str | None = None,
        target_currency: str | None = None,
        window_days: int = 30,
        limit: int = 25,
        offset: int = 0,
    ) -> dict[str, Any]:
        org_id = await self._resolve_org(user, organization_id)
        if org_id is None:
            return {
                "organization_id": None,
                "total_count": 0,
                "limit": limit,
                "offset": offset,
                "analyses": [],
            }
        bundle = await self.engine.synthesize(
            self.session,
            organization_id=org_id,
            country_code=country_code,
            target_currency=target_currency,
            window_days=window_days,
            include_ai_interpretation=False,
        )
        total = len(bundle.product_positioning)
        return {
            "organization_id": org_id,
            "total_count": total,
            "limit": limit,
            "offset": offset,
            "analyses": [
                a.model_dump(mode="json")
                for a in bundle.product_positioning[offset : offset + limit]
            ],
        }

    async def get_customer_needs(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
        country_code: str | None = None,
        product_id: UUID | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
    ) -> dict[str, Any]:
        self._validate_date_range(date_from, date_to)
        org_id = await self._resolve_org(user, organization_id)
        if org_id is None:
            empty_report = CustomerNeedsReportOut(
                availability_status="unavailable",
                unavailable_reason="No active organization workspace selected.",
                minimum_sample_threshold=self.settings.strategic_min_reviews_threshold,
                total_verified_reviews=0,
                text_reviews_count=0,
                sample_size_limitation="No organization records available.",
                methodology="No data evaluated.",
            )
            return {"organization_id": None, **empty_report.model_dump(mode="json")}

        bundle = await self.engine.synthesize(
            self.session,
            organization_id=org_id,
            country_code=country_code,
            window_days=self.settings.strategic_default_window_days,
            include_ai_interpretation=False,
        )
        # Re-run customer analyzer when product_id or explicit date bounds provided
        if product_id is not None or date_from is not None or date_to is not None:
            report = await self.engine.customer_analyzer.analyze(
                self.session,
                organization_id=org_id,
                products=[],
                country_code=country_code,
                product_id=product_id,
                date_from=date_from,
                date_to=date_to,
            )
        else:
            report = bundle.customer_needs
        return {"organization_id": org_id, **report.model_dump(mode="json")}

    async def list_recommendations(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
        category: str | None = None,
        priority: str | None = None,
        status_filter: str | None = None,
        country_code: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        org_id = await self._resolve_org(user, organization_id)
        if org_id is None:
            return {
                "organization_id": None,
                "total_count": 0,
                "limit": limit,
                "offset": offset,
                "recommendations": [],
            }

        # Read latest persisted analysis run's recommendations when available
        latest_run_id = (
            await self.session.execute(
                select(StrategicAnalysisRun.id)
                .where(StrategicAnalysisRun.organization_id == org_id)
                .order_by(desc(StrategicAnalysisRun.generated_at))
                .limit(1)
            )
        ).scalar_one_or_none()

        if latest_run_id is not None:
            stmt = (
                select(StrategicRecommendation)
                .where(
                    StrategicRecommendation.organization_id == org_id,
                    StrategicRecommendation.analysis_run_id == latest_run_id,
                )
                .order_by(desc(StrategicRecommendation.priority_score))
            )
            if category:
                stmt = stmt.where(StrategicRecommendation.category == category.strip().lower())
            if priority:
                stmt = stmt.where(StrategicRecommendation.priority == priority.strip().lower())
            if status_filter:
                stmt = stmt.where(StrategicRecommendation.status == status_filter.strip().lower())
            if country_code:
                stmt = stmt.where(
                    StrategicRecommendation.country_code == country_code.strip().upper()
                )
            rows = list((await self.session.execute(stmt)).scalars().all())
            out = [_recommendation_orm_to_schema(r).model_dump(mode="json") for r in rows]
            return {
                "organization_id": org_id,
                "analysis_run_id": latest_run_id,
                "total_count": len(out),
                "limit": limit,
                "offset": offset,
                "recommendations": out[offset : offset + limit],
            }

        # Fallback: compute live deterministically if no persisted run exists yet
        bundle = await self.engine.synthesize(
            self.session,
            organization_id=org_id,
            country_code=country_code,
            include_ai_interpretation=False,
        )
        filtered = bundle.recommendations
        if category:
            filtered = [r for r in filtered if r.category.value == category.strip().lower()]
        if priority:
            filtered = [r for r in filtered if r.priority.value == priority.strip().lower()]
        if status_filter:
            filtered = [r for r in filtered if r.status.value == status_filter.strip().lower()]
        return {
            "organization_id": org_id,
            "analysis_run_id": None,
            "total_count": len(filtered),
            "limit": limit,
            "offset": offset,
            "recommendations": [
                r.model_dump(mode="json") for r in filtered[offset : offset + limit]
            ],
        }

    async def triage_recommendation(
        self,
        user: User,
        *,
        recommendation_id: UUID,
        organization_id: UUID | None,
        payload: RecommendationTriageRequest,
    ) -> StrategicRecommendationOut:
        if organization_id is not None:
            await self._resolve_org(user, organization_id, allowed_roles=WRITE_ROLES)
            stmt = select(StrategicRecommendation).where(
                StrategicRecommendation.id == recommendation_id,
                StrategicRecommendation.organization_id == organization_id,
            )
            row = (await self.session.execute(stmt)).scalar_one_or_none()
            if row is None:
                raise AppError(
                    "Strategic recommendation not found in organization",
                    code="RECOMMENDATION_NOT_FOUND",
                    status_code=404,
                )
        else:
            stmt = select(StrategicRecommendation).where(
                StrategicRecommendation.id == recommendation_id
            )
            row = (await self.session.execute(stmt)).scalar_one_or_none()
            if row is None:
                raise AppError(
                    "Strategic recommendation not found",
                    code="RECOMMENDATION_NOT_FOUND",
                    status_code=404,
                )
            await require_organization_membership(
                self.session,
                organization_id=row.organization_id,
                user_id=user.id,
                allowed_roles=WRITE_ROLES,
            )
        row.status = payload.status.value
        row.reviewed_by_id = user.id
        row.reviewed_at = datetime.now(UTC)
        if payload.review_note is not None:
            row.review_note = payload.review_note.strip() or None
        await self.session.commit()
        await self.session.refresh(row)
        return _recommendation_orm_to_schema(row)

    async def create_report(
        self,
        user: User,
        payload: ExecutiveReportCreateRequest,
    ) -> ExecutiveReportOut:
        org_id = await self._resolve_org(user, payload.organization_id, allowed_roles=WRITE_ROLES)
        assert org_id is not None

        bundle = await self.engine.synthesize(
            self.session,
            organization_id=org_id,
            country_code=payload.country_code,
            target_currency=payload.target_currency,
            window_days=payload.window_days,
            include_ai_interpretation=payload.include_ai_interpretation,
        )
        run = await self._persist_bundle(org_id=org_id, user_id=user.id, bundle=bundle)
        built = self.report_generator.build(
            bundle, title=payload.title, report_type=payload.report_type
        )

        # Optionally include persisted Phase 9 predictive context on newly created reports
        from app.models.forecasting import ForecastRun, MarketAnomaly

        pred_runs = list(
            (
                await self.session.execute(
                    select(ForecastRun)
                    .where(ForecastRun.organization_id == org_id)
                    .order_by(desc(ForecastRun.created_at))
                    .limit(10)
                )
            )
            .scalars()
            .all()
        )
        open_anoms = list(
            (
                await self.session.execute(
                    select(MarketAnomaly)
                    .where(
                        MarketAnomaly.organization_id == org_id,
                        MarketAnomaly.status == "open",
                    )
                    .order_by(desc(MarketAnomaly.detected_at))
                    .limit(10)
                )
            )
            .scalars()
            .all()
        )
        if pred_runs or open_anoms:
            built["sections"]["predictive_intelligence"] = {
                "forecast_runs": [
                    {
                        "id": str(fr.id),
                        "product": fr.product_title_snapshot,
                        "model_key": fr.model_key,
                        "eligibility_status": fr.eligibility_status,
                        "confidence_tier": fr.confidence_tier,
                        "horizon_days": fr.horizon_days,
                    }
                    for fr in pred_runs
                ],
                "open_anomalies": [
                    {
                        "id": str(an.id),
                        "anomaly_type": an.anomaly_type,
                        "severity": an.severity,
                        "summary": an.summary,
                    }
                    for an in open_anoms
                ],
            }
        report = ExecutiveReport(
            organization_id=org_id,
            analysis_run_id=run.id,
            created_by_id=user.id,
            title=built["title"],
            report_type=built["report_type"],
            country_code=bundle.country_code,
            target_currency=bundle.target_currency,
            window_days=bundle.window_days,
            executive_summary=bundle.executive_summary,
            ai_enhanced=bundle.ai_used,
            ai_provider=bundle.ai_provider,
            ai_model=bundle.ai_model,
            overall_confidence=Decimal(str(bundle.overall_confidence.score)),
            sections=built["sections"],
            markdown_content=built["markdown_content"],
            evidence_refs=built["evidence_refs"],
            limitations=bundle.limitations,
            methodology=bundle.methodology,
            generated_at=bundle.generated_at,
        )
        self.session.add(report)
        await self.session.commit()
        await self.session.refresh(report)
        return _report_orm_to_schema(report)

    async def list_reports(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> dict[str, Any]:
        org_id = await self._resolve_org(user, organization_id)
        if org_id is None:
            return {
                "organization_id": None,
                "total_count": 0,
                "limit": limit,
                "offset": offset,
                "reports": [],
            }
        stmt = (
            select(ExecutiveReport)
            .where(ExecutiveReport.organization_id == org_id)
            .order_by(desc(ExecutiveReport.generated_at))
        )
        rows = list((await self.session.execute(stmt)).scalars().all())
        return {
            "organization_id": org_id,
            "total_count": len(rows),
            "limit": limit,
            "offset": offset,
            "reports": [
                _report_orm_to_schema(r).model_dump(mode="json")
                for r in rows[offset : offset + limit]
            ],
        }

    async def get_report(
        self,
        user: User,
        *,
        report_id: UUID,
        organization_id: UUID | None = None,
    ) -> ExecutiveReportOut:
        org_id = await self._resolve_org(user, organization_id)
        if org_id is None:
            raise AppError("Organization workspace required", code="ORG_REQUIRED", status_code=400)
        stmt = select(ExecutiveReport).where(
            ExecutiveReport.id == report_id,
            ExecutiveReport.organization_id == org_id,
        )
        report = (await self.session.execute(stmt)).scalar_one_or_none()
        if report is None:
            raise AppError(
                "Executive report not found in organization",
                code="EXECUTIVE_REPORT_NOT_FOUND",
                status_code=404,
            )
        return _report_orm_to_schema(report)

    def render_report_html(self, report: ExecutiveReportOut) -> str:
        return self.report_generator.render_html(
            title=report.title,
            markdown_content=report.markdown_content,
            executive_summary=report.executive_summary,
        )

    def render_report_pdf(self, report: ExecutiveReportOut) -> bytes:
        return self.pdf_renderer.render(report)

    @staticmethod
    def _format_overview_response(
        *, bundle: StrategicSynthesisBundle, run_id: UUID | None
    ) -> dict[str, Any]:
        return {
            "analysis_run_id": run_id,
            "organization_id": bundle.organization_id,
            "country_code": bundle.country_code,
            "target_currency": bundle.target_currency,
            "window_days": bundle.window_days,
            "generated_at": bundle.generated_at,
            "executive_summary": bundle.executive_summary,
            "ai_used": bundle.ai_used,
            "ai_provider": bundle.ai_provider,
            "ai_model": bundle.ai_model,
            "overall_confidence": bundle.overall_confidence.model_dump(mode="json"),
            "counts": {
                "competitors_analyzed": len(bundle.competitor_profiles),
                "pricing_strategies": len(bundle.pricing_strategies),
                "positioning_matrices": len(bundle.product_positioning),
                "market_opportunities": len(bundle.market_opportunities),
                "recommendations": len(bundle.recommendations),
                "high_or_critical_recommendations": sum(
                    1
                    for r in bundle.recommendations
                    if r.priority in (RecommendationPriority.CRITICAL, RecommendationPriority.HIGH)
                ),
            },
            "top_recommendations": [r.model_dump(mode="json") for r in bundle.recommendations[:6]],
            "market_opportunities": [
                o.model_dump(mode="json") for o in bundle.market_opportunities[:10]
            ],
            "customer_needs_status": bundle.customer_needs.availability_status,
            "data_quality": bundle.data_quality,
            "limitations": bundle.limitations,
            "methodology": bundle.methodology,
        }

    def _empty_overview(self, *, window_days: int) -> dict[str, Any]:
        now = datetime.now(UTC)
        return {
            "analysis_run_id": None,
            "organization_id": None,
            "country_code": None,
            "target_currency": None,
            "window_days": window_days,
            "generated_at": now,
            "executive_summary": "No active organization workspace found.",
            "ai_used": False,
            "ai_provider": None,
            "ai_model": None,
            "overall_confidence": ConfidenceBreakdown(
                score=0.0,
                tier="insufficient",  # type: ignore[arg-type]
                sample_size_factor=0.0,
                match_factor=0.0,
                freshness_factor=0.0,
                source_diversity_factor=0.0,
                consistency_factor=0.0,
                limiting_factors=["No active organization selected."],
            ).model_dump(mode="json"),
            "counts": {
                "competitors_analyzed": 0,
                "pricing_strategies": 0,
                "positioning_matrices": 0,
                "market_opportunities": 0,
                "recommendations": 0,
                "high_or_critical_recommendations": 0,
            },
            "top_recommendations": [],
            "market_opportunities": [],
            "customer_needs_status": "unavailable",
            "data_quality": {},
            "limitations": ["No active organization selected."],
            "methodology": STRATEGIC_ENGINE_METHODOLOGY,
        }


def _safe_uuid(value: str | None) -> UUID | None:
    if not value:
        return None
    try:
        return UUID(str(value))
    except ValueError:
        return None


def _recommendation_orm_to_schema(row: StrategicRecommendation) -> StrategicRecommendationOut:
    score = float(row.confidence_score)
    conf = ConfidenceBreakdown(
        score=score,
        tier=row.confidence_tier,  # type: ignore[arg-type]
        sample_size_factor=score,
        match_factor=score,
        freshness_factor=score,
        source_diversity_factor=score,
        consistency_factor=1.0,
        limiting_factors=list(row.limitations or []),
    )
    return StrategicRecommendationOut(
        id=row.id,
        recommendation_key=row.recommendation_key,
        category=RecommendationCategory(row.category),
        action_type=row.action_type,
        priority=RecommendationPriority(row.priority),
        priority_score=float(row.priority_score),
        status=RecommendationStatus(row.status),
        title=row.title,
        summary=row.summary,
        measured_facts=list(row.measured_facts or []),
        ai_rationale=row.ai_rationale,
        country_code=row.country_code,
        competitor_id=str(row.competitor_id) if row.competitor_id else None,
        product_id=str(row.product_id) if row.product_id else None,
        confidence=conf,
        evidence_refs=[EvidenceItem.model_validate(e) for e in (row.evidence_refs or [])],
        limitations=list(row.limitations or []),
        methodology=row.methodology or CONFIDENCE_METHODOLOGY,
        reviewed_at=row.reviewed_at,
        review_note=row.review_note,
    )


def _report_orm_to_schema(row: ExecutiveReport) -> ExecutiveReportOut:
    return ExecutiveReportOut(
        id=row.id,
        organization_id=row.organization_id,
        analysis_run_id=row.analysis_run_id,
        title=row.title,
        report_type=row.report_type,
        country_code=row.country_code,
        target_currency=row.target_currency,
        window_days=row.window_days,
        executive_summary=row.executive_summary,
        ai_enhanced=row.ai_enhanced,
        ai_provider=row.ai_provider,
        ai_model=row.ai_model,
        overall_confidence=float(row.overall_confidence),
        sections=dict(row.sections or {}),
        markdown_content=row.markdown_content,
        evidence_refs=[EvidenceItem.model_validate(e) for e in (row.evidence_refs or [])],
        limitations=list(row.limitations or []),
        methodology=row.methodology,
        generated_at=row.generated_at,
    )
