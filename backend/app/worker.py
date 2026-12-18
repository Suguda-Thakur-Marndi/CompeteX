"""Dedicated background worker entrypoint for horizontally scaled production deployments."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import signal
import sys

from app.core.config import get_settings, validate_runtime_configuration
from app.core.logging import configure_logging
from app.database.session import close_connections
from app.jobs.manager import get_job_manager, reset_job_manager
from app.jobs.research_manager import get_research_manager, reset_research_manager
from app.monitoring.manager import get_monitoring_manager, reset_monitoring_manager

logger = logging.getLogger(__name__)


async def run_worker_forever() -> None:
    """Start collection, agent research, and monitoring loops until termination signal."""
    settings = get_settings()
    configure_logging(settings.log_level)
    if settings.environment in ("staging", "production"):
        for warning in validate_runtime_configuration(settings):
            logger.warning("Worker startup configuration advisory: %s", warning)

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig_name in ("SIGINT", "SIGTERM"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            with contextlib.suppress(NotImplementedError):
                loop.add_signal_handler(sig, stop_event.set)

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

    logger.info("CompeteX AI dedicated background worker ready (%s)", settings.environment)
    try:
        await stop_event.wait()
    finally:
        logger.info("Shutting down CompeteX AI background worker...")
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
        logger.info("CompeteX AI background worker stopped cleanly")


def main() -> int:
    try:
        asyncio.run(run_worker_forever())
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
