"""Aggregated router for API v1."""

from fastapi import APIRouter

from app.api.v1 import (
    agent_research,
    alerts,
    analytics,
    auth,
    autonomous_research,
    changes,
    collections,
    connectors,
    enterprise,
    forecasting,
    health,
    intelligence_providers,
    markets,
    monitoring,
    notifications,
    observability,
    organizations,
    products,
    projects,
    proxies,
    simulations,
    sources,
    strategic_intelligence,
)

api_v1_router = APIRouter()
api_v1_router.include_router(health.router)
api_v1_router.include_router(observability.router)
api_v1_router.include_router(auth.router)
api_v1_router.include_router(enterprise.sso_router)
api_v1_router.include_router(enterprise.governance_router)
api_v1_router.include_router(organizations.router)
api_v1_router.include_router(markets.router)
api_v1_router.include_router(projects.router)
api_v1_router.include_router(sources.router)
api_v1_router.include_router(collections.router)
api_v1_router.include_router(products.router)
api_v1_router.include_router(proxies.router)
api_v1_router.include_router(agent_research.router)
api_v1_router.include_router(intelligence_providers.router)
api_v1_router.include_router(autonomous_research.router)
api_v1_router.include_router(analytics.router)
api_v1_router.include_router(monitoring.router)
api_v1_router.include_router(changes.router)
api_v1_router.include_router(alerts.router)
api_v1_router.include_router(notifications.router)
api_v1_router.include_router(strategic_intelligence.router)
api_v1_router.include_router(simulations.router)
api_v1_router.include_router(connectors.router)
api_v1_router.include_router(forecasting.router)
