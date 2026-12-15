"""Execution context passed to controlled agent tools (tenant-scoped, credential-free)."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from uuid import UUID

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.jobs.manager import JobManager


@dataclass(slots=True)
class AgentToolContext:
    """Bounded runtime context injected into agent tools."""

    organization_id: UUID
    execution_id: UUID
    project_id: UUID | None
    user_id: UUID | None
    session_factory: async_sessionmaker[AsyncSession]
    job_manager: JobManager
    settings: Settings
    redis_client: Redis | None = None
    cancel_event: asyncio.Event | None = None
