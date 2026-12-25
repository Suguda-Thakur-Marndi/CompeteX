"""Integration & E2E verification for Phase 9 Forecasting, Anomalies, Security, and Phases 3-8."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch
from uuid import UUID, uuid4

from app.agents.tools.context import AgentToolContext
from app.agents.tools.forecast_tools import read_persisted_forecasts_and_anomalies
from app.analytics.fx_provider import BaseExchangeRateProvider, ExchangeRateQuote
from app.database.session import get_session_factory
from app.jobs.manager import JobManager
from app.models.collection_job import CollectionJob, CollectionJobStatus
from app.models.competitor import Competitor
from app.models.connector import ProductMatchReview
from app.models.exchange_rate import ExchangeRateObservation
from app.models.market import Market
from app.models.membership import OrganizationMembership, OrganizationRole
from app.models.monitoring import AlertEvent
from app.models.price_observation import PriceObservation
from app.models.product import DataQualityStatus, Product
from app.models.research_source import ResearchSource
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


class _OfflineHistoricalFxProvider(BaseExchangeRateProvider):
    """Offline test double supplying exact date-pinned USD->EUR quotes without network."""

    async def get_rate(
        self,
        *,
        from_currency: str,
        to_currency: str,
        observation_date=None,
        provider=None,
        providers=None,
        expand_providers: bool = False,
        fallback_policy=None,
    ) -> ExchangeRateQuote:
        _ = (provider, providers, expand_providers, fallback_policy)
        eff_date = observation_date or datetime.now(UTC).date()
        return ExchangeRateQuote(
            base_currency=from_currency.upper(),
            quote_currency=to_currency.upper(),
            rate=Decimal("0.92000000"),
            fx_source="Frankfurter API v2 (Blended Test Double)",
            rate_timestamp=datetime.combine(eff_date, datetime.min.time(), tzinfo=UTC),
            is_available=True,
            observation_date=eff_date,
            provider_key="blended",
            rate_type="blended",
            api_version="v2",
        )


async def _register_login(
    client: AsyncClient,
    *,
    email: str,
    password: str,
    full_name: str,
    organization_name: str,
) -> tuple[dict[str, str], str, str]:
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": password,
            "full_name": full_name,
            "organization_name": organization_name,
        },
    )
    assert reg.status_code == 201, reg.text
    data = reg.json()
    return (
        {"Authorization": f"Bearer {data['access_token']}"},
        data["organizations"][0]["id"],
        data["user"]["id"],
    )


async def test_phase9_full_e2e_cutoff_leakage_anomalies_fx_and_security(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    hdr_a, org_a, owner_a_uid = await _register_login(
        client,
        email="phase9_a@competex.ai",
        password="StrongPassword123!",
        full_name="Phase9 Owner A",
        organization_name="Phase9 Forecast Org A",
    )
    hdr_b, org_b, _ = await _register_login(
        client,
        email="phase9_b@competex.ai",
        password="StrongPassword123!",
        full_name="Phase9 Owner B",
        organization_name="Phase9 Forecast Org B",
    )
    hdr_viewer, _, viewer_uid = await _register_login(
        client,
        email="phase9_viewer@competex.ai",
        password="StrongPassword123!",
        full_name="Phase9 Viewer",
        organization_name="Phase9 Viewer Org",
    )

    # Add VIEWER membership in Org A directly via DB
    db_session.add(
        OrganizationMembership(
            organization_id=org_a,
            user_id=viewer_uid,
            role=OrganizationRole.VIEWER,
        )
    )

    # Seed markets, source, competitors, products, historical FX, and rich vs sparse time series
    market_us = (
        await db_session.execute(select(Market).where(Market.country_code == "US"))
    ).scalar_one_or_none()
    if market_us is None:
        market_us = Market(
            code="US",
            name="United States",
            country_code="US",
            currency_code="USD",
            region="North America",
            timezone="America/New_York",
        )
        db_session.add(market_us)
    market_de = (
        await db_session.execute(select(Market).where(Market.country_code == "DE"))
    ).scalar_one_or_none()
    if market_de is None:
        market_de = Market(
            code="DE",
            name="Germany",
            country_code="DE",
            currency_code="EUR",
            region="Europe",
            timezone="Europe/Berlin",
        )
        db_session.add(market_de)
    await db_session.flush()

    src = (
        await db_session.execute(
            select(ResearchSource).where(ResearchSource.source_key == "shopify_public_catalog")
        )
    ).scalar_one_or_none()
    if src is None:
        src = ResearchSource(
            source_key="shopify_public_catalog",
            name="Shopify Public",
            source_type="api",
            base_url="https://store.example.com",
            supported_countries=["US", "DE"],
            is_active=True,
        )
        db_session.add(src)
        await db_session.flush()

    comp_a = Competitor(
        organization_id=org_a,
        market_id=market_us.id,
        name="Alpha Retail",
        slug="alpha-retail",
        domain="alpha.example.com",
        website_url="https://alpha.example.com",
        source_key="shopify_public_catalog",
    )
    comp_b = Competitor(
        organization_id=org_a,
        market_id=market_us.id,
        name="Beta Peer",
        slug="beta-peer",
        domain="beta.example.com",
        website_url="https://beta.example.com",
        source_key="shopify_public_catalog",
    )
    db_session.add_all([comp_a, comp_b])
    await db_session.flush()

    job = CollectionJob(
        organization_id=org_a,
        market_id=market_us.id,
        source_id=src.id,
        collection_method="api",
        status=CollectionJobStatus.COMPLETED,
    )
    db_session.add(job)
    await db_session.flush()

    now = (datetime.now(UTC) - timedelta(days=1)).replace(
        hour=12, minute=0, second=0, microsecond=0
    )

    # Product 1: Eligible 21-day trending & weekly seasonal series + cutoff future jump + spike
    prod_rich = Product(
        organization_id=org_a,
        competitor_id=comp_a.id,
        market_id=market_us.id,
        source_id=src.id,
        external_id="rich-sku-01",
        title="Pro Ergonomic Headphones",
        brand="SoundCo",
        product_url="https://alpha.example.com/headphones",
        source_url="https://alpha.example.com/products.json",
        collected_at=now,
        gtin="0123456789012",
    )
    # Product 2: Sparse 2-day product -> MUST classify INSUFFICIENT_DATA cleanly
    prod_sparse = Product(
        organization_id=org_a,
        competitor_id=comp_a.id,
        market_id=market_us.id,
        source_id=src.id,
        external_id="sparse-sku-02",
        title="Newly Listed USB Dock",
        brand="SoundCo",
        product_url="https://alpha.example.com/dock",
        source_url="https://alpha.example.com/products.json",
        collected_at=now,
    )
    # Product 3: Validated competitor peer (divergent high price + zero quality observation)
    prod_peer = Product(
        organization_id=org_a,
        competitor_id=comp_b.id,
        market_id=market_us.id,
        source_id=src.id,
        external_id="peer-sku-01",
        title="Beta Pro Ergonomic Headphones",
        brand="SoundCo",
        product_url="https://beta.example.com/headphones",
        source_url="https://beta.example.com/products.json",
        collected_at=now,
        gtin="0123456789012",
    )
    db_session.add_all([prod_rich, prod_sparse, prod_peer])
    await db_session.flush()

    # Approve validated match between prod_rich & prod_peer for divergence testing
    db_session.add(
        ProductMatchReview(
            organization_id=org_a,
            primary_product_id=prod_rich.id,
            candidate_product_id=prod_peer.id,
            classification="EXACT_MATCH",
            confidence_score=Decimal("0.980"),
            review_status="approved",
            matched_identifiers=["gtin"],
            conflicts=[],
            evidence_summary={"gtin": "0123456789012"},
            methodology="deterministic_gtin_v1",
            review_note="Matched GTIN 0123456789012",
        )
    )

    # 18 historical days (T-21..T-4) for training cutoff at T-4, then T-1 future spike
    base_start = now - timedelta(days=20)
    for d_idx in range(18):
        ts = base_start + timedelta(days=d_idx)
        px = (
            Decimal("100.00")
            + Decimal(str(d_idx)) * Decimal("1.50")
            + (Decimal("3.00") if d_idx % 7 in {4, 5} else Decimal("0.00"))
        )
        db_session.add(
            PriceObservation(
                organization_id=org_a,
                product_id=prod_rich.id,
                market_id=market_us.id,
                source_id=src.id,
                job_id=job.id,
                price_amount=px,
                currency_code="USD",
                is_discounted=False,
                availability="in_stock",
                data_quality_status=DataQualityStatus.VALID.value,
                source_url="https://alpha.example.com/products.json",
                observed_at=ts,
            )
        )
        # Seed duplicate timestamp collision on day 5 to confirm dedup without counting extra days
        if d_idx == 5:
            db_session.add(
                PriceObservation(
                    organization_id=org_a,
                    product_id=prod_rich.id,
                    market_id=market_us.id,
                    source_id=src.id,
                    job_id=job.id,
                    price_amount=px,
                    currency_code="USD",
                    is_discounted=False,
                    availability="in_stock",
                    data_quality_status=DataQualityStatus.VALID.value,
                    source_url="https://alpha.example.com/products.json",
                    observed_at=ts,
                )
            )
        # Historical Frankfurter USD->EUR FX rate pinned per day for cross-currency test
        db_session.add(
            ExchangeRateObservation(
                base_currency="USD",
                quote_currency="EUR",
                rate=Decimal("0.9200"),
                observation_date=ts.date(),
                fx_source="Frankfurter API v2 (Blended)",
                api_version="v2",
                rate_type="blended",
                provider_key="blended",
                retrieved_at=ts,
            )
        )

    cutoff_t4 = base_start + timedelta(days=17, hours=1)

    # Add post-cutoff observation (T-1): huge +80% price spike AND unusual 40% discount baseline
    post_ts = base_start + timedelta(days=19)
    db_session.add(
        PriceObservation(
            organization_id=org_a,
            product_id=prod_rich.id,
            market_id=market_us.id,
            source_id=src.id,
            job_id=job.id,
            price_amount=Decimal("240.00"),
            original_price_amount=Decimal("400.00"),
            currency_code="USD",
            is_discounted=True,
            availability="in_stock",
            data_quality_status=DataQualityStatus.VALID.value,
            source_url="https://alpha.example.com/products.json",
            observed_at=post_ts,
        )
    )
    # Sparse 1-day observations -> distinct_days=1 -> INSUFFICIENT_DATA
    for h_off in (0, 2):
        db_session.add(
            PriceObservation(
                organization_id=org_a,
                product_id=prod_sparse.id,
                market_id=market_us.id,
                source_id=src.id,
                job_id=job.id,
                price_amount=Decimal("39.99"),
                currency_code="USD",
                is_discounted=False,
                availability="in_stock",
                data_quality_status=DataQualityStatus.VALID.value,
                source_url="https://alpha.example.com/products.json",
                observed_at=now - timedelta(hours=h_off),
            )
        )

    # Zero-price data quality anomaly AND divergent high peer observation on prod_peer
    db_session.add(
        PriceObservation(
            organization_id=org_a,
            product_id=prod_peer.id,
            market_id=market_us.id,
            source_id=src.id,
            job_id=job.id,
            price_amount=Decimal("0.00"),
            currency_code="USD",
            is_discounted=False,
            availability="out_of_stock",
            data_quality_status=DataQualityStatus.INVALID.value,
            source_url="https://beta.example.com/products.json",
            observed_at=post_ts - timedelta(days=1),
        )
    )
    db_session.add(
        PriceObservation(
            organization_id=org_a,
            product_id=prod_peer.id,
            market_id=market_us.id,
            source_id=src.id,
            job_id=job.id,
            price_amount=Decimal("420.00"),
            currency_code="USD",
            is_discounted=False,
            availability="in_stock",
            data_quality_status=DataQualityStatus.VALID.value,
            source_url="https://beta.example.com/products.json",
            observed_at=post_ts,
        )
    )
    await db_session.commit()

    # 1. Unauthenticated access rejected (401)
    client.cookies.clear()
    assert (await client.get("/api/v1/forecasting/overview")).status_code == 401

    # 2. VIEWER write protection (403 on POST/PATCH)
    r_v = await client.post(
        "/api/v1/forecasting/forecasts",
        json={"organization_id": org_a, "product_id": str(prod_rich.id), "horizon_days": 7},
        headers=hdr_viewer,
    )
    assert r_v.status_code == 403

    # 3. Eligibility audit verifies real distinction between sparse & rich series
    elig_sparse_r = await client.get(
        f"/api/v1/forecasting/eligibility/{prod_sparse.id}", headers=hdr_a
    )
    assert elig_sparse_r.status_code == 200
    assert elig_sparse_r.json()["overall_status"] == "INSUFFICIENT_DATA"
    assert elig_sparse_r.json()["distinct_days"] == 1

    elig_rich_r = await client.get(
        f"/api/v1/forecasting/eligibility/{prod_rich.id}",
        params={"training_cutoff": cutoff_t4.isoformat()},
        headers=hdr_a,
    )
    assert elig_rich_r.status_code == 200
    elig_rich = elig_rich_r.json()
    assert elig_rich["overall_status"] == "ELIGIBLE"
    assert elig_rich["duplicate_timestamps_count"] == 1
    assert elig_rich["distinct_days"] == 18

    # 4. Insufficient data forecast MUST refuse fake forecasts cleanly (0 predictions)
    sparse_fc_r = await client.post(
        "/api/v1/forecasting/forecasts",
        json={
            "organization_id": org_a,
            "product_id": str(prod_sparse.id),
            "horizon_days": 7,
            "include_ai_explanation": False,
        },
        headers=hdr_a,
    )
    assert sparse_fc_r.status_code == 201
    sparse_fc = sparse_fc_r.json()
    assert sparse_fc["eligibility_status"] == "INSUFFICIENT_DATA"
    assert sparse_fc["status"] == "insufficient_data"
    assert sparse_fc["predictions"] == []

    # 5. Historical cutoff prevents post-cutoff price jump from leaking into predictions
    fc_cutoff_1 = await client.post(
        "/api/v1/forecasting/forecasts",
        json={
            "organization_id": org_a,
            "product_id": str(prod_rich.id),
            "horizon_days": 7,
            "model_key": "holt_trend",
            "training_cutoff": cutoff_t4.isoformat(),
            "include_ai_explanation": False,
            "idempotency_key": "cutoff-repro-1",
        },
        headers=hdr_a,
    )
    assert fc_cutoff_1.status_code == 201, fc_cutoff_1.text
    fc1 = fc_cutoff_1.json()
    assert fc1["status"] == "completed"
    assert len(fc1["predictions"]) == 7
    assert Decimal(fc1["predictions"][0]["predicted_price"]) < Decimal("150.00")
    assert all(
        Decimal(p["lower_bound"]) <= Decimal(p["predicted_price"]) <= Decimal(p["upper_bound"])
        for p in fc1["predictions"]
    )

    # Idempotency check returns exact same run UUID cleanly
    fc_idem = await client.post(
        "/api/v1/forecasting/forecasts",
        json={
            "organization_id": org_a,
            "product_id": str(prod_rich.id),
            "horizon_days": 7,
            "model_key": "holt_trend",
            "training_cutoff": cutoff_t4.isoformat(),
            "include_ai_explanation": False,
            "idempotency_key": "cutoff-repro-1",
        },
        headers=hdr_a,
    )
    assert fc_idem.status_code == 201
    assert fc_idem.json()["id"] == fc1["id"]

    # Same cutoff with NEW idempotency key -> bit-identical predictions (no future leakage)
    fc_cutoff_2 = await client.post(
        "/api/v1/forecasting/forecasts",
        json={
            "organization_id": org_a,
            "product_id": str(prod_rich.id),
            "horizon_days": 7,
            "model_key": "holt_trend",
            "training_cutoff": cutoff_t4.isoformat(),
            "include_ai_explanation": False,
        },
        headers=hdr_a,
    )
    assert [p["predicted_price"] for p in fc_cutoff_2.json()["predictions"]] == [
        p["predicted_price"] for p in fc1["predictions"]
    ]

    # Cross-currency EUR conversion via historical Frankfurter rates (0.9200)
    with patch(
        "app.forecasting.service.build_exchange_rate_provider",
        return_value=_OfflineHistoricalFxProvider(),
    ):
        fc_eur = await client.post(
            "/api/v1/forecasting/forecasts",
            json={
                "organization_id": org_a,
                "product_id": str(prod_rich.id),
                "horizon_days": 7,
                "target_currency": "EUR",
                "training_cutoff": cutoff_t4.isoformat(),
                "include_ai_explanation": False,
            },
            headers=hdr_a,
        )
    assert fc_eur.status_code == 201, fc_eur.text
    assert fc_eur.json()["currency_code"] == "EUR"
    assert fc_eur.json()["fx_provenance_summary"]["records_count"] == 18

    # Unsupported horizon rejected 422 cleanly
    bad_h = await client.post(
        "/api/v1/forecasting/forecasts",
        json={"organization_id": org_a, "product_id": str(prod_rich.id), "horizon_days": 45},
        headers=hdr_a,
    )
    assert bad_h.status_code == 422

    # 6. Queued forecast cancellation & terminal 409 check
    fc_queued = await client.post(
        "/api/v1/forecasting/forecasts",
        json={
            "organization_id": org_a,
            "product_id": str(prod_rich.id),
            "horizon_days": 7,
            "async_mode": True,
        },
        headers=hdr_a,
    )
    assert fc_queued.status_code == 201
    qid = fc_queued.json()["id"]
    cancel_ok = await client.post(f"/api/v1/forecasting/forecasts/{qid}/cancel", headers=hdr_a)
    assert cancel_ok.status_code == 200
    assert cancel_ok.json()["status"] == "cancelled"
    cancel_again = await client.post(f"/api/v1/forecasting/forecasts/{qid}/cancel", headers=hdr_a)
    assert cancel_again.status_code == 409

    # 7. Backtesting API persists evaluations and computes naive baseline metrics
    bt_r = await client.post(
        "/api/v1/forecasting/backtests",
        json={"organization_id": org_a, "product_id": str(prod_rich.id), "eval_horizon": 3},
        headers=hdr_a,
    )
    assert bt_r.status_code == 201, bt_r.text
    bt_data = bt_r.json()
    assert bt_data["eligibility_status"] == "ELIGIBLE"
    assert len(bt_data["evaluations"]) >= 5
    first_eval_id = bt_data["evaluations"][0]["id"]
    assert (
        await client.get(f"/api/v1/forecasting/backtests/{first_eval_id}", headers=hdr_a)
    ).status_code == 200

    # 8. Anomaly scan detects PRICE_SPIKE, UNUSUAL_DISCOUNT, QUALITY & DIVERGENCE without dups
    scan1 = await client.post(
        f"/api/v1/forecasting/anomalies/scan?organization_id={org_a}", headers=hdr_a
    )
    assert scan1.status_code == 201
    anomalies = scan1.json()
    types = {a["anomaly_type"] for a in anomalies}
    assert "PRICE_SPIKE" in types
    assert "UNUSUAL_DISCOUNT" in types
    assert "DATA_QUALITY_ANOMALY" in types
    assert "COMPETITOR_DIVERGENCE" in types

    # Re-scanning emits zero duplicates and zero duplicate Phase 5 AlertEvents
    alerts_before = len(
        list(
            (
                await db_session.execute(
                    select(AlertEvent).where(AlertEvent.organization_id == org_a)
                )
            )
            .scalars()
            .all()
        )
    )
    assert alerts_before >= 1
    scan2 = await client.post(
        f"/api/v1/forecasting/anomalies/scan?organization_id={org_a}", headers=hdr_a
    )
    assert len(scan2.json()) == len(anomalies)
    alerts_after = len(
        list(
            (
                await db_session.execute(
                    select(AlertEvent).where(AlertEvent.organization_id == org_a)
                )
            )
            .scalars()
            .all()
        )
    )
    assert alerts_after == alerts_before

    # Anomaly status update + Phase 5 / trends / models routes
    anom_id = anomalies[0]["id"]
    patch_anom = await client.patch(
        f"/api/v1/forecasting/anomalies/{anom_id}/status",
        json={
            "organization_id": org_a,
            "status": "acknowledged",
            "resolution_note": "Verified seasonal jump",
        },
        headers=hdr_a,
    )
    assert patch_anom.status_code == 200
    assert patch_anom.json()["status"] == "acknowledged"

    for path in (
        f"/api/v1/forecasting/overview?organization_id={org_a}",
        "/api/v1/forecasting/models",
        f"/api/v1/forecasting/trends/prices?organization_id={org_a}",
        f"/api/v1/forecasting/trends/competitors?organization_id={org_a}",
        f"/api/v1/forecasting/trends/discounts?organization_id={org_a}",
        f"/api/v1/forecasting/trends/availability?organization_id={org_a}",
    ):
        resp = await client.get(path, headers=hdr_a)
        assert resp.status_code == 200, f"{path}: {resp.text}"

    # 9. Cross-tenant isolation (Org B blocked from Org A forecasts/anomalies/backtests -> 403)
    org_b_ov = await client.get(
        f"/api/v1/forecasting/overview?organization_id={org_b}", headers=hdr_b
    )
    assert org_b_ov.status_code == 200
    assert org_b_ov.json()["total_products"] == 0
    assert (
        await client.get(f"/api/v1/forecasting/forecasts/{fc1['id']}", headers=hdr_b)
    ).status_code == 403
    assert (
        await client.get(f"/api/v1/forecasting/anomalies/{anom_id}", headers=hdr_b)
    ).status_code == 403
    assert (
        await client.get(f"/api/v1/forecasting/backtests/{first_eval_id}", headers=hdr_b)
    ).status_code == 403

    # 10. Phase 3 controlled read tool & Phase 7 assumption seed & Phase 6 report enrichment
    seed_r = await client.post(
        f"/api/v1/forecasting/forecasts/{fc1['id']}/to-simulation-assumption", headers=hdr_a
    )
    assert seed_r.status_code == 200
    assert seed_r.json()["assumptions"][0]["source_type"] == "user_input"
    assert "phase9_forecast:" in seed_r.json()["assumptions"][0]["source_reference"]

    rep_r = await client.post(
        "/api/v1/strategic-intelligence/reports",
        json={
            "organization_id": org_a,
            "window_days": 30,
            "include_ai_interpretation": False,
        },
        headers=hdr_a,
    )
    assert rep_r.status_code == 201, rep_r.text
    assert "predictive_intelligence" in rep_r.json()["sections"]

    from app.core.config import get_settings

    settings_obj = get_settings()
    session_factory = get_session_factory()
    tool_ctx = AgentToolContext(
        organization_id=prod_rich.organization_id,
        execution_id=uuid4(),
        project_id=None,
        user_id=UUID(owner_a_uid),
        session_factory=session_factory,
        job_manager=JobManager(settings=settings_obj, session_factory=session_factory),
        settings=settings_obj,
    )
    tool_out = await read_persisted_forecasts_and_anomalies(tool_ctx)
    assert len(tool_out["forecast_runs"]) >= 1
    assert len(tool_out["anomalies"]) >= 1
