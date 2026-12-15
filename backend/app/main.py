"""FastAPI application factory and runtime entrypoint."""

import logging
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_v1_router
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging, request_id_ctx
from app.database.session import close_connections
from app.jobs.manager import get_job_manager, reset_job_manager
from app.jobs.research_manager import get_research_manager, reset_research_manager
from app.monitoring.manager import get_monitoring_manager, reset_monitoring_manager

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Manage application startup, background collection/agent/monitoring workers, and shutdown."""
    settings = get_settings()
    logger.info("Starting %s (%s)", settings.app_name, settings.environment)
    job_manager = get_job_manager() if settings.job_worker_enabled else None
    research_manager = get_research_manager() if settings.agent_worker_enabled else None
    monitoring_manager = get_monitoring_manager() if settings.monitoring_worker_enabled else None
    if job_manager is not None:
        await job_manager.start_worker()
    if monitoring_manager is not None and research_manager is not None:
        research_manager.add_scheduler_hook(monitoring_manager.run_scheduler_tick)
    if research_manager is not None:
        await research_manager.start_worker()
    if monitoring_manager is not None:
        await monitoring_manager.start_worker()
    try:
        yield
    finally:
        if monitoring_manager is not None:
            await monitoring_manager.stop_worker()
            reset_monitoring_manager()
        if research_manager is not None:
            await research_manager.stop_worker()
            reset_research_manager()
        if job_manager is not None:
            await job_manager.stop_worker()
            reset_job_manager()
        await close_connections()
        logger.info("Shutdown complete for %s", settings.app_name)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    runtime_settings = settings or get_settings()
    configure_logging(runtime_settings.log_level)

    app = FastAPI(
        title=runtime_settings.app_name,
        version=runtime_settings.app_version,
        docs_url="/docs" if runtime_settings.environment != "production" else None,
        redoc_url="/redoc" if runtime_settings.environment != "production" else None,
        lifespan=lifespan,
    )

    register_exception_handlers(app)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=runtime_settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )

    @app.middleware("http")
    async def attach_request_context(request: Request, call_next) -> Response:
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        token = request_id_ctx.set(request_id)
        start = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            request_id_ctx.reset(token)
        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
        response.headers["X-Request-ID"] = request_id
        logger.info(
            "%s %s -> %s (%.2f ms)",
            request.method,
            request.url.path,
            response.status_code,
            elapsed_ms,
        )
        return response

    app.include_router(api_v1_router, prefix=runtime_settings.api_v1_prefix)
    return app


app = create_app()
