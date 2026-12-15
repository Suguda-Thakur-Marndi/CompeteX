"""Phase 5.1 multi-instance scheduler, Redis recovery, graceful shutdown, and SMTP retry tests."""

from __future__ import annotations

import asyncio
import contextlib
from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from app.core.config import Settings
from app.core.security import hash_password
from app.database.session import get_session_factory
from app.jobs.manager import JobManager
from app.jobs.research_manager import ResearchExecutionManager
from app.models.market import Market
from app.models.membership import OrganizationMembership, OrganizationRole
from app.models.monitoring import (
    AlertEvent,
    AlertSeverity,
    AlertStatus,
    DetectedChange,
    MonitoringConfiguration,
    MonitoringExecution,
    MonitoringExecutionStatus,
    NotificationChannel,
    NotificationDelivery,
    NotificationDeliveryStatus,
    NotificationPreference,
)
from app.models.organization import Organization
from app.models.user import User
from app.monitoring.manager import REDIS_MONITORING_QUEUE_KEY, MonitoringManager
from app.notifications.provider import EmailPayload, SMTPEmailProvider, build_email_provider
from app.notifications.service import NotificationDispatcher
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


async def _seed_reliability_org(
    session: AsyncSession,
) -> tuple[User, Organization, Market]:
    user = User(
        email=f"rel-{uuid4().hex[:8]}@competex.test",
        full_name="Reliability Engineer",
        password_hash=hash_password("StrongPassword!123"),
        is_active=True,
    )
    session.add(user)
    await session.flush()

    org = Organization(
        name=f"Rel Org {uuid4().hex[:5]}",
        slug=f"rel-org-{uuid4().hex[:8]}",
        owner_id=user.id,
    )
    session.add(org)
    await session.flush()
    session.add(
        OrganizationMembership(
            organization_id=org.id,
            user_id=user.id,
            role=OrganizationRole.OWNER,
        )
    )
    market = Market(
        code=f"US-{uuid4().hex[:4]}",
        name="United States",
        country_code="US",
        currency_code="USD",
        region="North America",
        is_active=True,
    )
    session.add(market)
    await session.commit()
    return user, org, market


def _build_manager(
    *,
    session_factory: async_sessionmaker[AsyncSession],
    redis_client: Redis | None,
    worker_suffix: str,
) -> MonitoringManager:
    settings = Settings(monitoring_worker_enabled=True, agent_worker_enabled=False)
    jm = JobManager(settings=settings, session_factory=session_factory, redis_client=redis_client)
    rm = ResearchExecutionManager(
        settings=settings,
        session_factory=session_factory,
        job_manager=jm,
        redis_client=redis_client,
    )
    mgr = MonitoringManager(
        settings=settings,
        session_factory=session_factory,
        job_manager=jm,
        research_manager=rm,
        redis_client=redis_client,
    )
    mgr.worker_id = f"mon-worker-{worker_suffix}"
    return mgr


@pytest.mark.asyncio
async def test_multi_instance_scheduler_lock_handoff_and_no_duplicates(
    db_session: AsyncSession,
) -> None:
    _ = db_session
    session_factory = get_session_factory()
    redis_client = Redis.from_url("redis://127.0.0.1:6379/1", decode_responses=True)
    await redis_client.delete(REDIS_MONITORING_QUEUE_KEY)

    try:
        async with session_factory() as session:
            user, org, market = await _seed_reliability_org(session)
            cfg = MonitoringConfiguration(
                organization_id=org.id,
                market_id=market.id,
                created_by_id=user.id,
                name="Multi-Instance Watch",
                target_type="product",
                target_identifiers=[],
                selected_sources=[],
                frequency="hourly",
                enabled=True,
                status="active",
                next_run_at=datetime.now(UTC) - timedelta(minutes=2),
            )
            session.add(cfg)
            await session.commit()
            cfg_id = cfg.id

        mgr_a = _build_manager(
            session_factory=session_factory, redis_client=redis_client, worker_suffix="a"
        )
        mgr_b = _build_manager(
            session_factory=session_factory, redis_client=redis_client, worker_suffix="b"
        )

        # Concurrent scheduler sweeps from two separate API instances produce 1 execution
        c_a, c_b = await asyncio.gather(
            mgr_a.trigger_due_monitors(),
            mgr_b.trigger_due_monitors(),
        )
        assert c_a + c_b == 1

        popped = await redis_client.lpop(REDIS_MONITORING_QUEUE_KEY)
        assert popped is not None
        exec_uuid = UUID(str(popped))

        # Peer instance popping Redis runs the scheduled execution via queued lock handoff
        async with session_factory() as session:
            exec_row = await session.get(MonitoringExecution, exec_uuid)
            assert exec_row is not None
            winner_peer = mgr_b if c_a == 1 else mgr_a
            finished = await winner_peer.run_execution_now(exec_row.id)
            assert finished is not None
            assert finished.status == MonitoringExecutionStatus.COMPLETED.value

            rows = list(
                (
                    await session.execute(
                        select(MonitoringExecution).where(
                            MonitoringExecution.monitoring_config_id == cfg_id
                        )
                    )
                )
                .scalars()
                .all()
            )
            assert len(rows) == 1
            cfg_after = await session.get(MonitoringConfiguration, cfg_id)
            assert cfg_after is not None and cfg_after.lock_owner is None
    finally:
        await redis_client.delete(REDIS_MONITORING_QUEUE_KEY)
        await redis_client.aclose()


