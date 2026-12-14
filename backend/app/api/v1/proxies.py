"""Proxy infrastructure health endpoints (never exposes credentials)."""

from fastapi import APIRouter, Query

from app.api.deps import CurrentUser, JobManagerDep
from app.schemas.collection import ProxyHealthResponse
from app.services.collection import ProxyStatusService

router = APIRouter(prefix="/proxies", tags=["Proxies"])


@router.get(
    "/health",
    response_model=ProxyHealthResponse,
    summary="Get proxy configuration status and optional gateway health check",
)
async def get_proxy_health(
    _: CurrentUser,
    job_manager: JobManagerDep,
    country_code: str | None = Query(default=None, min_length=2, max_length=2),
    live_probe: bool = Query(default=False),
) -> ProxyHealthResponse:
    """Return sanitized proxy infrastructure status without exposing credentials."""
    return await ProxyStatusService(job_manager.proxy_manager).get_health(
        country_code=country_code,
        run_live_probe=live_probe,
    )
