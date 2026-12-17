"""Tests for Phase 5 monitoring configuration, scheduling locks, recovery, and change detection."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import uuid4

import httpx
import pytest
from app.analytics.fx_provider import (
    DisabledExchangeRateProvider,
    FrankfurterExchangeRateProvider,
)
from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.security import hash_password
from app.database.session import get_session_factory
from app.jobs.manager import JobManager
from app.jobs.research_manager import ResearchExecutionManager
from app.models.agent_research import (
    MatchValidationStatus,
    ProductMatchResult,
    QAStatus,
    ResearchExecution,
)
from app.models.competitor import Competitor
from app.models.market import Market
from app.models.membership import OrganizationMembership, OrganizationRole
from app.models.monitoring import (
    MonitoringConfiguration,
    MonitoringExecution,
    MonitoringExecutionStatus,
)
from app.models.organization import Organization
from app.models.price_observation import PriceObservation
from app.models.product import DataQualityStatus, Product, ProductVariant
from app.models.research_source import ResearchSource
from app.models.user import User
from app.monitoring.change_detection.engine import ChangeDetectionEngine
from app.monitoring.config import compute_next_run_at, normalize_frequency
from app.monitoring.manager import MonitoringManager
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


async def _seed_monitor_base(session: AsyncSession) -> dict[str, Any]:
    now = datetime(2026, 12, 14, 14, 0, tzinfo=UTC)
    user = User(
        email=f"mon-{uuid4().hex[:8]}@competex.test",
        full_name="Monitor Tester",
        password_hash=hash_password("StrongPassword!123"),
        is_active=True,
    )
    session.add(user)
    await session.flush()

    org = Organization(
        name=f"Mon Org {uuid4().hex[:5]}",
        slug=f"mon-org-{uuid4().hex[:8]}",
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

    us_mkt = Market(
        code=f"US-{uuid4().hex[:4]}",
        name="United States",
        country_code="US",
        currency_code="USD",
        region="North America",
        is_active=True,
    )
    source = ResearchSource(
        source_key=f"permitted_jsonld-{uuid4().hex[:6]}",
        name="Permitted JSON-LD",
        source_type="feed",
        base_url="https://example.com",
        is_active=True,
    )
    session.add_all([us_mkt, source])
    await session.flush()

    comp = Competitor(
        organization_id=org.id,
        market_id=us_mkt.id,
        name="Alpha Audio",
        slug=f"alpha-audio-{uuid4().hex[:5]}",
        domain="alphaaudio.example",
        website_url="https://alphaaudio.example",
        source_key=source.source_key,
    )
    session.add(comp)
    await session.flush()

    p1 = Product(
        organization_id=org.id,
        competitor_id=comp.id,
        market_id=us_mkt.id,
        source_id=source.id,
        external_id="sku-alpha-1",
        title="Studio Monitor Headphone V1",
        brand="AlphaSound",
        description="Reference open-back headphones",
        gtin="0987654321098",
        specifications={"driver_mm": "45", "impedance": "38"},
        availability="in_stock",
        product_url="https://alphaaudio.example/p1",
        source_url="https://alphaaudio.example/p1",
        data_quality_status=DataQualityStatus.VALID.value,
        collected_at=now,
    )
    session.add(p1)
    await session.flush()

    v1 = ProductVariant(
        product_id=p1.id,
        title="Black Edition",
        sku="SKU-BLK",
        availability="in_stock",
        attributes={"color": "Black"},
    )
    session.add(v1)

    obs1 = PriceObservation(
        organization_id=org.id,
        product_id=p1.id,
        market_id=us_mkt.id,
        source_id=source.id,
        price_amount=Decimal("200.0000"),
        original_price_amount=Decimal("200.0000"),
        currency_code="USD",
        is_discounted=False,
        availability="in_stock",
        source_url="https://alphaaudio.example/p1",
        observed_at=now - timedelta(hours=2),
    )
    session.add(obs1)

    cfg = MonitoringConfiguration(
        organization_id=org.id,
        market_id=us_mkt.id,
        created_by_id=user.id,
        name="Monitor Headphone Watch",
        target_type="product",
        target_identifiers=[str(p1.id)],
        selected_sources=[],
        frequency="hourly",
        enabled=True,
        status="active",
        next_run_at=now - timedelta(minutes=5),
    )
    session.add(cfg)
    await session.commit()

    return {
        "user": user,
        "org": org,
        "market": us_mkt,
        "source": source,
        "comp": comp,
        "product": p1,
        "obs1": obs1,
        "config": cfg,
    }


def _make_mon_manager(settings: Settings | None = None) -> MonitoringManager:
    eff = settings or Settings(
        jwt_secret_key="competex-pytest-jwt-secret-key-minimum-32-chars",
        database_url="postgresql+asyncpg://competex_user:local-test-password@127.0.0.1:5432/competex_test",
        redis_url="redis://127.0.0.1:6379/0",
        environment="test",
        monitoring_worker_enabled=False,
        job_worker_enabled=False,
        agent_worker_enabled=False,
    )
    sf = get_session_factory()
    jm = JobManager(settings=eff, session_factory=sf)
    rm = ResearchExecutionManager(settings=eff, session_factory=sf, job_manager=jm)
    return MonitoringManager(
        settings=eff,
        session_factory=sf,
        job_manager=jm,
        research_manager=rm,
    )


def test_monitoring_frequencies_and_min_interval_bounds() -> None:
    now = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
    assert normalize_frequency("HOURLY") == "hourly"
    assert normalize_frequency("every_6h") == "every_6h"
    assert compute_next_run_at("hourly", now=now, min_interval_minutes=60) == now + timedelta(
        hours=1
    )
    assert compute_next_run_at("hourly", now=now, min_interval_minutes=120) == now + timedelta(
        hours=2
    )
    assert compute_next_run_at("manual", now=now) is None

    with pytest.raises(AppError):
        normalize_frequency("every_10_seconds")


@pytest.mark.asyncio
async def test_scheduler_locks_and_prevents_duplicate_concurrent_execution(
    db_session: AsyncSession,
) -> None:
    seeded = await _seed_monitor_base(db_session)
    cfg = seeded["config"]
    mgr_a = _make_mon_manager()
    mgr_b = _make_mon_manager()

    # Worker A claims due monitor cleanly; Worker B sees 0 because SKIP LOCKED & lock_owner hold it
    claimed_a, claimed_b = await asyncio.gather(
        mgr_a.trigger_due_monitors(),
        mgr_b.trigger_due_monitors(),
    )
    assert claimed_a + claimed_b == 1

    execs = (
        (
            await db_session.execute(
                select(MonitoringExecution).where(
                    MonitoringExecution.monitoring_config_id == cfg.id
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(execs) == 1
    assert execs[0].trigger_mode == "scheduled"


@pytest.mark.asyncio
async def test_worker_recovery_requeues_interrupted_executions_and_clears_locks(
    db_session: AsyncSession,
) -> None:
    seeded = await _seed_monitor_base(db_session)
    cfg = seeded["config"]
    cfg.lock_owner = "crashed-worker-99"
    cfg.locked_at = datetime.now(UTC) - timedelta(minutes=2)
    cfg.lock_expires_at = datetime.now(UTC) + timedelta(minutes=8)

    interrupted = MonitoringExecution(
        organization_id=seeded["org"].id,
        monitoring_config_id=cfg.id,
        status=MonitoringExecutionStatus.RUNNING.value,
        trigger_mode="scheduled",
        attempts=1,
        max_attempts=2,
    )
    exhausted = MonitoringExecution(
        organization_id=seeded["org"].id,
        monitoring_config_id=cfg.id,
        status=MonitoringExecutionStatus.RUNNING.value,
        trigger_mode="scheduled",
        attempts=2,
        max_attempts=2,
    )
    db_session.add_all([interrupted, exhausted])
    await db_session.commit()

    mgr = _make_mon_manager()
    recovered = await mgr.recover_unfinished_executions()
    assert recovered == 1

    await db_session.refresh(interrupted)
    await db_session.refresh(exhausted)
    await db_session.refresh(cfg)

    assert interrupted.status == MonitoringExecutionStatus.QUEUED.value
    assert interrupted.trigger_mode == "recovery"
    assert exhausted.status == MonitoringExecutionStatus.FAILED.value
    assert cfg.lock_owner is None


@pytest.mark.asyncio
async def test_pricing_availability_product_catalog_and_quality_change_detection(
    db_session: AsyncSession,
) -> None:
    seeded = await _seed_monitor_base(db_session)
    org = seeded["org"]
    cfg = seeded["config"]
    p1: Product = seeded["product"]
    now = datetime.now(UTC)

    fx_ok = FrankfurterExchangeRateProvider(
        transport=httpx.MockTransport(
            lambda _req: httpx.Response(
                200,
                json={"date": "2026-12-14", "base": "USD", "quote": "EUR", "rate": 0.80},
            )
        )
    )
    engine = ChangeDetectionEngine(
        fx_provider=fx_ok, stale_days=30, significant_price_pct=Decimal("10.0")
    )

    # First baseline pass establishes MonitoringCheckpoint without spurious changes
    scoped = await engine.load_scoped_products(db_session, config=cfg)
    first_changes = await engine.detect_and_persist(
        db_session,
        config=cfg,
        execution_id=None,
        products=scoped,
        source_succeeded=True,
        source_failures={},
        detected_at=now,
    )
    assert first_changes == []
    await db_session.commit()

    # Source outage guard: availability & catalog diffs must NOT fire when source_succeeded=False
    p1.availability = "out_of_stock"
    await db_session.commit()
    scoped_outage = await engine.load_scoped_products(db_session, config=cfg)
    outage_changes = await engine.detect_and_persist(
        db_session,
        config=cfg,
        execution_id=None,
        products=scoped_outage,
        source_succeeded=False,
        source_failures={"permitted_jsonld": "HTTP 503 Timeout"},
        detected_at=now + timedelta(minutes=1),
    )
    outage_types = {c.change_type for c in outage_changes}
    assert "source_stopped_responding" in outage_types
    assert "product_became_unavailable" not in outage_types
    await db_session.commit()

    # Subsequent confirmed observation (source_succeeded=True): 120 EUR (-25%), stockout, new SKU
    obs2 = PriceObservation(
        organization_id=org.id,
        product_id=p1.id,
        market_id=seeded["market"].id,
        source_id=seeded["source"].id,
        price_amount=Decimal("120.0000"),
        original_price_amount=Decimal("160.0000"),
        currency_code="EUR",
        is_discounted=True,
        availability="out_of_stock",
        source_url=p1.source_url,
        observed_at=now + timedelta(minutes=2),
    )
    p1.availability = "out_of_stock"
    p1.title = "Studio Monitor Headphone V2"
    p1.specifications = {"driver_mm": "50", "impedance": "38"}
    p2 = Product(
        organization_id=org.id,
        competitor_id=seeded["comp"].id,
        market_id=seeded["market"].id,
        source_id=seeded["source"].id,
        external_id="sku-alpha-new",
        title="Studio Amplifier Mini",
        brand="OtherBrand",
        gtin="0987654321098",  # Conflicting GTIN brand vs AlphaSound
        specifications={},
        availability="in_stock",
        product_url="https://alphaaudio.example/p2",
        source_url="https://alphaaudio.example/p2",
        data_quality_status=DataQualityStatus.VALID.value,
        collected_at=now - timedelta(days=45),  # Also stale!
    )
    db_session.add_all([obs2, p2])
    await db_session.flush()
    cfg.target_identifiers = [str(p1.id), str(p2.id)]
    await db_session.commit()

    scoped_2 = await engine.load_scoped_products(db_session, config=cfg)
    confirmed_changes = await engine.detect_and_persist(
        db_session,
        config=cfg,
        execution_id=None,
        products=scoped_2,
        source_succeeded=True,
        source_failures={},
        detected_at=now + timedelta(minutes=2),
    )
    await db_session.commit()

    # Confirm pricing FX provenance, stockout, metadata, catalog discovery, and data quality changes
    assert any(
        c.change_type == "price_decreased"
        and c.fx_source == "Frankfurter API v2 (Blended)"
        and c.fx_rate_type == "blended"
        and c.percentage_diff == Decimal("-25.00")
        for c in confirmed_changes
    )
    assert any(c.change_type == "significant_price_movement" for c in confirmed_changes)
    assert any(c.change_type == "discount_introduced" for c in confirmed_changes)
    assert any(c.change_type == "product_became_unavailable" for c in confirmed_changes)
    assert any(c.change_type == "product_title_changed" for c in confirmed_changes)
    assert any(c.change_type == "product_specifications_changed" for c in confirmed_changes)
    assert any(c.change_type == "new_product_discovered" for c in confirmed_changes)
    assert any(c.change_type == "observation_became_stale" for c in confirmed_changes)
    assert any(c.change_type == "conflicting_identifiers_detected" for c in confirmed_changes)

    # Simulate confirmed restock (source_succeeded=True) and verify fingerprint deduplication
    p1.availability = "in_stock"
    await db_session.commit()
    scoped_3 = await engine.load_scoped_products(db_session, config=cfg)
    avail_changes = await engine.detect_and_persist(
        db_session,
        config=cfg,
        execution_id=None,
        products=scoped_3,
        source_succeeded=True,
        source_failures={},
        detected_at=now + timedelta(minutes=3),
    )
    assert any(c.change_type == "product_became_available" for c in avail_changes)

    # Re-running with zero mutations must yield 0 duplicate changes
    dup_run = await engine.detect_and_persist(
        db_session,
        config=cfg,
        execution_id=None,
        products=scoped_3,
        source_succeeded=True,
        source_failures={},
        detected_at=now + timedelta(minutes=4),
    )
    assert dup_run == []


@pytest.mark.asyncio
async def test_fx_unavailable_change_marks_unverified_without_hardcoded_rate(
    db_session: AsyncSession,
) -> None:
    seeded = await _seed_monitor_base(db_session)
    cfg = seeded["config"]
    p1 = seeded["product"]
    now = datetime.now(UTC)

    engine = ChangeDetectionEngine(fx_provider=DisabledExchangeRateProvider())
    scoped = await engine.load_scoped_products(db_session, config=cfg)
    await engine.detect_and_persist(
        db_session,
        config=cfg,
        execution_id=None,
        products=scoped,
        source_succeeded=True,
        source_failures={},
        detected_at=now,
    )
    await db_session.commit()

    # Subsequent observation in GBP when FX disabled -> unverified currency diff with no guessed %
    db_session.add(
        PriceObservation(
            organization_id=seeded["org"].id,
            product_id=p1.id,
            market_id=seeded["market"].id,
            source_id=seeded["source"].id,
            price_amount=Decimal("150.0000"),
            currency_code="GBP",
            is_discounted=False,
            availability="in_stock",
            source_url=p1.source_url,
            observed_at=now + timedelta(minutes=5),
        )
    )
    await db_session.commit()

    changes = await engine.detect_and_persist(
        db_session,
        config=cfg,
        execution_id=None,
        products=await engine.load_scoped_products(db_session, config=cfg),
        source_succeeded=True,
        source_failures={},
        detected_at=now + timedelta(minutes=6),
    )
    curr_chg = next(c for c in changes if c.change_type == "currency_changed_fx_unavailable")
    assert curr_chg.verification_status == "unverified"
    assert curr_chg.percentage_diff is None
    assert curr_chg.exchange_rate_used is None


@pytest.mark.asyncio
async def test_match_confidence_drop_detection(db_session: AsyncSession) -> None:
    seeded = await _seed_monitor_base(db_session)
    org = seeded["org"]
    cfg = seeded["config"]
    p1 = seeded["product"]
    p_peer = Product(
        organization_id=org.id,
        market_id=seeded["market"].id,
        source_id=seeded["source"].id,
        external_id="peer-1",
        title="Studio Monitor Headphone Peer",
        specifications={},
        product_url="https://peer.example/p1",
        source_url="https://peer.example/p1",
        collected_at=datetime.now(UTC),
    )
    db_session.add(p_peer)
    await db_session.flush()

    ex = ResearchExecution(
        id=uuid4(),
        organization_id=org.id,
        created_by_id=seeded["user"].id,
        objective="Match check",
        target_countries=["US"],
        langgraph_thread_id=str(uuid4()),
    )
    db_session.add(ex)
    await db_session.flush()
    match_row = ProductMatchResult(
        organization_id=org.id,
        execution_id=ex.id,
        primary_product_id=p1.id,
        matched_product_id=p_peer.id,
        match_confidence=Decimal("0.950"),
        validation_status=MatchValidationStatus.MATCHED.value,
        qa_status=QAStatus.VERIFIED.value,
        matched_identifiers=["gtin"],
        differences=[],
        matching_explanation="Exact GTIN",
    )
    db_session.add(match_row)
    await db_session.commit()

    engine = ChangeDetectionEngine(fx_provider=DisabledExchangeRateProvider())
    await engine.detect_and_persist(
        db_session,
        config=cfg,
        execution_id=None,
        products=[p1],
        source_succeeded=True,
        source_failures={},
    )
    await db_session.commit()

    match_row.match_confidence = Decimal("0.720")
    await db_session.commit()
    changes = await engine.detect_and_persist(
        db_session,
        config=cfg,
        execution_id=None,
        products=[p1],
        source_succeeded=True,
        source_failures={},
    )
    assert any(c.change_type == "match_confidence_decreased" for c in changes)