@pytest.mark.asyncio
async def test_expired_lease_redis_queue_recovery_and_active_lease_isolation(
    db_session: AsyncSession,
) -> None:
    _ = db_session
    session_factory = get_session_factory()
    redis_client = Redis.from_url("redis://127.0.0.1:6379/1", decode_responses=True)
    await redis_client.delete(REDIS_MONITORING_QUEUE_KEY)
    now = datetime.now(UTC)

    try:
        async with session_factory() as session:
            user, org, market = await _seed_reliability_org(session)
            cfg_active = MonitoringConfiguration(
                organization_id=org.id,
                market_id=market.id,
                created_by_id=user.id,
                name="Active Lease Monitor",
                target_type="product",
                target_identifiers=[],
                selected_sources=[],
                frequency="daily",
                enabled=True,
                status="active",
                lock_owner="mon-worker-live-a",
                locked_at=now - timedelta(seconds=10),
                lock_expires_at=now + timedelta(minutes=8),
            )
            cfg_expired = MonitoringConfiguration(
                organization_id=org.id,
                market_id=market.id,
                created_by_id=user.id,
                name="Expired Lease Monitor",
                target_type="product",
                target_identifiers=[],
                selected_sources=[],
                frequency="daily",
                enabled=True,
                status="active",
                lock_owner="mon-worker-crashed",
                locked_at=now - timedelta(minutes=25),
                lock_expires_at=now - timedelta(minutes=5),
            )
            cfg_redis_lost = MonitoringConfiguration(
                organization_id=org.id,
                market_id=market.id,
                created_by_id=user.id,
                name="Redis Flush Recovery Monitor",
                target_type="product",
                target_identifiers=[],
                selected_sources=[],
                frequency="daily",
                enabled=True,
                status="active",
            )
            session.add_all([cfg_active, cfg_expired, cfg_redis_lost])
            await session.flush()

            ex_active = MonitoringExecution(
                id=uuid4(),
                organization_id=org.id,
                monitoring_config_id=cfg_active.id,
                status=MonitoringExecutionStatus.RUNNING.value,
                trigger_mode="scheduled",
                attempts=1,
                max_attempts=2,
            )
            ex_expired = MonitoringExecution(
                id=uuid4(),
                organization_id=org.id,
                monitoring_config_id=cfg_expired.id,
                status=MonitoringExecutionStatus.RUNNING.value,
                trigger_mode="scheduled",
                attempts=1,
                max_attempts=2,
            )
            ex_queued_lost = MonitoringExecution(
                id=uuid4(),
                organization_id=org.id,
                monitoring_config_id=cfg_redis_lost.id,
                status=MonitoringExecutionStatus.QUEUED.value,
                trigger_mode="manual",
                attempts=0,
                max_attempts=2,
            )
            session.add_all([ex_active, ex_expired, ex_queued_lost])
            await session.commit()

        # Live peer worker A publishes its heartbeat in Redis while running ex_active
        mgr_live_a = _build_manager(
            session_factory=session_factory, redis_client=redis_client, worker_suffix="live-a"
        )
        await mgr_live_a.publish_heartbeat()

        # Booting peer must NOT preempt live active lease, and MUST recover expired/Redis-lost runs
        mgr_b = _build_manager(
            session_factory=session_factory, redis_client=redis_client, worker_suffix="b"
        )
        recovered = await mgr_b.recover_unfinished_executions()
        assert recovered == 2

        queued_ids = set(await redis_client.lrange(REDIS_MONITORING_QUEUE_KEY, 0, -1))
        assert str(ex_expired.id) in queued_ids
        assert str(ex_queued_lost.id) in queued_ids
        assert str(ex_active.id) not in queued_ids

        async with session_factory() as session:
            ref_active = await session.get(MonitoringExecution, ex_active.id)
            ref_expired = await session.get(MonitoringExecution, ex_expired.id)
            ref_cfg_expired = await session.get(MonitoringConfiguration, cfg_expired.id)
            assert ref_active is not None
            assert ref_active.status == MonitoringExecutionStatus.RUNNING.value
            assert ref_expired is not None
            assert ref_expired.status == MonitoringExecutionStatus.QUEUED.value
            assert ref_expired.trigger_mode == "recovery"
            assert ref_cfg_expired is not None and ref_cfg_expired.lock_owner is None
    finally:
        await redis_client.flushdb()
        await redis_client.aclose()


