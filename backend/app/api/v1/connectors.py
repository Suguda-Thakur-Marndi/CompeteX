"""Versioned Phase 8 Multi-Source Connector Ecosystem API routes."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Query, status

from app.api.deps import CurrentUser, DbSession, RedisClient
from app.connectors.schemas import (
    ConnectorConfigurationCreateRequest,
    ConnectorConfigurationOut,
    ConnectorConfigurationUpdateRequest,
    ConnectorHealthCheckOut,
    ConnectorRegistryOut,
    ConnectorSyncRunOut,
    ConnectorSyncTriggerRequest,
    ProductMatchEvaluateRequest,
    ProductMatchReviewActionRequest,
    ProductMatchReviewOut,
)
from app.connectors.service import ConnectorEcosystemService
from app.core.config import get_settings

router = APIRouter(prefix="/connectors", tags=["Connector Ecosystem"])


def _svc(session: DbSession, redis_client: RedisClient) -> ConnectorEcosystemService:
    return ConnectorEcosystemService(session, settings=get_settings(), redis_client=redis_client)


@router.get(
    "/registry",
    response_model=list[ConnectorRegistryOut],
    summary="List registered connectors and tenant lifecycle states",
)
async def list_registry(
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
) -> list[ConnectorRegistryOut]:
    return await _svc(session, redis_client).list_registry(
        current_user, organization_id=organization_id
    )


@router.get(
    "/registry/{connector_id}",
    response_model=ConnectorRegistryOut,
    summary="Get registered connector details",
)
async def get_registry_connector(
    connector_id: str,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
) -> ConnectorRegistryOut:
    return await _svc(session, redis_client).get_registry_connector(
        current_user, connector_key=connector_id, organization_id=organization_id
    )


@router.get(
    "/registry/{connector_id}/capabilities",
    summary="Get structured connector capabilities, contracts, and license metadata",
)
async def get_connector_capabilities(
    connector_id: str,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
) -> dict[str, Any]:
    item = await _svc(session, redis_client).get_registry_connector(
        current_user, connector_key=connector_id, organization_id=organization_id
    )
    return {
        "connector_key": item.connector_key,
        "category": item.category.value,
        "supported_countries": item.supported_countries,
        "supported_data_categories": item.supported_data_categories,
        "auth_requirements": item.auth_requirements,
        "permission_requirements": item.permission_requirements,
        "rate_limit_rpm": item.rate_limit_rpm,
        "freshness_sla_hours": item.freshness_sla_hours,
        "requires_target_url": item.requires_target_url,
        "supports_reviews": item.supports_reviews,
        "supports_individual_reviews": item.supports_individual_reviews,
        "capabilities": item.capabilities,
    }


@router.post(
    "/configurations",
    response_model=ConnectorConfigurationOut,
    status_code=status.HTTP_201_CREATED,
    summary="Create a tenant connector configuration with encrypted credentials",
)
async def create_configuration(
    payload: ConnectorConfigurationCreateRequest,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
) -> ConnectorConfigurationOut:
    return await _svc(session, redis_client).create_configuration(current_user, payload)


@router.get(
    "/configurations",
    response_model=list[ConnectorConfigurationOut],
    summary="List tenant connector configurations (secrets redacted)",
)
async def list_configurations(
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
) -> list[ConnectorConfigurationOut]:
    return await _svc(session, redis_client).list_configurations(
        current_user, organization_id=organization_id
    )


@router.get(
    "/configurations/{configuration_id}",
    response_model=ConnectorConfigurationOut,
    summary="Get a single connector configuration (secrets redacted)",
)
async def get_configuration(
    configuration_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
) -> ConnectorConfigurationOut:
    return await _svc(session, redis_client).get_configuration(
        current_user, configuration_id=configuration_id, organization_id=organization_id
    )


@router.patch(
    "/configurations/{configuration_id}",
    response_model=ConnectorConfigurationOut,
    summary="Update connector settings, encrypted credentials, or Source Policy",
)
async def update_configuration(
    configuration_id: UUID,
    payload: ConnectorConfigurationUpdateRequest,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
) -> ConnectorConfigurationOut:
    return await _svc(session, redis_client).update_configuration(
        current_user, configuration_id=configuration_id, payload=payload
    )


@router.delete(
    "/configurations/{configuration_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a tenant connector configuration",
)
async def delete_configuration(
    configuration_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
) -> None:
    await _svc(session, redis_client).delete_configuration(
        current_user, configuration_id=configuration_id, organization_id=organization_id
    )


@router.post(
    "/configurations/{configuration_id}/test",
    response_model=ConnectorHealthCheckOut,
    summary="Actively test connector connectivity, credentials, and Source Policy",
)
async def test_connection(
    configuration_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
) -> ConnectorHealthCheckOut:
    return await _svc(session, redis_client).test_connection(
        current_user, configuration_id=configuration_id, organization_id=organization_id
    )


@router.get(
    "/configurations/{configuration_id}/health",
    response_model=list[ConnectorHealthCheckOut],
    summary="Get health verification history for a connector configuration",
)
async def get_configuration_health(
    configuration_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
) -> list[ConnectorHealthCheckOut]:
    return await _svc(session, redis_client).get_health_history(
        current_user, configuration_id=configuration_id, organization_id=organization_id
    )


@router.post(
    "/configurations/{configuration_id}/sync",
    response_model=ConnectorSyncRunOut,
    status_code=status.HTTP_201_CREATED,
    summary="Execute a governed manual connector synchronization",
)
async def sync_configuration(
    configuration_id: UUID,
    payload: ConnectorSyncTriggerRequest,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
) -> ConnectorSyncRunOut:
    return await _svc(session, redis_client).trigger_sync(
        current_user, configuration_id=configuration_id, payload=payload
    )


@router.get(
    "/sync-runs",
    response_model=list[ConnectorSyncRunOut],
    summary="List connector synchronization history",
)
async def list_sync_runs(
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
    configuration_id: UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[ConnectorSyncRunOut]:
    return await _svc(session, redis_client).list_sync_runs(
        current_user,
        organization_id=organization_id,
        configuration_id=configuration_id,
        limit=limit,
    )


@router.get(
    "/sync-runs/{run_id}",
    response_model=ConnectorSyncRunOut,
    summary="Get detailed connector synchronization run and stage events",
)
async def get_sync_run(
    run_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
) -> ConnectorSyncRunOut:
    return await _svc(session, redis_client).get_sync_run(
        current_user, run_id=run_id, organization_id=organization_id
    )


@router.post(
    "/sync-runs/{run_id}/cancel",
    response_model=ConnectorSyncRunOut,
    summary="Cancel an active or queued connector sync run",
)
async def cancel_sync_run(
    run_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
) -> ConnectorSyncRunOut:
    return await _svc(session, redis_client).cancel_sync_run(
        current_user, run_id=run_id, organization_id=organization_id
    )


@router.get(
    "/coverage",
    summary="Global multi-source coverage & deterministic data quality intelligence",
)
async def get_global_coverage(
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
) -> dict[str, Any]:
    return await _svc(session, redis_client).get_coverage(
        current_user, organization_id=organization_id
    )


@router.get(
    "/coverage/markets",
    summary="Market-by-market coverage and language/currency/timezone metadata",
)
async def get_market_coverage(
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
) -> dict[str, Any]:
    cov = await _svc(session, redis_client).get_coverage(
        current_user, organization_id=organization_id
    )
    return {"organization_id": cov["organization_id"], "markets": cov["markets"]}


@router.get(
    "/coverage/products",
    summary="Product and category completeness coverage audit",
)
async def get_product_coverage(
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
) -> dict[str, Any]:
    cov = await _svc(session, redis_client).get_coverage(
        current_user, organization_id=organization_id
    )
    return {
        "organization_id": cov["organization_id"],
        "categories": cov["categories"],
        "products": cov["products"],
        "missing_fields_audit": cov["summary"]["missing_fields_audit"],
    }


@router.get(
    "/coverage/sources",
    summary="Source-by-source product, price, review, and freshness coverage",
)
async def get_source_coverage(
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
) -> dict[str, Any]:
    cov = await _svc(session, redis_client).get_coverage(
        current_user, organization_id=organization_id
    )
    return {
        "organization_id": cov["organization_id"],
        "sources": cov["sources"],
        "merchants": cov["merchants"],
    }


@router.get(
    "/product-matches",
    response_model=list[ProductMatchReviewOut],
    summary="List candidate cross-source product entity match pairs",
)
async def list_product_matches(
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
    review_status: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[ProductMatchReviewOut]:
    return await _svc(session, redis_client).list_product_matches(
        current_user,
        organization_id=organization_id,
        review_status=review_status,
        limit=limit,
    )


@router.post(
    "/product-matches/evaluate",
    response_model=list[ProductMatchReviewOut],
    summary="Evaluate cross-source catalog products and generate candidate entity matches",
)
async def evaluate_product_matches(
    payload: ProductMatchEvaluateRequest,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
) -> list[ProductMatchReviewOut]:
    return await _svc(session, redis_client).evaluate_product_matches(current_user, payload=payload)


@router.get(
    "/product-matches/{match_id}",
    response_model=ProductMatchReviewOut,
    summary="Get product entity match details and source conflicts",
)
async def get_product_match(
    match_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
    organization_id: UUID | None = Query(default=None),
) -> ProductMatchReviewOut:
    return await _svc(session, redis_client).get_product_match(
        current_user, match_id=match_id, organization_id=organization_id
    )


@router.patch(
    "/product-matches/{match_id}/review",
    response_model=ProductMatchReviewOut,
    summary="Submit human approval or rejection for an ambiguous product match",
)
async def review_product_match(
    match_id: UUID,
    payload: ProductMatchReviewActionRequest,
    current_user: CurrentUser,
    session: DbSession,
    redis_client: RedisClient,
) -> ProductMatchReviewOut:
    return await _svc(session, redis_client).review_product_match(
        current_user, match_id=match_id, payload=payload
    )
