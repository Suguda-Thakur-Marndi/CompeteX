"""Stage 7 tests: backoff, distributed leases, delayed retry, DLQ, recovery & LLM retry."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from app.agents.llm.provider import LangChainModelProvider
from app.core.config import get_settings
from app.core.security import hash_password
from app.jobs.reliability import (
    DeadLetterQueue,
    DelayedRetryQueue,
    DistributedLease,
    compute_backoff_seconds,
)
from app.jobs.tasks import execute_collection_job
from app.models.collection_job import CollectionJob, CollectionJobStatus
from app.models.membership import OrganizationMembership, OrganizationRole
from app.models.organization import Organization
from app.models.research_project import ResearchProject
from app.models.research_source import ResearchSource
from app.models.user import User
from pydantic import BaseModel
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession


class _DummyStructuredOutput(BaseModel):
    summary: str


def test_exponential_backoff_bounds() -> None:
    """Verify deterministic capped exponential backoff growth."""
    assert compute_backoff_seconds(1, base_seconds=2.0, max_seconds=30.0) == 2.0
    assert compute_backoff_seconds(2, base_seconds=2.0, max_seconds=30.0) == 4.0
    assert compute_backoff_seconds(3, base_seconds=2.0, max_seconds=30.0) == 8.0
    assert compute_backoff_seconds(10, base_seconds=2.0, max_seconds=30.0) == 30.0


@pytest.mark.asyncio
async def test_distributed_lease_delayed_retry_and_dlq_against_live_redis() -> None:
    """Verify Redis NX EX mutual exclusion, token-safe release, delayed ZSET & redacted DLQ."""
    tag = uuid4().hex[:8]
    rc = Redis.from_url(get_settings().redis_url, decode_responses=True)
    lease_prefix = f"competex:test_lock:{tag}:"
    retry_key = f"competex:test_retry:{tag}"
    dlq_key = f"competex:test_dlq:{tag}"
    try:
        lease = DistributedLease(key_prefix=lease_prefix, redis_client=rc)
        tok1 = await lease.acquire("item-1", ttl_seconds=30)
        assert tok1 is not None
        # Duplicate concurrent acquire must fail
        assert await lease.acquire("item-1", ttl_seconds=30) is None
        # Wrong token cannot release another worker's lease
        assert await lease.release("item-1", "wrong-token") is False
        assert await lease.acquire("item-1", ttl_seconds=30) is None
        # Matching token releases cleanly
        assert await lease.release("item-1", tok1) is True
        assert await lease.acquire("item-1", ttl_seconds=30) is not None

        # Delayed retry ZSET holds future item until ready
        retry_q = DelayedRetryQueue(key=retry_key, redis_client=rc)
        await retry_q.schedule("future-job", delay_seconds=60.0)
        await retry_q.schedule("due-job", delay_seconds=0.0)
        await asyncio.sleep(0.05)
        due = await retry_q.pop_due(limit=10)
        assert due == ["due-job"]
        assert await retry_q.count() == 1

        # DLQ stores redacted payload & enforces cap
        dlq = DeadLetterQueue(key=dlq_key, redis_client=rc, max_entries=10)
        await dlq.push(
            item_id="dead-job",
            reason="Upstream failed with api_key=AIzaSySecretKey99999999",
            attempts=3,
        )
        entries = await dlq.list_recent(limit=5)
        assert len(entries) == 1
        assert "AIzaSySecretKey99999999" not in entries[0]["reason"]
        assert "***REDACTED***" in entries[0]["reason"]
        assert await dlq.length() == 1
    finally:
        await rc.delete(f"{lease_prefix}item-1", retry_key, dlq_key)
        await rc.aclose()


@pytest.mark.asyncio
async def test_collection_job_retry_backoff_and_dead_letter_flow(
    db_session: AsyncSession,
) -> None:
    """Verify retryable error schedules delayed retry and exhausted error lands in DLQ."""
    from app.database.session import get_session_factory

    tag = uuid4().hex[:8]
    user = User(
        email=f"rel_{tag}@example.com",
        full_name="Reliability Owner",
        password_hash=hash_password(f"RelPass!{tag}"),
    )
    db_session.add(user)
    await db_session.flush()
    org = Organization(name=f"Rel Org {tag}", slug=f"rel-org-{tag}", owner_id=user.id)
    db_session.add(org)
    await db_session.flush()
    db_session.add(
        OrganizationMembership(organization_id=org.id, user_id=user.id, role=OrganizationRole.OWNER)
    )
    project = ResearchProject(
        organization_id=org.id,
        created_by_id=user.id,
        name="Rel Project",
        slug=f"rel-proj-{tag}",
    )
    db_session.add(project)
    await db_session.flush()
    source = ResearchSource(
        source_key=f"rel_src_{tag}",
        name=f"Rel Source {tag}",
        base_url="https://example.com",
        source_type="marketplace",
    )
    db_session.add(source)
    await db_session.flush()

    job = CollectionJob(
        organization_id=org.id,
        project_id=project.id,
        source_id=source.id,
        created_by_id=user.id,
        target_url="https://example.com/product",
        status=CollectionJobStatus.QUEUED.value,
        max_attempts=2,
        started_at=datetime.now(UTC),
    )
    db_session.add(job)
    await db_session.commit()

    class _FailingCollectionManager:
        async def execute_job(self, session, job_obj, cancel_event=None):
            raise RuntimeError("Transient 503 with token=Bearer leaked_tok_abc123")

    retry_q = DelayedRetryQueue(key=f"local:retry:{tag}", redis_client=None)
    dlq = DeadLetterQueue(key=f"local:dlq:{tag}", redis_client=None)

    # Attempt 1 -> QUEUED + delayed retry scheduled (NOT immediate spin!)
    await execute_collection_job(
        job.id,
        session_factory=get_session_factory(),
        collection_manager=_FailingCollectionManager(),  # type: ignore[arg-type]
        retry_queue=retry_q,
        dlq=dlq,
        retry_base_seconds=5.0,
        retry_max_seconds=30.0,
    )
    assert await retry_q.count() == 1
    assert await dlq.length() == 0

    # Attempt 2 (final) -> FAILED + DLQ entry with redacted token
    await execute_collection_job(
        job.id,
        session_factory=get_session_factory(),
        collection_manager=_FailingCollectionManager(),  # type: ignore[arg-type]
        retry_queue=retry_q,
        dlq=dlq,
        retry_base_seconds=5.0,
        retry_max_seconds=30.0,
    )
    await db_session.refresh(job)
    assert job.status == CollectionJobStatus.FAILED.value
    assert job.attempts == 2
    assert await dlq.length() == 1
    recent = await dlq.list_recent(limit=1)
    assert recent[0]["item_id"] == str(job.id)
    assert "leaked_tok_abc123" not in recent[0]["reason"]


@pytest.mark.asyncio
async def test_llm_provider_retries_on_rate_limit_and_recovers() -> None:
    """Verify transient 429 rate-limit error backs off and succeeds on subsequent attempt."""
    attempts = {"count": 0}

    class _FlakyRunnable:
        async def ainvoke(self, messages):
            attempts["count"] += 1
            if attempts["count"] == 1:
                raise RuntimeError("429 ResourceExhausted: rate limit exceeded")
            return {"parsed": _DummyStructuredOutput(summary="Recovered cleanly"), "raw": None}

    class _FlakyChatModel:
        def with_structured_output(self, schema, **kwargs):
            return _FlakyRunnable()

    settings = get_settings().model_copy(update={"llm_max_retries": 2, "llm_timeout_seconds": 5.0})
    provider = LangChainModelProvider(
        settings,
        chat_model_factory=lambda p, m, t: _FlakyChatModel(),  # type: ignore[return-value]
    )
    resp = await provider.generate_structured(
        schema=_DummyStructuredOutput,
        system_prompt="System",
        user_prompt="User",
        node_name="stage7_retry_test",
    )
    assert resp.parsed.summary == "Recovered cleanly"
    assert attempts["count"] == 2
