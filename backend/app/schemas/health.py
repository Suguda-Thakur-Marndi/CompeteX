"""Health check response schemas."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Liveness response for the API service."""

    status: Literal["healthy"]
    service: str
    version: str
    environment: str
    timestamp: datetime


class DependencyHealthResponse(BaseModel):
    """Health response for an external backing service."""

    service: Literal["database", "redis"]
    status: Literal["healthy", "unhealthy"]
    latency_ms: float
    timestamp: datetime
    detail: str | None = None