@pytest.mark.asyncio
async def test_monitoring_failure_isolation_and_graceful_worker_shutdown(
    db_session: AsyncSession,
) -> None:
    _ = db_session
    session_factory = get_session_factory()
    redis_client = Redis.from_url("redis://127.0.0.1:6379/1", decode_responses=True)
    await redis_client.delete(REDIS_MONITORING_QUEUE_KEY)

    try:
        async with session_factory() as session:
            user, org, market = await _seed_reliability_org(session)
            cfg = MonitoringConfiguration(
                organization_id=org.id,
                market_id=market.id,
                created_by_id=user.id,
                name="Failure Isolation Watch",
                target_type="product",
                target_identifiers=[],
                selected_sources=[],
                frequency="manual",
                enabled=True,
                status="active",
            )
            session.add(cfg)
            await session.flush()
            ex = MonitoringExecution(
                id=uuid4(),
                organization_id=org.id,
                monitoring_config_id=cfg.id,
                status=MonitoringExecutionStatus.QUEUED.value,
                trigger_mode="manual",
                max_attempts=2,
            )
            session.add(ex)
            await session.commit()
            ex_id, cfg_id = ex.id, cfg.id

        mgr = _build_manager(
            session_factory=session_factory, redis_client=redis_client, worker_suffix="iso"
        )
        await mgr.start_worker()
        try:
            with patch.object(
                mgr,
                "_perform_monitoring_cycle",
                side_effect=RuntimeError("Simulated transient analytics error"),
            ):
                failed_exec = await mgr.run_execution_now(ex_id)
                assert failed_exec is not None
                assert failed_exec.status == MonitoringExecutionStatus.FAILED.value
                assert "RuntimeError" in (failed_exec.error_summary or "")

            async with session_factory() as session:
                ref_cfg = await session.get(MonitoringConfiguration, cfg_id)
                assert ref_cfg is not None and ref_cfg.lock_owner is None
        finally:
            await mgr.stop_worker()
            assert mgr._worker_task is None
    finally:
        await redis_client.delete(REDIS_MONITORING_QUEUE_KEY)
        await redis_client.aclose()


