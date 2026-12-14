"""Aggregated router for API v1."""

from fastapi import APIRouter

from app.api.v1 import (
    auth,
    collections,
    health,
    markets,
    organizations,
    products,
    projects,
    proxies,
    sources,
)

api_v1_router = APIRouter()
api_v1_router.include_router(health.router)
api_v1_router.include_router(auth.router)
api_v1_router.include_router(organizations.router)
api_v1_router.include_router(markets.router)
api_v1_router.include_router(projects.router)
api_v1_router.include_router(sources.router)
api_v1_router.include_router(collections.router)
api_v1_router.include_router(products.router)
api_v1_router.include_router(proxies.router)
