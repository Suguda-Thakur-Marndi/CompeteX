"""FastAPI application factory and runtime entrypoint."""

import logging
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_v1_router
from app.core.config import Settings, get_settings, validate_runtime_configuration
from app.core.error_tracking import init_error_tracking
from app.core.exceptions import register_exception_handlers
from app.core.logging import (
    configure_logging,
    request_id_ctx,
    span_id_ctx,
    trace_id_ctx,
)
from app.core.observability import get_observability, parse_or_create_trace_context
from app.core.secrets import audit_and_load_runtime_secrets
from app.core.security_middleware import (
    CSRFProtectionMiddleware,
    HttpsRedirectMiddleware,
    RateLimitMiddleware,
    RequestSizeLimitMiddleware,
    SecurityHeadersMiddleware,
    register_security_metric_callback,
)
from app.database.session import close_connections
from app.jobs.manager import get_job_manager, reset_job_manager
from app.jobs.research_manager import get_research_manager, reset_research_manager
from app.monitoring.manager import get_monitoring_manager, reset_monitoring_manager

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Manage application startup, background collection/agent/monitoring workers, and shutdown."""
    settings = getattr(app.state, "settings", None) or get_settings()
    if settings.environment in ("staging", "production"):
        cfg_warnings = validate_runtime_configuration(settings)
        for warning in cfg_warnings:
            logger.warning("Startup configuration advisory: %s", warning)
        audit_and_load_runtime_secrets(settings)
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
    app.state.settings = runtime_settings
    init_error_tracking(runtime_settings)
    obs = get_observability()
    register_security_metric_callback(obs.record_security_event)

    register_exception_handlers(app)

    app.add_middleware(
        RequestSizeLimitMiddleware,
        max_bytes=runtime_settings.max_request_body_bytes,
    )
    app.add_middleware(
        RateLimitMiddleware,
        settings=runtime_settings,
    )
    app.add_middleware(
        CSRFProtectionMiddleware,
        settings=runtime_settings,
    )
    app.add_middleware(
        HttpsRedirectMiddleware,
        settings=runtime_settings,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=runtime_settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-Request-ID",
            "X-Trace-ID",
            "traceparent",
            "X-CSRF-Token",
            "Idempotency-Key",
            "Accept",
        ],
        expose_headers=["X-Request-ID", "X-Trace-ID", "Retry-After"],
    )
    app.add_middleware(
        SecurityHeadersMiddleware,
        settings=runtime_settings,
    )

    @app.middleware("http")
    async def attach_request_context(request: Request, call_next) -> Response:
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        trace_id, span_id = parse_or_create_trace_context(
            request.headers.get("traceparent"),
            request.headers.get("X-Trace-ID"),
        )
        req_tok = request_id_ctx.set(request_id)
        trace_tok = trace_id_ctx.set(trace_id)
        span_tok = span_id_ctx.set(span_id)
        start = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
        except Exception as exc:
            obs.record_error(
                exc_type=type(exc).__name__,
                message=str(exc),
                route=request.url.path,
                request_id=request_id,
                trace_id=trace_id,
                status_code=500,
            )
            raise
        finally:
            elapsed_s = max(0.0, time.perf_counter() - start)
            elapsed_ms = round(elapsed_s * 1000, 2)
            obs.record_http_request(
                method=request.method,
                path=request.url.path,
                status_code=status_code,
                duration_seconds=elapsed_s,
            )
            request_id_ctx.reset(req_tok)
            trace_id_ctx.reset(trace_tok)
            span_id_ctx.reset(span_tok)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Trace-ID"] = trace_id
        response.headers["traceparent"] = f"00-{trace_id[:32].ljust(32, '0')}-{span_id}-01"
        logger.info(
            "%s %s -> %s (%.2f ms)",
            request.method,
            request.url.path,
            response.status_code,
            elapsed_ms,
            extra={
                "http_method": request.method,
                "http_path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": elapsed_ms,
                "event_type": "http_request",
            },
        )
        return response

    app.include_router(api_v1_router, prefix=runtime_settings.api_v1_prefix)
    return app


app = create_app()
