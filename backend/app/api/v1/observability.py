"""Prometheus metrics and detailed operational readiness endpoints."""

from __future__ import annotations

import hmac
import time
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Request, Response
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.observability import get_observability
from app.core.secrets import get_secret_provider_status
from app.database.session import get_db_pool_metrics, get_redis_client, get_session_factory
from app.jobs.manager import REDIS_JOB_QUEUE_KEY, get_job_manager
from app.jobs.reliability import (
    COLLECTION_DLQ_KEY,
    COLLECTION_RETRY_ZSET_KEY,
    RESEARCH_DLQ_KEY,
)
from app.jobs.research_manager import REDIS_RESEARCH_QUEUE_KEY, get_research_manager

router = APIRouter(tags=["Observability"])


def _authorize_metrics_request(request: Request) -> None:
    settings = getattr(request.app.state, "settings", None) or get_settings()
    if not settings.metrics_enabled:
        raise AppError("Metrics endpoint is disabled", code="NOT_FOUND", status_code=404)
    expected = settings.metrics_bearer_token
    if expected:
        auth_header = request.headers.get("authorization") or ""
        if not auth_header.lower().startswith("bearer "):
            raise AppError("Missing metrics bearer token", code="UNAUTHORIZED", status_code=401)
        supplied = auth_header[7:].strip()
        if not hmac.compare_digest(supplied, expected):
            raise AppError("Invalid metrics bearer token", code="FORBIDDEN", status_code=403)
    elif settings.environment == "production" and settings.metrics_require_token_in_production:
        raise AppError(
            "METRICS_BEARER_TOKEN must be configured to access /metrics in production",
            code="FORBIDDEN",
            status_code=403,
        )


