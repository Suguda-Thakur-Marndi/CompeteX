"""Tenant-isolated application service for Phase 7 Competitive Strategy Simulations."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from redis.asyncio import Redis
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.agents.llm.provider import BaseModelProvider
from app.analytics.currency_conversion import (
    ANALYTICS_SCALE,
    round_monetary_amount,
    validate_currency_code,
)
from app.analytics.fx_provider import BaseExchangeRateProvider, build_exchange_rate_provider
from app.core.config import Settings
from app.core.exceptions import AppError
from app.database.session import get_session_factory
from app.models.market import Market
from app.models.membership import OrganizationRole
from app.models.product import Product
from app.models.simulation import (
    AssumptionSourceType,
    SimulationAssumption,
    SimulationComparison,
    SimulationComparisonItem,
    SimulationResult,
    SimulationRun,
    SimulationRunStatus,
    SimulationScenario,
    SimulationScenarioStatus,
    SimulationScenarioType,
    SimulationValueStatus,
)
from app.models.user import User
from app.repositories.organization import OrganizationRepository
from app.services.common import require_organization_membership
from app.simulation.comparison import COMPARISON_METHODOLOGY, build_comparison_summary
from app.simulation.engine import CALCULATION_VERSION, SimulationEngine
from app.simulation.export_service import render_simulation_json, render_simulation_pdf
from app.simulation.scenario_validator import validate_scenario_payload
from app.simulation.schemas import (
    SensitivityAnalysisOut,
    SensitivityAnalysisRequest,
    SimulationAssumptionInput,
    SimulationAssumptionOut,
    SimulationBaselineOut,
    SimulationComparisonCreateRequest,
    SimulationComparisonOut,
    SimulationComparisonRowOut,
    SimulationFxRecord,
    SimulationInterpretationOut,
    SimulationResultMetricOut,
    SimulationRunExecuteRequest,
    SimulationRunOut,
    SimulationScenarioCreateRequest,
    SimulationScenarioOut,
    SimulationScenarioUpdateRequest,
)
from app.simulation.sensitivity import run_deterministic_sensitivity
from app.strategic_intelligence.schemas import ConfidenceBreakdown

logger = logging.getLogger(__name__)
WRITE_ROLES = {OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MEMBER}


def _d_or_none(raw: str | None) -> Decimal | None:
    if raw is None:
        return None
    try:
        dec = Decimal(raw)
    except Exception:
        return None
    return dec if dec.is_finite() else None


def _fmt_stored(val: Decimal | None, unit: str | None, currency: str | None) -> str | None:
    if val is None:
        return None
    if unit == "currency" and currency:
        return str(round_monetary_amount(val, currency))
    return str(val.quantize(ANALYTICS_SCALE))


class SimulationService:
    """Enforces tenant isolation, RBAC, atomic persistence, and reproducibility."""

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
        self.org_repo = OrganizationRepository(session)
        self.engine = SimulationEngine(
            settings=settings,
            fx_provider=self.fx_provider,
            model_provider=model_provider,
        )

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

    async def _validate_refs_belong_to_org(
        self,
        *,
        organization_id: UUID,
        product_id: UUID | None,
        market_id: UUID | None,
    ) -> None:
        if product_id is not None:
            prod = await self.session.get(Product, product_id)
            if prod is None or prod.organization_id != organization_id:
                raise AppError(
                    "Referenced product not found in this organization.",
                    code="PRODUCT_NOT_FOUND",
                    status_code=404,
                )
        if market_id is not None:
            mkt = await self.session.get(Market, market_id)
            if mkt is None:
                raise AppError(
                    "Referenced market not found.",
                    code="MARKET_NOT_FOUND",
                    status_code=404,
                )

    @staticmethod
    def _scenario_to_out(row: SimulationScenario) -> SimulationScenarioOut:
        sorted_runs = sorted(row.runs, key=lambda r: r.created_at, reverse=True)
        latest = sorted_runs[0] if sorted_runs else None
        return SimulationScenarioOut(
            id=row.id,
            organization_id=row.organization_id,
            created_by=row.created_by,
            name=row.name,
            description=row.description,
            scenario_type=SimulationScenarioType(row.scenario_type),
            market_id=row.market_id,
            product_id=row.product_id,
            target_currency=row.target_currency,
            status=SimulationScenarioStatus(row.status),
            config_payload=dict(row.config_payload or {}),
            assumptions=[
                SimulationAssumptionOut(
                    id=str(a.id),
                    assumption_key=a.assumption_key,
                    assumption_value=a.assumption_value,
                    numeric_value=str(a.numeric_value) if a.numeric_value is not None else None,
                    unit=a.unit,
                    currency=a.currency,
                    source_type=AssumptionSourceType(a.source_type),
                    source_reference=a.source_reference,
                    created_at=a.created_at,
                    updated_at=a.updated_at,
                )
                for a in sorted(row.assumptions, key=lambda x: x.assumption_key)
            ],
            latest_run_id=latest.id if latest else None,
            latest_run_status=SimulationRunStatus(latest.status) if latest else None,
            archived_at=row.archived_at,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )

    @staticmethod
    def _run_to_out(
        row: SimulationRun,
        *,
        scenario: SimulationScenario | None = None,
    ) -> SimulationRunOut:
        sc = scenario or row.scenario
        fx_list = [
            SimulationFxRecord.model_validate(item)
            for item in (row.fx_provenance or {}).get("records", [])
        ]
        conf_bd = (
            ConfidenceBreakdown.model_validate(row.confidence_breakdown)
            if row.confidence_breakdown
            else None
        )
        interp = (
            SimulationInterpretationOut.model_validate(row.ai_interpretation)
            if row.ai_interpretation
            else None
        )
        return SimulationRunOut(
            id=row.id,
            organization_id=row.organization_id,
            scenario_id=row.scenario_id,
            scenario_name=sc.name if sc else None,
            scenario_type=SimulationScenarioType(sc.scenario_type) if sc else None,
            created_by=row.created_by,
            calculation_version=row.calculation_version,
            status=SimulationRunStatus(row.status),
            baseline_snapshot=SimulationBaselineOut.model_validate(row.baseline_snapshot or {}),
            assumptions_snapshot=[
                SimulationAssumptionOut.model_validate(item)
                for item in (row.assumptions_snapshot or [])
            ],
            results=[
                SimulationResultMetricOut(
                    id=res.id,
                    metric_key=res.metric_key,
                    metric_label=res.metric_label,
                    category=res.category,
                    baseline_value=_fmt_stored(res.baseline_value, res.unit, res.currency),
                    simulated_value=_fmt_stored(res.simulated_value, res.unit, res.currency),
                    difference_value=_fmt_stored(res.difference_value, res.unit, res.currency),
                    percentage_difference=str(res.percentage_difference)
                    if res.percentage_difference is not None
                    else None,
                    display_value=res.display_value,
                    value_status=SimulationValueStatus(res.value_status),
                    unit=res.unit,
                    currency=res.currency,
                    formula_id=res.formula_id,
                    rounding_policy=res.rounding_policy,
                    methodology=res.methodology,
                    confidence=float(res.confidence) if res.confidence is not None else None,
                    evidence_metadata=dict(res.evidence_metadata or {}),
                    calculated_at=res.calculated_at,
                )
                for res in row.results
            ],
            fx_provenance=fx_list,
            confidence_score=float(row.confidence_score)
            if row.confidence_score is not None
            else None,
            confidence_tier=row.confidence_tier,
            confidence_breakdown=conf_bd,
            warnings=list(row.warnings or []),
            evidence_metadata=dict(row.evidence_metadata or {}),
            ai_interpretation=interp,
            started_at=row.started_at,
            completed_at=row.completed_at,
            error_details=row.error_details,
            created_at=row.created_at,
        )

    async def create_scenario(
        self, user: User, payload: SimulationScenarioCreateRequest
    ) -> SimulationScenarioOut:
        org_id = await self._resolve_org(user, payload.organization_id, allowed_roles=WRITE_ROLES)
        if org_id is None:
            raise AppError(
                "User is not a member of any organization.",
                code="ORG_MEMBERSHIP_REQUIRED",
                status_code=403,
            )

        norm_curr, clean_config = validate_scenario_payload(
            scenario_type=payload.scenario_type,
            target_currency=payload.target_currency,
            config_payload=payload.config_payload,
            assumptions=payload.assumptions,
        )
        await self._validate_refs_belong_to_org(
            organization_id=org_id,
            product_id=payload.product_id,
            market_id=payload.market_id,
        )

        scenario = SimulationScenario(
            organization_id=org_id,
            created_by=user.id,
            name=payload.name.strip(),
            description=payload.description,
            scenario_type=payload.scenario_type.value,
            market_id=payload.market_id,
            product_id=payload.product_id,
            target_currency=norm_curr,
            status=payload.status.value,
            config_payload=clean_config,
        )
        self.session.add(scenario)
        await self.session.flush()

        for item in payload.assumptions:
            num_val = _d_or_none(str(item.assumption_value))
            self.session.add(
                SimulationAssumption(
                    organization_id=org_id,
                    scenario_id=scenario.id,
                    assumption_key=item.assumption_key.strip().lower(),
                    assumption_value=str(item.assumption_value),
                    numeric_value=num_val,
                    unit=item.unit,
                    currency=item.currency.upper() if item.currency else None,
                    source_type=item.source_type.value,
                    source_reference=item.source_reference,
                )
            )
        await self.session.commit()

        return await self.get_scenario(user, scenario_id=scenario.id, organization_id=org_id)

    async def list_scenarios(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
        scenario_type: str | None = None,
        status_filter: str | None = None,
        include_archived: bool = False,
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
                "scenarios": [],
            }

        stmt = (
            select(SimulationScenario)
            .options(
                selectinload(SimulationScenario.assumptions), selectinload(SimulationScenario.runs)
            )
            .where(SimulationScenario.organization_id == org_id)
            .order_by(desc(SimulationScenario.updated_at))
        )
        if scenario_type:
            stmt = stmt.where(SimulationScenario.scenario_type == scenario_type)
        if status_filter:
            stmt = stmt.where(SimulationScenario.status == status_filter)
        elif not include_archived:
            stmt = stmt.where(
                SimulationScenario.status != SimulationScenarioStatus.ARCHIVED.value,
                SimulationScenario.archived_at.is_(None),
            )

        all_rows = list((await self.session.execute(stmt)).scalars().all())
        paged = all_rows[offset : offset + limit]
        return {
            "organization_id": str(org_id),
            "total_count": len(all_rows),
            "limit": limit,
            "offset": offset,
            "scenarios": [self._scenario_to_out(r).model_dump(mode="json") for r in paged],
        }

    async def get_scenario(
        self,
        user: User,
        *,
        scenario_id: UUID,
        organization_id: UUID | None = None,
    ) -> SimulationScenarioOut:
        org_id = await self._resolve_org(user, organization_id)
        stmt = (
            select(SimulationScenario)
            .options(
                selectinload(SimulationScenario.assumptions), selectinload(SimulationScenario.runs)
            )
            .where(SimulationScenario.id == scenario_id)
        )
        if org_id is not None:
            stmt = stmt.where(SimulationScenario.organization_id == org_id)
        row = (await self.session.execute(stmt)).scalar_one_or_none()
        if row is None:
            raise AppError(
                f"Simulation scenario {scenario_id} not found.",
                code="SIMULATION_SCENARIO_NOT_FOUND",
                status_code=404,
            )
        await require_organization_membership(
            self.session, organization_id=row.organization_id, user_id=user.id
        )
        return self._scenario_to_out(row)

    async def update_scenario(
        self,
        user: User,
        *,
        scenario_id: UUID,
        payload: SimulationScenarioUpdateRequest,
    ) -> SimulationScenarioOut:
        org_id = await self._resolve_org(user, payload.organization_id, allowed_roles=WRITE_ROLES)
        stmt = (
            select(SimulationScenario)
            .options(
                selectinload(SimulationScenario.assumptions), selectinload(SimulationScenario.runs)
            )
            .where(SimulationScenario.id == scenario_id)
        )
        if org_id is not None:
            stmt = stmt.where(SimulationScenario.organization_id == org_id)
        row = (await self.session.execute(stmt)).scalar_one_or_none()
        if row is None:
            raise AppError(
                f"Simulation scenario {scenario_id} not found.",
                code="SIMULATION_SCENARIO_NOT_FOUND",
                status_code=404,
            )
        await require_organization_membership(
            self.session,
            organization_id=row.organization_id,
            user_id=user.id,
            allowed_roles=WRITE_ROLES,
        )
        if row.archived_at is not None or row.status == SimulationScenarioStatus.ARCHIVED.value:
            raise AppError(
                "Archived scenario preserves historical audit provenance and cannot be modified.",
                code="SIMULATION_SCENARIO_ARCHIVED",
                status_code=409,
            )

        eff_curr = (
            payload.target_currency if payload.target_currency is not None else row.target_currency
        )
        eff_cfg = (
            payload.config_payload
            if payload.config_payload is not None
            else dict(row.config_payload or {})
        )
        eff_assumptions = (
            payload.assumptions
            if payload.assumptions is not None
            else [
                SimulationAssumptionInput(
                    assumption_key=a.assumption_key,
                    assumption_value=a.assumption_value,
                    unit=a.unit,
                    currency=a.currency,
                    source_type=AssumptionSourceType(a.source_type),
                    source_reference=a.source_reference,
                )
                for a in row.assumptions
            ]
        )

        norm_curr, clean_cfg = validate_scenario_payload(
            scenario_type=SimulationScenarioType(row.scenario_type),
            target_currency=eff_curr,
            config_payload=eff_cfg,
            assumptions=eff_assumptions,
        )
        eff_prod_id = (
            payload.product_id if "product_id" in payload.model_fields_set else row.product_id
        )
        eff_mkt_id = payload.market_id if "market_id" in payload.model_fields_set else row.market_id
        await self._validate_refs_belong_to_org(
            organization_id=row.organization_id, product_id=eff_prod_id, market_id=eff_mkt_id
        )

        if payload.name is not None:
            row.name = payload.name.strip()
        if "description" in payload.model_fields_set:
            row.description = payload.description
        if "market_id" in payload.model_fields_set:
            row.market_id = payload.market_id
        if "product_id" in payload.model_fields_set:
            row.product_id = payload.product_id
        if payload.target_currency is not None:
            row.target_currency = norm_curr
        if payload.status is not None:
            row.status = payload.status.value
        row.config_payload = clean_cfg

        if payload.assumptions is not None:
            row.assumptions.clear()
            await self.session.flush()
            for item in payload.assumptions:
                row.assumptions.append(
                    SimulationAssumption(
                        organization_id=row.organization_id,
                        scenario_id=row.id,
                        assumption_key=item.assumption_key.strip().lower(),
                        assumption_value=str(item.assumption_value),
                        numeric_value=_d_or_none(str(item.assumption_value)),
                        unit=item.unit,
                        currency=item.currency.upper() if item.currency else None,
                        source_type=item.source_type.value,
                        source_reference=item.source_reference,
                    )
                )

        await self.session.commit()
        return await self.get_scenario(
            user, scenario_id=row.id, organization_id=row.organization_id
        )

    async def delete_scenario(
        self,
        user: User,
        *,
        scenario_id: UUID,
        organization_id: UUID | None = None,
    ) -> None:
        org_id = await self._resolve_org(user, organization_id, allowed_roles=WRITE_ROLES)
        stmt = select(SimulationScenario).where(SimulationScenario.id == scenario_id)
        if org_id is not None:
            stmt = stmt.where(SimulationScenario.organization_id == org_id)
        row = (await self.session.execute(stmt)).scalar_one_or_none()
        if row is None:
            raise AppError(
                f"Simulation scenario {scenario_id} not found.",
                code="SIMULATION_SCENARIO_NOT_FOUND",
                status_code=404,
            )
        await require_organization_membership(
            self.session,
            organization_id=row.organization_id,
            user_id=user.id,
            allowed_roles=WRITE_ROLES,
        )
        runs_count = int(
            (
                await self.session.scalar(
                    select(func.count(SimulationRun.id)).where(SimulationRun.scenario_id == row.id)
                )
            )
            or 0
        )
        if runs_count > 0:
            # Preserve immutable historical execution snapshots & comparisons via archival.
            row.status = SimulationScenarioStatus.ARCHIVED.value
            row.archived_at = row.archived_at or datetime.now(UTC)
            await self.session.commit()
            return

        await self.session.delete(row)
        await self.session.commit()

    async def run_scenario(
        self,
        user: User,
        *,
        scenario_id: UUID,
        payload: SimulationRunExecuteRequest,
    ) -> SimulationRunOut:
        org_id = await self._resolve_org(user, payload.organization_id, allowed_roles=WRITE_ROLES)
        stmt = (
            select(SimulationScenario)
            .options(selectinload(SimulationScenario.assumptions))
            .where(SimulationScenario.id == scenario_id)
        )
        if org_id is not None:
            stmt = stmt.where(SimulationScenario.organization_id == org_id)
        scenario = (await self.session.execute(stmt)).scalar_one_or_none()
        if scenario is None:
            raise AppError(
                f"Simulation scenario {scenario_id} not found.",
                code="SIMULATION_SCENARIO_NOT_FOUND",
                status_code=404,
            )
        await require_organization_membership(
            self.session,
            organization_id=scenario.organization_id,
            user_id=user.id,
            allowed_roles=WRITE_ROLES,
        )
        if (
            scenario.archived_at is not None
            or scenario.status == SimulationScenarioStatus.ARCHIVED.value
        ):
            raise AppError(
                "Archived scenario preserves historical audit provenance and cannot be "
                "re-executed.",
                code="SIMULATION_SCENARIO_ARCHIVED",
                status_code=409,
            )

        if payload.target_currency:
            try:
                validate_currency_code(payload.target_currency)
            except ValueError as exc:
                raise AppError(str(exc), code="INVALID_CURRENCY_CODE", status_code=422) from exc

        # Idempotent duplicate execution protection
        if payload.idempotency_key:
            existing_stmt = (
                select(SimulationRun)
                .options(selectinload(SimulationRun.results), selectinload(SimulationRun.scenario))
                .where(
                    SimulationRun.scenario_id == scenario.id,
                    SimulationRun.idempotency_key == payload.idempotency_key,
                )
            )
            existing = (await self.session.execute(existing_stmt)).scalar_one_or_none()
            if existing is not None:
                return self._run_to_out(existing)

        started_at = datetime.now(UTC)
        explicit_assumptions = [
            SimulationAssumptionInput(
                assumption_key=a.assumption_key,
                assumption_value=a.assumption_value,
                unit=a.unit,
                currency=a.currency,
                source_type=AssumptionSourceType(a.source_type),
                source_reference=a.source_reference,
            )
            for a in scenario.assumptions
        ]

        run_row = SimulationRun(
            organization_id=scenario.organization_id,
            scenario_id=scenario.id,
            created_by=user.id,
            idempotency_key=payload.idempotency_key,
            calculation_version=CALCULATION_VERSION,
            status=SimulationRunStatus.RUNNING.value,
            started_at=started_at,
        )
        self.session.add(run_row)
        await self.session.flush()

        try:
            (
                baseline,
                assumptions_out,
                results,
                fx_records,
                confidence,
                warnings,
                interpretation,
            ) = await self.engine.execute(
                self.session,
                scenario=scenario,
                explicit_assumptions=explicit_assumptions,
                request=payload,
            )
        except Exception as exc:
            run_row.status = SimulationRunStatus.FAILED.value
            run_row.completed_at = datetime.now(UTC)
            run_row.error_details = str(exc)[:1000]
            await self.session.commit()
            if isinstance(exc, AppError):
                raise
            logger.exception("Simulation run failed for scenario %s", scenario.id)
            raise AppError(
                f"Simulation execution failed: {exc}",
                code="SIMULATION_EXECUTION_ERROR",
                status_code=500,
            ) from exc

        run_row.baseline_snapshot = baseline.model_dump(mode="json")
        run_row.assumptions_snapshot = [a.model_dump(mode="json") for a in assumptions_out]
        run_row.fx_provenance = {"records": [f.model_dump(mode="json") for f in fx_records]}
        run_row.confidence_score = Decimal(str(confidence.score))
        run_row.confidence_tier = confidence.tier.value
        run_row.confidence_breakdown = confidence.model_dump(mode="json")
        run_row.warnings = warnings
        run_row.evidence_metadata = {
            "evidence_count": len(baseline.evidence_refs),
            "missing_fields": baseline.missing_fields,
            "limitations": baseline.limitations,
            "calculation_version": CALCULATION_VERSION,
        }
        run_row.ai_interpretation = interpretation.model_dump(mode="json")
        run_row.status = SimulationRunStatus.COMPLETED.value
        run_row.completed_at = datetime.now(UTC)
        if scenario.status == SimulationScenarioStatus.DRAFT.value:
            scenario.status = SimulationScenarioStatus.ACTIVE.value

        for m in results:
            self.session.add(
                SimulationResult(
                    simulation_run_id=run_row.id,
                    metric_key=m.metric_key,
                    metric_label=m.metric_label,
                    category=m.category,
                    baseline_value=_d_or_none(m.baseline_value),
                    simulated_value=_d_or_none(m.simulated_value),
                    difference_value=_d_or_none(m.difference_value),
                    percentage_difference=_d_or_none(m.percentage_difference),
                    display_value=m.display_value,
                    value_status=m.value_status.value,
                    unit=m.unit,
                    currency=m.currency,
                    formula_id=m.formula_id,
                    rounding_policy=m.rounding_policy,
                    methodology=m.methodology,
                    confidence=Decimal(str(confidence.score)),
                    evidence_metadata=m.evidence_metadata,
                    calculated_at=m.calculated_at,
                )
            )
        await self.session.commit()
        return await self.get_run(user, run_id=run_row.id, organization_id=scenario.organization_id)

    async def list_runs(
        self,
        user: User,
        *,
        organization_id: UUID | None = None,
        scenario_id: UUID | None = None,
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
                "runs": [],
            }

        stmt = (
            select(SimulationRun)
            .options(selectinload(SimulationRun.results), selectinload(SimulationRun.scenario))
            .where(SimulationRun.organization_id == org_id)
            .order_by(desc(SimulationRun.created_at))
        )
        if scenario_id is not None:
            stmt = stmt.where(SimulationRun.scenario_id == scenario_id)

        all_rows = list((await self.session.execute(stmt)).scalars().all())
        paged = all_rows[offset : offset + limit]
        return {
            "organization_id": str(org_id),
            "total_count": len(all_rows),
            "limit": limit,
            "offset": offset,
            "runs": [self._run_to_out(r).model_dump(mode="json") for r in paged],
        }

    async def get_run(
        self,
        user: User,
        *,
        run_id: UUID,
        organization_id: UUID | None = None,
    ) -> SimulationRunOut:
        org_id = await self._resolve_org(user, organization_id)
        stmt = (
            select(SimulationRun)
            .options(selectinload(SimulationRun.results), selectinload(SimulationRun.scenario))
            .where(SimulationRun.id == run_id)
        )
        if org_id is not None:
            stmt = stmt.where(SimulationRun.organization_id == org_id)
        row = (await self.session.execute(stmt)).scalar_one_or_none()
        if row is None:
            raise AppError(
                f"Simulation run {run_id} not found.",
                code="SIMULATION_RUN_NOT_FOUND",
                status_code=404,
            )
        await require_organization_membership(
            self.session, organization_id=row.organization_id, user_id=user.id
        )
        return self._run_to_out(row)

    async def compute_sensitivity(
        self,
        user: User,
        *,
        run_id: UUID,
        payload: SensitivityAnalysisRequest,
    ) -> SensitivityAnalysisOut:
        org_id = await self._resolve_org(user, payload.organization_id, allowed_roles=WRITE_ROLES)
        stmt = (
            select(SimulationRun)
            .options(selectinload(SimulationRun.results), selectinload(SimulationRun.scenario))
            .where(SimulationRun.id == run_id)
        )
        if org_id is not None:
            stmt = stmt.where(SimulationRun.organization_id == org_id)
        row = (await self.session.execute(stmt)).scalar_one_or_none()
        if row is None or row.scenario is None:
            raise AppError(
                f"Simulation run {run_id} not found.",
                code="SIMULATION_RUN_NOT_FOUND",
                status_code=404,
            )
        await require_organization_membership(
            self.session,
            organization_id=row.organization_id,
            user_id=user.id,
            allowed_roles=WRITE_ROLES,
        )
        if row.status != SimulationRunStatus.COMPLETED.value:
            raise AppError(
                "Sensitivity analysis requires a completed simulation run.",
                code="SIMULATION_RUN_INCOMPLETE",
                status_code=422,
            )

        run_out = self._run_to_out(row)
        return run_deterministic_sensitivity(
            run_id=row.id,
            scenario_id=row.scenario_id,
            scenario_type=SimulationScenarioType(row.scenario.scenario_type),
            config_payload=dict(row.scenario.config_payload or {}),
            baseline=run_out.baseline_snapshot,
            assumptions=run_out.assumptions_snapshot,
            request=payload,
        )

    async def create_comparison(
        self,
        user: User,
        payload: SimulationComparisonCreateRequest,
    ) -> SimulationComparisonOut:
        org_id = await self._resolve_org(user, payload.organization_id, allowed_roles=WRITE_ROLES)
        if org_id is None:
            raise AppError(
                "User is not a member of any organization.",
                code="ORG_MEMBERSHIP_REQUIRED",
                status_code=403,
            )
        if payload.target_currency:
            try:
                validate_currency_code(payload.target_currency)
            except ValueError as exc:
                raise AppError(str(exc), code="INVALID_CURRENCY_CODE", status_code=422) from exc

        dedup_ids = list(dict.fromkeys(payload.run_ids))
        stmt = (
            select(SimulationRun)
            .options(selectinload(SimulationRun.results), selectinload(SimulationRun.scenario))
            .where(
                SimulationRun.organization_id == org_id,
                SimulationRun.id.in_(dedup_ids),
            )
        )
        fetched = {
            r.id: self._run_to_out(r) for r in (await self.session.execute(stmt)).scalars().all()
        }
        ordered_runs = [fetched[rid] for rid in dedup_ids if rid in fetched]
        if len(ordered_runs) != len(dedup_ids):
            raise AppError(
                "One or more selected simulation runs were not found in this organization.",
                code="SIMULATION_RUN_NOT_FOUND",
                status_code=404,
            )

        rows, metric_matrix, comp_warnings = build_comparison_summary(
            runs=ordered_runs,
            target_currency=payload.target_currency.upper() if payload.target_currency else None,
        )

        comp = SimulationComparison(
            organization_id=org_id,
            name=payload.name.strip(),
            description=payload.description,
            created_by=user.id,
            target_currency=payload.target_currency.upper() if payload.target_currency else None,
            comparison_summary={
                "rows": [r.model_dump(mode="json") for r in rows],
                "metric_matrix": metric_matrix,
                "comparability_warnings": comp_warnings,
                "methodology": COMPARISON_METHODOLOGY,
            },
        )
        self.session.add(comp)
        await self.session.flush()

        for idx, run in enumerate(ordered_runs):
            self.session.add(
                SimulationComparisonItem(
                    comparison_id=comp.id,
                    simulation_run_id=run.id,
                    display_order=idx,
                )
            )
        await self.session.commit()
        return await self.get_comparison(user, comparison_id=comp.id, organization_id=org_id)

    async def list_comparisons(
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
                "comparisons": [],
            }
        stmt = (
            select(SimulationComparison)
            .where(SimulationComparison.organization_id == org_id)
            .order_by(desc(SimulationComparison.created_at))
        )
        rows = list((await self.session.execute(stmt)).scalars().all())
        paged = rows[offset : offset + limit]
        return {
            "organization_id": str(org_id),
            "total_count": len(rows),
            "limit": limit,
            "offset": offset,
            "comparisons": [self._comparison_to_out(c).model_dump(mode="json") for c in paged],
        }

    async def get_comparison(
        self,
        user: User,
        *,
        comparison_id: UUID,
        organization_id: UUID | None = None,
    ) -> SimulationComparisonOut:
        org_id = await self._resolve_org(user, organization_id)
        stmt = select(SimulationComparison).where(SimulationComparison.id == comparison_id)
        if org_id is not None:
            stmt = stmt.where(SimulationComparison.organization_id == org_id)
        row = (await self.session.execute(stmt)).scalar_one_or_none()
        if row is None:
            raise AppError(
                f"Simulation comparison {comparison_id} not found.",
                code="SIMULATION_COMPARISON_NOT_FOUND",
                status_code=404,
            )
        await require_organization_membership(
            self.session, organization_id=row.organization_id, user_id=user.id
        )
        return self._comparison_to_out(row)

    @staticmethod
    def _comparison_to_out(row: SimulationComparison) -> SimulationComparisonOut:
        summary = dict(row.comparison_summary or {})
        return SimulationComparisonOut(
            id=row.id,
            organization_id=row.organization_id,
            name=row.name,
            description=row.description,
            created_by=row.created_by,
            target_currency=row.target_currency,
            rows=[SimulationComparisonRowOut.model_validate(x) for x in summary.get("rows", [])],
            metric_matrix=list(summary.get("metric_matrix", [])),
            comparability_warnings=list(summary.get("comparability_warnings", [])),
            methodology=str(summary.get("methodology", COMPARISON_METHODOLOGY)),
            created_at=row.created_at,
        )

    @staticmethod
    def export_run_json(run: SimulationRunOut) -> str:
        return render_simulation_json(run)

    @staticmethod
    def export_run_pdf(run: SimulationRunOut) -> bytes:
        return render_simulation_pdf(run)