@pytest.mark.asyncio
async def test_smtp_local_server_delivery_failure_retry_and_unconfigured_honesty(
    db_session: AsyncSession,
) -> None:
    """Test SMTP handshake over ephemeral local server with transient 451 failure then retry."""
    user, org, market = await _seed_reliability_org(db_session)
    now = datetime.now(UTC)

    cfg = MonitoringConfiguration(
        organization_id=org.id,
        market_id=market.id,
        created_by_id=user.id,
        name="SMTP Test Watch",
        target_type="product",
        target_identifiers=[],
        selected_sources=[],
        frequency="manual",
        enabled=True,
        status="active",
    )
    db_session.add(cfg)
    await db_session.flush()

    change = DetectedChange(
        organization_id=org.id,
        monitoring_config_id=cfg.id,
        target_id="sku-smtp-test",
        target_type="product",
        market_id=market.id,
        change_category="pricing",
        change_type="price_decreased",
        severity="high",
        previous_value={"amount": "100.00"},
        new_value={"amount": "80.00"},
        observation_timestamp=now,
        detected_at=now,
        confidence=0.99,
        verification_status="verified",
        summary="Price fell from 100 to 80 USD.",
        change_fingerprint=f"smtp-fp-{uuid4().hex}",
    )
    db_session.add(change)
    await db_session.flush()
    alert = AlertEvent(
        organization_id=org.id,
        monitoring_config_id=cfg.id,
        detected_change_id=change.id,
        alert_group_key=f"pricing:{change.target_id}",
        severity=AlertSeverity.HIGH.value,
        title="High Priority Price Drop",
        summary="Price fell 20% cleanly.",
        status=AlertStatus.OPEN.value,
        triggered_at=now,
    )
    db_session.add(alert)
    db_session.add(
        NotificationPreference(
            organization_id=org.id,
            user_id=user.id,
            in_app_enabled=True,
            email_enabled=True,
            min_severity="low",
            timezone="UTC",
            immediate_high_priority=True,
            daily_digest_enabled=False,
        )
    )
    await db_session.commit()

    disabled_provider = build_email_provider(Settings(smtp_enabled=False, smtp_host=None))
    assert not disabled_provider.is_configured()
    unconf_res = await disabled_provider.send(
        EmailPayload(to_email=user.email, subject="Test", body_text="Body")
    )
    assert unconf_res.status == "unavailable"

    received_messages: list[str] = []
    attempt_state = {"count": 0}

    async def handle_smtp(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            writer.write(b"220 competex-local-smtp ESMTP\r\n")
            await writer.drain()
            while True:
                raw = await asyncio.wait_for(reader.readline(), timeout=5.0)
                if not raw:
                    break
                line = raw.decode("utf-8", errors="replace").strip()
                upper = line.upper()
                if upper.startswith(("EHLO", "HELO")):
                    writer.write(b"250-competex-local-smtp\r\n250 OK\r\n")
                elif upper.startswith(("MAIL FROM", "RCPT TO")):
                    writer.write(b"250 OK\r\n")
                elif upper == "DATA":
                    attempt_state["count"] += 1
                    if attempt_state["count"] == 1:
                        writer.write(b"451 Requested action aborted: transient local error\r\n")
                        await writer.drain()
                        continue
                    writer.write(b"354 End data with <CR><LF>.<CR><LF>\r\n")
                    await writer.drain()
                    chunks: list[str] = []
                    while True:
                        dline = await asyncio.wait_for(reader.readline(), timeout=5.0)
                        decoded = dline.decode("utf-8", errors="replace")
                        if decoded.rstrip("\r\n") == ".":
                            break
                        chunks.append(decoded)
                    received_messages.append("".join(chunks))
                    writer.write(b"250 2.0.0 Ok: queued\r\n")
                elif upper == "QUIT":
                    writer.write(b"221 Bye\r\n")
                    await writer.drain()
                    break
                else:
                    writer.write(b"250 OK\r\n")
                await writer.drain()
        except Exception:
            pass
        finally:
            writer.close()
            with contextlib.suppress(Exception):
                await writer.wait_closed()

    server = await asyncio.start_server(handle_smtp, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    try:
        smtp_settings = Settings(
            smtp_enabled=True,
            smtp_host="127.0.0.1",
            smtp_port=port,
            smtp_from_email="alerts@competex.test",
            smtp_use_tls=False,
        )
        dispatcher = NotificationDispatcher(
            email_provider=SMTPEmailProvider(smtp_settings),
            max_attempts=3,
        )
        deliveries = await dispatcher.dispatch_alerts(db_session, alerts=[alert], now=now)
        await db_session.commit()

        in_app_rows = [d for d in deliveries if d.channel == NotificationChannel.IN_APP.value]
        email_rows = [d for d in deliveries if d.channel == NotificationChannel.EMAIL.value]
        assert len(in_app_rows) == 1
        assert in_app_rows[0].delivery_status == NotificationDeliveryStatus.DELIVERED.value
        assert len(email_rows) == 1
        assert email_rows[0].delivery_status == NotificationDeliveryStatus.FAILED.value
        assert email_rows[0].attempt_count == 1
        assert email_rows[0].next_retry_at is not None

        retried = await dispatcher.retry_failed_deliveries(
            db_session,
            now=now + timedelta(minutes=10),
        )
        await db_session.commit()
        assert retried == 1
        assert len(received_messages) == 1
        assert "High Priority Price Drop" in received_messages[0]

        reloaded = await db_session.get(NotificationDelivery, email_rows[0].id)
        assert reloaded is not None
        assert reloaded.delivery_status == NotificationDeliveryStatus.DELIVERED.value
        assert reloaded.attempt_count == 2
        assert reloaded.last_error is None
    finally:
        server.close()
        await server.wait_closed()