def _collect_backup_and_tls_status(
    settings: Any,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, float | int]]:
    """Read optional backup status / manifest & TLS probe JSON safely without blocking."""
    import json
    from pathlib import Path

    backup_info: dict[str, Any] = {
        "configured": bool(settings.backup_s3_bucket or settings.backup_gcs_bucket),
        "last_success_timestamp": None,
        "size_bytes": None,
    }
    tls_info: dict[str, Any] = {
        "status_file_configured": bool(settings.tls_probe_status_file),
        "days_remaining": None,
        "tls_version": None,
    }
    gauges: dict[str, float | int] = {}

    b_dir = Path(getattr(settings, "backup_dir", "./backups") or "./backups")
    if b_dir.exists():
        status_file = b_dir / "latest_backup_status.json"
        candidate_manifest: Path | None = None
        if status_file.exists():
            candidate_manifest = status_file
        else:
            manifests = sorted(
                b_dir.glob("competex_backup_*.manifest.json"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            if manifests:
                candidate_manifest = manifests[0]
        if candidate_manifest is not None:
            try:
                data = json.loads(candidate_manifest.read_text(encoding="utf-8"))
                created_raw = data.get("created_at") or data.get("shipped_at")
                if isinstance(created_raw, str):
                    ts = int(datetime.fromisoformat(created_raw.replace("Z", "+00:00")).timestamp())
                    backup_info["last_success_timestamp"] = ts
                    gauges["competex_last_backup_success_timestamp_seconds"] = ts
                size_b = data.get("size_bytes")
                if isinstance(size_b, (int, float)):
                    backup_info["size_bytes"] = int(size_b)
                    gauges["competex_last_backup_size_bytes"] = int(size_b)
            except (OSError, ValueError, TypeError):
                pass

    tls_path_raw = getattr(settings, "tls_probe_status_file", None)
    if tls_path_raw:
        tp = Path(tls_path_raw)
        if tp.exists():
            try:
                tdata = json.loads(tp.read_text(encoding="utf-8"))
                tls_block = tdata.get("tls") or {}
                days = tls_block.get("days_remaining")
                if isinstance(days, (int, float)):
                    tls_info["days_remaining"] = float(days)
                    tls_info["tls_version"] = tls_block.get("tls_version")
                    gauges["competex_tls_cert_expiry_days"] = round(float(days), 2)
            except (OSError, ValueError, TypeError):
                pass

    return backup_info, tls_info, gauges


async def _collect_dependency_gauges() -> tuple[dict[str, Any], dict[str, float | int]]:
    settings = get_settings()
    pool = get_db_pool_metrics()
    db_info: dict[str, Any] = {"status": "unknown", "latency_ms": None, "pool": pool}
    redis_info: dict[str, Any] = {
        "status": "unknown",
        "latency_ms": None,
        "used_memory_bytes": None,
        "connected_clients": None,
        "appendonly": None,
    }
    queue_info: dict[str, Any] = {
        "collection_queue_depth": 0,
        "collection_retry_depth": 0,
        "collection_dlq_depth": 0,
        "research_queue_depth": 0,
        "research_dlq_depth": 0,
        "job_worker_running": False,
        "research_worker_running": False,
    }
    gauges: dict[str, float | int] = {
        "competex_db_pool_size": pool["pool_size"],
        "competex_db_pool_checked_in": pool["checked_in"],
        "competex_db_pool_checked_out": pool["checked_out"],
        "competex_db_pool_overflow": pool["overflow"],
    }

    t0 = time.perf_counter()
    try:
        async with get_session_factory()() as session:
            await session.execute(text("SELECT 1"))
        db_info["status"] = "healthy"
        db_info["latency_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
        gauges["competex_db_healthy"] = 1
        gauges["competex_db_latency_ms"] = db_info["latency_ms"]
    except (SQLAlchemyError, OSError, TimeoutError):
        db_info["status"] = "unhealthy"
        db_info["latency_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
        gauges["competex_db_healthy"] = 0

    t1 = time.perf_counter()
    try:
        rc = get_redis_client()
        await rc.ping()
        redis_info["status"] = "healthy"
        redis_info["latency_ms"] = round((time.perf_counter() - t1) * 1000.0, 2)
        gauges["competex_redis_healthy"] = 1
        gauges["competex_redis_latency_ms"] = redis_info["latency_ms"]
        try:
            mem_info = await rc.info("memory")
            redis_info["used_memory_bytes"] = int(mem_info.get("used_memory") or 0)
            gauges["competex_redis_used_memory_bytes"] = redis_info["used_memory_bytes"]
        except (RedisError, OSError, ValueError):
            pass
        try:
            pers_info = await rc.info("persistence")
            redis_info["appendonly"] = bool(pers_info.get("aof_enabled"))
        except (RedisError, OSError, ValueError):
            pass
        try:
            queue_info["collection_queue_depth"] = int(await rc.llen(REDIS_JOB_QUEUE_KEY))
            queue_info["collection_retry_depth"] = int(await rc.zcard(COLLECTION_RETRY_ZSET_KEY))
            queue_info["collection_dlq_depth"] = int(await rc.llen(COLLECTION_DLQ_KEY))
            queue_info["research_queue_depth"] = int(await rc.llen(REDIS_RESEARCH_QUEUE_KEY))
            queue_info["research_dlq_depth"] = int(await rc.llen(RESEARCH_DLQ_KEY))
        except (RedisError, OSError, ValueError):
            pass
    except (RedisError, OSError, TimeoutError):
        redis_info["status"] = "unhealthy"
        redis_info["latency_ms"] = round((time.perf_counter() - t1) * 1000.0, 2)
        gauges["competex_redis_healthy"] = 0

    try:
        jm = get_job_manager()
        queue_info["job_worker_running"] = bool(
            jm._worker_task is not None and not jm._worker_task.done()
        )
        queue_info["job_active_tasks"] = len(jm._active_tasks)
    except Exception:
        pass
    try:
        rm = get_research_manager()
        queue_info["research_worker_running"] = bool(
            rm._worker_task is not None and not rm._worker_task.done()
        )
        queue_info["research_active_tasks"] = len(rm._active_tasks)
    except Exception:
        pass

    for q_key in (
        "collection_queue_depth",
        "collection_retry_depth",
        "collection_dlq_depth",
        "research_queue_depth",
        "research_dlq_depth",
    ):
        gauges[f"competex_{q_key}"] = int(queue_info.get(q_key, 0))
    gauges["competex_job_worker_running"] = 1 if queue_info["job_worker_running"] else 0
    gauges["competex_research_worker_running"] = 1 if queue_info["research_worker_running"] else 0

    ai_config = {
        "default_provider": settings.llm_provider,
        "gemini_configured": bool(settings.resolved_gemini_api_key),
        "openai_configured": bool(settings.resolved_openai_api_key),
        "gemini_model": settings.gemini_default_model,
        "openai_model": settings.openai_default_model,
    }

    backup_info, tls_info, extra_ops_gauges = _collect_backup_and_tls_status(settings)
    gauges.update(extra_ops_gauges)

    overall = (
        "healthy"
        if db_info["status"] == "healthy" and redis_info["status"] == "healthy"
        else "degraded"
    )
    details = {
        "status": overall,
        "service": settings.app_name,
        "version": settings.app_version,
        "environment": settings.environment,
        "timestamp": datetime.now(UTC).isoformat(),
        "database": db_info,
        "redis": redis_info,
        "queues": queue_info,
        "secrets": get_secret_provider_status(settings),
        "backups": backup_info,
        "tls": tls_info,
        "ai_provider_config": ai_config,
        "telemetry": get_observability().snapshot(),
    }
    return details, gauges


@router.get("/metrics", include_in_schema=False)
async def prometheus_metrics(request: Request) -> Response:
    """Expose Prometheus 0.0.4 scrape metrics with optional bearer-token enforcement."""
    _authorize_metrics_request(request)
    _, gauges = await _collect_dependency_gauges()
    body = get_observability().render_prometheus(extra_gauges=gauges)
    return Response(content=body, media_type="text/plain; version=0.0.4; charset=utf-8")


@router.get(
    "/health/details",
    summary="Detailed operational readiness and telemetry snapshot",
)
async def get_health_details(request: Request) -> dict[str, Any]:
    """Return dependency latency, pool saturation, queue/DLQ depths, and sanitized telemetry."""
    settings = getattr(request.app.state, "settings", None) or get_settings()
    expected = settings.metrics_bearer_token
    if settings.environment == "production" and expected:
        _authorize_metrics_request(request)
    details, _ = await _collect_dependency_gauges()
    return details
