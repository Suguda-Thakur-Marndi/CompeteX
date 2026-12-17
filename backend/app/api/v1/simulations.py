"""Versioned Phase 7 Competitive Strategy Simulation & What-If Planning endpoints."""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Response, status

from app.api.deps import CurrentUser, DbSession, RedisClient
from app.core.config import get_settings
from app.simulation.schemas import (
    SensitivityAnalysisOut,
    SensitivityAnalysisRequest,
    SimulationComparisonCreateRequest,
    SimulationComparisonOut,
    SimulationResultMetricOut,
    SimulationRunExecuteRequest,
    SimulationRunOut,
    SimulationScenarioCreateRequest,
    SimulationScenarioOut,
    SimulationScenarioUpdateRequest,
)
from app.simulation.service import SimulationService

router = APIRouter(prefix="/simulations", tags=["Strategy Simulations"])


def _svc(session: DbSession, redis_client: RedisClient) -> SimulationService:
    return SimulationService(session, settings=get_settings(), redis_client=redis_client)


@router.post(
    "/scenarios",
    response_model=SimulationScenarioOut,
    status_code=status.HTTP_201_CREATED,
    summary="Create a validated what-if strategy simulation scenario",
)
async def create_scenario(
    payload: SimulationScenarioCreateRequest,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
) -> SimulationScenarioOut:
    return await _svc(session, redis_client).create_scenario(current_user, payload)


@router.get(
    "/scenarios",
    summary="List organization simulation scenarios",
)
async def list_scenarios(
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
    scenario_type: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    include_archived: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return await _svc(session, redis_client).list_scenarios(
        current_user,
        organization_id=organization_id,
        scenario_type=scenario_type,
        status_filter=status_filter,
        include_archived=include_archived,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/scenarios/{scenario_id}",
    response_model=SimulationScenarioOut,
    summary="Get a simulation scenario and its attributed assumptions",
)
async def get_scenario(
    scenario_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
) -> SimulationScenarioOut:
    return await _svc(session, redis_client).get_scenario(
        current_user, scenario_id=scenario_id, organization_id=organization_id
    )


@router.patch(
    "/scenarios/{scenario_id}",
    response_model=SimulationScenarioOut,
    summary="Update scenario parameters or assumptions without mutating historical runs",
)
async def update_scenario(
    scenario_id: UUID,
    payload: SimulationScenarioUpdateRequest,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
) -> SimulationScenarioOut:
    return await _svc(session, redis_client).update_scenario(
        current_user, scenario_id=scenario_id, payload=payload
    )


@router.delete(
    "/scenarios/{scenario_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Safely archive executed simulation scenarios or delete unused drafts",
)
async def delete_scenario(
    scenario_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
) -> None:
    await _svc(session, redis_client).delete_scenario(
        current_user, scenario_id=scenario_id, organization_id=organization_id
    )


@router.post(
    "/scenarios/{scenario_id}/run",
    response_model=SimulationRunOut,
    status_code=status.HTTP_201_CREATED,
    summary="Execute a deterministic simulation run and persist immutable snapshots & metrics",
)
async def run_scenario(
    scenario_id: UUID,
    payload: SimulationRunExecuteRequest,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
) -> SimulationRunOut:
    return await _svc(session, redis_client).run_scenario(
        current_user, scenario_id=scenario_id, payload=payload
    )


@router.get(
    "/runs",
    summary="List persisted simulation runs",
)
async def list_runs(
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
    scenario_id: UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return await _svc(session, redis_client).list_runs(
        current_user,
        organization_id=organization_id,
        scenario_id=scenario_id,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/runs/{run_id}",
    response_model=SimulationRunOut,
    summary="Get complete persisted simulation run details",
)
async def get_run(
    run_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
) -> SimulationRunOut:
    return await _svc(session, redis_client).get_run(
        current_user, run_id=run_id, organization_id=organization_id
    )


@router.get(
    "/runs/{run_id}/results",
    response_model=list[SimulationResultMetricOut],
    summary="Get calculated Decimal metrics and provenance for a simulation run",
)
async def get_run_results(
    run_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
) -> list[SimulationResultMetricOut]:
    run = await _svc(session, redis_client).get_run(
        current_user, run_id=run_id, organization_id=organization_id
    )
    return run.results


@router.post(
    "/runs/{run_id}/sensitivity",
    response_model=SensitivityAnalysisOut,
    summary="Evaluate deterministic parameter sensitivity ranges against a simulation run",
)
async def analyze_run_sensitivity(
    run_id: UUID,
    payload: SensitivityAnalysisRequest,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
) -> SensitivityAnalysisOut:
    return await _svc(session, redis_client).compute_sensitivity(
        current_user, run_id=run_id, payload=payload
    )


@router.get(
    "/runs/{run_id}/export",
    summary="Export a persisted simulation run in json or pdf format",
)
async def export_simulation_run(
    run_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
    export_format: Literal["json", "pdf"] = Query(default="json", alias="format"),
) -> Response:
    svc = _svc(session, redis_client)
    run = await svc.get_run(current_user, run_id=run_id, organization_id=organization_id)
    filename_base = f"competex-simulation-{str(run.id)[:8]}"
    if export_format == "pdf":
        pdf_bytes = svc.export_run_pdf(run)
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{filename_base}.pdf"'},
        )
    return Response(
        content=svc.export_run_json(run),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{filename_base}.json"'},
    )


@router.post(
    "/comparisons",
    response_model=SimulationComparisonOut,
    status_code=status.HTTP_201_CREATED,
    summary="Create and persist a side-by-side comparison across comparable simulation runs",
)
async def create_comparison(
    payload: SimulationComparisonCreateRequest,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
) -> SimulationComparisonOut:
    return await _svc(session, redis_client).create_comparison(current_user, payload)


@router.get(
    "/comparisons",
    summary="List saved simulation scenario comparisons",
)
async def list_comparisons(
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return await _svc(session, redis_client).list_comparisons(
        current_user, organization_id=organization_id, limit=limit, offset=offset
    )


@router.get(
    "/comparisons/{comparison_id}",
    response_model=SimulationComparisonOut,
    summary="Get a persisted scenario comparison matrix",
)
async def get_comparison(
    comparison_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
) -> SimulationComparisonOut:
    return await _svc(session, redis_client).get_comparison(
        current_user, comparison_id=comparison_id, organization_id=organization_id
    )
