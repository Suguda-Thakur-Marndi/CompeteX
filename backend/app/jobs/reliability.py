"""Scalability & queue reliability primitives: backoff, distributed leases, delayed retry & DLQ."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import deque
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.logging import redact_sensitive_text

logger = logging.getLogger(__name__)

COLLECTION_RETRY_ZSET_KEY = "competex:collection_jobs:retry"
COLLECTION_DLQ_KEY = "competex:collection_jobs:dlq"
RESEARCH_DLQ_KEY = "competex:agent_research_jobs:dlq"
COLLECTION_LEASE_PREFIX = "competex:lock:collection_job:"
RESEARCH_LEASE_PREFIX = "competex:lock:research_exec:"

_RELEASE_LUA = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
    return redis.call('DEL', KEYS[1])
end
return 0
"""

_POP_DUE_LUA = """
local items = redis.call('ZRANGEBYSCORE', KEYS[1], '-inf', ARGV[1], 'LIMIT', 0, ARGV[2])
if #items > 0 then
    redis.call('ZREM', KEYS[1], unpack(items))
end
return items
"""


def compute_backoff_seconds(
    attempt: int,
    *,
    base_seconds: float = 2.0,
    max_seconds: float = 60.0,
) -> float:
    """Compute bounded exponential retry delay in seconds for 1-based attempt number."""
    safe_attempt = max(1, int(attempt))
    safe_base = max(0.05, float(base_seconds))
    safe_max = max(safe_base, float(max_seconds))
    return round(min(safe_max, safe_base * (2 ** (safe_attempt - 1))), 3)


class DistributedLease:
    """Token-checked Redis SET NX EX lease with async-safe local fallback."""

    def __init__(self, *, key_prefix: str, redis_client: Redis | None = None) -> None:
        self.key_prefix = key_prefix
        self.redis_client = redis_client
        self._local_locks: dict[str, tuple[str, float]] = {}
        self._guard = asyncio.Lock()

    async def acquire(self, item_id: UUID | str, *, ttl_seconds: int = 300) -> str | None:
        """Acquire exclusive lease token for item_id; returns None if already held."""
        key = f"{self.key_prefix}{item_id}"
        token = uuid4().hex
        ttl = max(5, int(ttl_seconds))
        if self.redis_client is not None:
            try:
                ok = await self.redis_client.set(key, token, nx=True, ex=ttl)
                return token if ok else None
            except (RedisError, OSError) as exc:
                logger.warning("Redis lease unavailable for %s (%s); using local lease", key, exc)

        now = time.monotonic()
        async with self._guard:
            existing = self._local_locks.get(key)
            if existing is not None and existing[1] > now:
                return None
            self._local_locks[key] = (token, now + ttl)
            return token

    async def release(self, item_id: UUID | str, token: str | None) -> bool:
        """Release lease only if caller still owns the matching token."""
        if not token:
            return False
        key = f"{self.key_prefix}{item_id}"
        released = False
        if self.redis_client is not None:
            try:
                res = await self.redis_client.eval(_RELEASE_LUA, 1, key, token)
                released = bool(res)
            except (RedisError, OSError):
                released = False
        async with self._guard:
            existing = self._local_locks.get(key)
            if existing is not None and existing[0] == token:
                self._local_locks.pop(key, None)
                released = True
        return released


class DelayedRetryQueue:
    """Redis sorted-set delayed retry queue with bounded local fallback."""

    def __init__(self, *, key: str, redis_client: Redis | None = None) -> None:
        self.key = key
        self.redis_client = redis_client
        self._local_items: list[tuple[float, str]] = []
        self._guard = asyncio.Lock()

    async def schedule(self, item_id: UUID | str, *, delay_seconds: float) -> float:
        """Schedule item_id for retry at current epoch + delay_seconds."""
        ready_at = time.time() + max(0.0, float(delay_seconds))
        member = str(item_id)
        if self.redis_client is not None:
            try:
                await self.redis_client.zadd(self.key, {member: ready_at})
                return ready_at
            except (RedisError, OSError) as exc:
                logger.warning("Redis delayed retry unavailable (%s); storing locally", exc)
        async with self._guard:
            self._local_items = [(ts, m) for ts, m in self._local_items if m != member]
            self._local_items.append((ready_at, member))
        return ready_at

    async def pop_due(self, *, limit: int = 25) -> list[str]:
        """Atomically pop up to `limit` items whose retry timestamp has arrived."""
        now_ts = time.time()
        due: list[str] = []
        if self.redis_client is not None:
            try:
                raw = await self.redis_client.eval(_POP_DUE_LUA, 1, self.key, str(now_ts), limit)
                if raw:
                    due.extend(str(item) for item in raw)
            except (RedisError, OSError):
                pass
        async with self._guard:
            remaining: list[tuple[float, str]] = []
            for ts, member in self._local_items:
                if ts <= now_ts and len(due) < limit:
                    due.append(member)
                else:
                    remaining.append((ts, member))
            self._local_items = remaining
        return due

    async def count(self) -> int:
        redis_count = 0
        if self.redis_client is not None:
            try:
                redis_count = int(await self.redis_client.zcard(self.key))
            except (RedisError, OSError):
                redis_count = 0
        async with self._guard:
            return redis_count + len(self._local_items)


class DeadLetterQueue:
    """Bounded Redis list dead-letter queue storing redacted failure diagnostics."""

    def __init__(
        self,
        *,
        key: str,
        redis_client: Redis | None = None,
        max_entries: int = 1000,
    ) -> None:
        self.key = key
        self.redis_client = redis_client
        self.max_entries = max(10, int(max_entries))
        self._local_dlq: deque[dict[str, Any]] = deque(maxlen=self.max_entries)

    async def push(
        self,
        *,
        item_id: UUID | str,
        reason: str,
        attempts: int,
        error_code: str = "MAX_RETRIES_EXCEEDED",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Persist a redacted DLQ record in Redis (capped) and/or bounded local ring."""
        record: dict[str, Any] = {
            "item_id": str(item_id),
            "error_code": error_code[:64],
            "reason": redact_sensitive_text(reason)[:1000],
            "attempts": int(attempts),
            "failed_at": datetime.now(UTC).isoformat(),
            "metadata": metadata or {},
        }
        if self.redis_client is not None:
            try:
                await self.redis_client.lpush(self.key, json.dumps(record, ensure_ascii=False))
                await self.redis_client.ltrim(self.key, 0, self.max_entries - 1)
                return record
            except (RedisError, OSError) as exc:
                logger.warning("Redis DLQ unavailable for %s (%s); keeping locally", item_id, exc)
        self._local_dlq.appendleft(record)
        return record

    async def length(self) -> int:
        if self.redis_client is not None:
            try:
                return int(await self.redis_client.llen(self.key)) + len(self._local_dlq)
            except (RedisError, OSError):
                pass
        return len(self._local_dlq)

    async def list_recent(self, *, limit: int = 25) -> list[dict[str, Any]]:
        safe_limit = max(1, min(100, int(limit)))
        if self.redis_client is not None:
            try:
                raw_items = await self.redis_client.lrange(self.key, 0, safe_limit - 1)
                return [json.loads(item) for item in raw_items]
            except (RedisError, OSError, ValueError):
                pass
        return list(self._local_dlq)[:safe_limit]
