"""Tests for Frankfurter API v2 client, conversion engine, cache, DB, and compatibility."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import httpx
import pytest
from app.analytics.currency_conversion import (
    CurrencyConversionEngine,
    apply_exchange_rate_quote,
    get_currency_decimal_places,
    round_monetary_amount,
    validate_currency_code,
    validate_monetary_amount,
    validate_positive_finite_rate,
)
from app.analytics.fx_provider import (
    ConfiguredExchangeRateProvider,
    ExchangeRateQuote,
    FrankfurterApiError,
    FrankfurterExchangeRateProvider,
)
from app.analytics.pricing import PricingAnalyticsService
from app.database.session import get_session_factory
from app.models.competitor import Competitor
from app.models.exchange_rate import ExchangeRateObservation
from app.models.market import Market
from app.models.monitoring import (
    MonitoringConfiguration,
    MonitoringFrequency,
    MonitoringTargetType,
)
from app.models.organization import Organization
from app.models.price_observation import PriceObservation
from app.models.product import DataQualityStatus, Product
from app.models.research_source import ResearchSource
from app.models.strategic_intelligence import ConfidenceTier
from app.models.user import User
from app.monitoring.change_detection.engine import ChangeDetectionEngine
from app.strategic_intelligence.pdf_renderer import ExecutivePdfRenderer
from app.strategic_intelligence.pricing_strategy import PricingStrategyAnalyzer
from app.strategic_intelligence.report_generator import ExecutiveReportGenerator
from app.strategic_intelligence.schemas import (
    ConfidenceBreakdown,
    CustomerNeedsReportOut,
    ExecutiveReportOut,
    StrategicSynthesisBundle,
)
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


class _FakeRedis:
    """In-memory async Redis stub tracking get/set calls and simulating outages."""

    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.store: dict[str, str] = {}
        self.ttls: dict[str, int | None] = {}
        self.get_calls = 0
        self.set_calls = 0

    async def get(self, key: str) -> str | None:
        self.get_calls += 1
        if self.fail:
            raise RedisConnectionError("Simulated Redis outage")
        return self.store.get(key)

    async def set(self, key: str, value: str, ex: int | None = None) -> bool:
        self.set_calls += 1
        if self.fail:
            raise RedisConnectionError("Simulated Redis outage")
        self.store[key] = value
        self.ttls[key] = ex
        return True


def test_financial_decimal_precision_validation_and_rounding() -> None:
    assert validate_currency_code(" usd ") == "USD"
    for bad_code in ("", "US", "USDD", "123", "US$", "EU1"):
        with pytest.raises(ValueError):
            validate_currency_code(bad_code)

    assert validate_positive_finite_rate("1.0737") == Decimal("1.0737")
    for bad_rate in (0, -1, "0", "-0.5", "NaN", "Infinity", True, "abc", None):
        with pytest.raises(ValueError):
            validate_positive_finite_rate(bad_rate)

    assert validate_monetary_amount("0", allow_zero=True) == Decimal("0")
    with pytest.raises(ValueError):
        validate_monetary_amount("0", allow_zero=False)
    with pytest.raises(ValueError):
        validate_monetary_amount("-10.00", allow_negative=False)

    assert get_currency_decimal_places("JPY") == 0
    assert get_currency_decimal_places("KWD") == 3
    assert get_currency_decimal_places("USD") == 2

    assert round_monetary_amount(Decimal("15400.65"), "JPY") == Decimal("15401")
    assert round_monetary_amount(Decimal("30.1235"), "KWD") == Decimal("30.124")
    assert round_monetary_amount(Decimal("125.125"), "USD") == Decimal("125.13")

    quote = ExchangeRateQuote(
        base_currency="EUR",
        quote_currency="JPY",
        rate=Decimal("162.45678900"),
        fx_source="Frankfurter API v2 (Blended)",
        rate_timestamp=datetime(2026, 12, 10, 16, 0, tzinfo=UTC),
        is_available=True,
        observation_date=date(2026, 12, 10),
        provider_key="blended",
        rate_type="blended",
        api_version="v2",
    )
    conv = apply_exchange_rate_quote(
        amount=Decimal("99.99"),
        from_currency="EUR",
        to_currency="JPY",
        quote=quote,
        requested_date=date(2026, 12, 10),
        fallback_policy="strict",
    )
    assert conv.conversion_status == "converted"
    assert conv.converted_amount == Decimal("16244")
    assert conv.converted_amount_analytics == Decimal("16244.0543")


def test_historical_date_strict_vs_prior_fallback_policies() -> None:
    future_quote = ExchangeRateQuote(
        base_currency="EUR",
        quote_currency="USD",
        rate=Decimal("1.08000000"),
        fx_source="Frankfurter API v2 (Blended)",
        rate_timestamp=datetime(2026, 12, 17, 16, 0, tzinfo=UTC),
        is_available=True,
        observation_date=date(2026, 12, 17),
    )
    res_future = apply_exchange_rate_quote(
        amount=Decimal("100.00"),
        from_currency="EUR",
        to_currency="USD",
        quote=future_quote,
        requested_date=date(2026, 12, 10),
        fallback_policy="prior_available",
    )
    assert res_future.conversion_status == "unavailable"
    assert res_future.converted_amount is None

    prior_quote = ExchangeRateQuote(
        base_currency="EUR",
        quote_currency="USD",
        rate=Decimal("1.07500000"),
        fx_source="ECB / Frankfurter API v2",
        rate_timestamp=datetime(2026, 12, 8, 16, 0, tzinfo=UTC),
        is_available=True,
        observation_date=date(2026, 12, 8),
        provider_key="ECB",
        rate_type="provider_specific",
    )
    res_strict = apply_exchange_rate_quote(
        amount=Decimal("100.00"),
        from_currency="EUR",
        to_currency="USD",
        quote=prior_quote,
        requested_date=date(2026, 12, 10),
        fallback_policy="strict",
    )
    assert res_strict.conversion_status == "unavailable"

    res_prior = apply_exchange_rate_quote(
        amount=Decimal("100.00"),
        from_currency="EUR",
        to_currency="USD",
        quote=prior_quote,
        requested_date=date(2026, 12, 10),
        fallback_policy="prior_available",
    )
    assert res_prior.conversion_status == "converted"
    assert res_prior.fallback_applied is True
    assert "2026-12-08" in (res_prior.fallback_reason or "")
    assert res_prior.converted_amount == Decimal("107.50")


@pytest.mark.asyncio
async def test_frankfurter_v2_client_all_endpoints_and_engine() -> None:
    calls: list[tuple[str, dict[str, str]]] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        calls.append((request.url.path, params))
        path = request.url.path
        if path.endswith("/rates") and params.get("expand") == "providers":
            return httpx.Response(
                200,
                json=[
                    {
                        "date": "2026-12-16",
                        "base": "EUR",
                        "quote": "USD",
                        "rate": 1.0737,
                        "providers": [
                            {"key": "ECB", "date": "2026-12-16", "rate": 1.0704},
                            {"key": "BOE", "date": "2026-12-15", "rate": 1.0751, "excluded": True},
                        ],
                    }
                ],
            )
        if path.endswith("/providers/ECB/rates"):
            return httpx.Response(
                200,
                json=[
                    {"date": "2026-12-10", "base": "USD", "quote": "GBP", "rate": 0.785},
                    {"date": "2026-12-11", "base": "USD", "quote": "GBP", "rate": 0.788},
                ],
            )
        if path.endswith("/providers/ECB/rate/EUR/GBP"):
            return httpx.Response(
                200,
                json={"date": "2026-12-12", "base": "EUR", "quote": "GBP", "rate": 0.8312},
            )
        if path.endswith("/rates"):
            if "from" in params and "to" in params:
                return httpx.Response(
                    200,
                    json=[
                        {"date": "2026-12-01", "base": "USD", "quote": "EUR", "rate": 0.91},
                        {"date": "2026-12-02", "base": "USD", "quote": "EUR", "rate": 0.92},
                    ],
                )
            if params.get("date") == "2026-12-05":
                return httpx.Response(
                    200,
                    json=[{"date": "2026-12-05", "base": "USD", "quote": "GBP", "rate": 0.7912}],
                )
            return httpx.Response(
                200,
                json=[
                    {"date": "2026-12-17", "base": "EUR", "quote": "USD", "rate": 1.0737},
                    {"date": "2026-12-17", "base": "EUR", "quote": "GBP", "rate": 0.83765},
                ],
            )
        if path.endswith("/rate/EUR/USD"):
            return httpx.Response(
                200,
                json={"date": "2026-12-17", "base": "EUR", "quote": "USD", "rate": 1.0737},
            )
        if path.endswith("/currencies"):
            return httpx.Response(
                200,
                json=[
                    {
                        "iso_code": "USD",
                        "iso_numeric": "840",
                        "name": "United States Dollar",
                        "symbol": "$",
                        "type": "currency",
                        "start_date": "1999-01-04",
                        "end_date": "2026-12-17",
                    }
                ],
            )
        if path.endswith("/providers"):
            return httpx.Response(
                200,
                json=[
                    {
                        "key": "ECB",
                        "name": "European Central Bank",
                        "country_code": "EU",
                        "rate_type": "reference",
                        "pivot_currency": "EUR",
                        "data_url": "https://www.ecb.europa.eu",
                        "terms_url": "https://www.ecb.europa.eu/terms",
                        "start_date": "1999-01-04",
                        "end_date": "2026-12-16",
                        "publish_cadence": "daily",
                        "frequency": "business_daily",
                        "currencies": ["USD", "GBP", "JPY"],
                    }
                ],
            )
        return httpx.Response(404, json={"status": 404, "message": "not found"})

    client = FrankfurterExchangeRateProvider(
        base_url="https://api.frankfurter.dev/v2",
        transport=httpx.MockTransport(_handler),
    )

    latest = await client.get_rates(base_currency="EUR", quote_currencies=["USD", "GBP"])
    assert len(latest) == 2
    assert latest[0].quote_currency == "USD" and latest[0].rate == Decimal("1.07370000")

    pair = await client.get_rate(from_currency="EUR", to_currency="USD")
    assert pair.rate == Decimal("1.07370000")
    assert pair.observation_date == date(2026, 12, 17)

    hist = await client.get_rates(
        base_currency="USD", quote_currencies=["GBP"], observation_date=date(2026, 12, 5)
    )
    assert len(hist) == 1 and hist[0].observation_date == date(2026, 12, 5)

    ts = await client.get_time_series(
        base_currency="USD",
        quote_currencies=["EUR"],
        date_from=date(2026, 12, 1),
        date_to=date(2026, 12, 2),
    )
    assert [x.rate for x in ts] == [Decimal("0.91000000"), Decimal("0.92000000")]

    expanded = await client.get_rate(from_currency="EUR", to_currency="USD", expand_providers=True)
    assert expanded.provider_attribution is not None
    assert len(expanded.provider_attribution) == 2
    assert expanded.provider_attribution[1]["excluded"] is True

    ecb_single = await client.get_rate(
        from_currency="EUR",
        to_currency="GBP",
        provider="ECB",
        observation_date=date(2026, 12, 12),
    )
    assert ecb_single.rate_type == "provider_specific"
    assert ecb_single.provider_key == "ECB"
    assert ecb_single.fx_source == "ECB / Frankfurter API v2"

    ecb_batch = await client.get_rates(
        base_currency="USD", quote_currencies=["GBP"], provider="ECB"
    )
    assert len(ecb_batch) == 2

    currencies = await client.get_currencies(scope="all", providers="ECB")
    assert len(currencies) == 1 and currencies[0].iso_code == "USD"

    providers = await client.get_providers()
    assert len(providers) == 1 and providers[0].key == "ECB"

    engine = CurrencyConversionEngine(fx_provider=client, fallback_policy="strict")
    conv_res = await engine.convert(amount="50.00", from_currency="EUR", to_currency="USD")
    assert conv_res.conversion_status == "converted"
    assert conv_res.converted_amount == Decimal("53.69")
    bad_code_res = await engine.convert(amount="50.00", from_currency="ZZ", to_currency="USD")
    assert bad_code_res.conversion_status == "unavailable"
    with pytest.raises(ValueError):
        await engine.convert(
            amount="50.00",
            from_currency="ZZ",
            to_currency="USD",
            raise_on_validation_error=True,
        )


@pytest.mark.asyncio
async def test_frankfurter_v2_reliability_retries_cache_and_singleflight() -> None:
    sleep_calls: list[float] = []

    async def _fake_sleep(sec: float) -> None:
        sleep_calls.append(sec)

    for status_code in (400, 404, 422):
        hits = 0

        def _non_retry(_req: httpx.Request, code: int = status_code) -> httpx.Response:
            nonlocal hits
            hits += 1
            return httpx.Response(code, json={"status": code, "message": f"err_{code}"})

        prov = FrankfurterExchangeRateProvider(
            transport=httpx.MockTransport(_non_retry),
            max_retries=2,
            sleep_fn=_fake_sleep,
        )
        res = await prov.get_rate(from_currency="EUR", to_currency="USD")
        assert res.is_available is False
        assert res.http_status == status_code
        assert hits == 1

        with pytest.raises(FrankfurterApiError) as exc_info:
            await prov.get_rates(base_currency="EUR", raise_on_error=True)
        assert exc_info.value.status_code == status_code

    hits_429 = 0

    def _retry_after(_req: httpx.Request) -> httpx.Response:
        nonlocal hits_429
        hits_429 += 1
        if hits_429 == 1:
            return httpx.Response(429, headers={"Retry-After": "1.5"})
        return httpx.Response(
            200,
            json={"date": "2026-12-17", "base": "EUR", "quote": "USD", "rate": 1.07},
        )

    sleep_calls.clear()
    prov_429 = FrankfurterExchangeRateProvider(
        transport=httpx.MockTransport(_retry_after),
        max_retries=2,
        sleep_fn=_fake_sleep,
    )
    q_429 = await prov_429.get_rate(from_currency="EUR", to_currency="USD")
    assert q_429.is_available is True and hits_429 == 2
    assert sleep_calls == [1.5]

    hits_503 = 0

    def _retry_503(_req: httpx.Request) -> httpx.Response:
        nonlocal hits_503
        hits_503 += 1
        if hits_503 < 3:
            return httpx.Response(503)
        return httpx.Response(
            200,
            json={"date": "2026-12-17", "base": "EUR", "quote": "USD", "rate": 1.09},
        )

    prov_503 = FrankfurterExchangeRateProvider(
        transport=httpx.MockTransport(_retry_503),
        max_retries=2,
        sleep_fn=_fake_sleep,
    )
    q_503 = await prov_503.get_rate(from_currency="EUR", to_currency="USD")
    assert q_503.is_available is True and hits_503 == 3

    timeout_hits = 0

    def _timeout(_req: httpx.Request) -> httpx.Response:
        nonlocal timeout_hits
        timeout_hits += 1
        raise httpx.ReadTimeout("timed out")

    prov_timeout = FrankfurterExchangeRateProvider(
        transport=httpx.MockTransport(_timeout),
        max_retries=1,
        sleep_fn=_fake_sleep,
    )
    q_to = await prov_timeout.get_rate(from_currency="EUR", to_currency="USD")
    assert q_to.is_available is False and timeout_hits == 2

    prov_bad_json = FrankfurterExchangeRateProvider(
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, content=b"{not-json")),
        max_retries=0,
    )
    assert (
        await prov_bad_json.get_rate(from_currency="EUR", to_currency="USD")
    ).is_available is False

    prov_zero = FrankfurterExchangeRateProvider(
        transport=httpx.MockTransport(
            lambda _r: httpx.Response(
                200,
                json={"date": "2026-12-17", "base": "EUR", "quote": "USD", "rate": 0},
            )
        ),
        max_retries=0,
    )
    assert (await prov_zero.get_rate(from_currency="EUR", to_currency="USD")).is_available is False

    broken_redis = _FakeRedis(fail=True)
    http_calls = 0

    def _counting(_req: httpx.Request) -> httpx.Response:
        nonlocal http_calls
        http_calls += 1
        return httpx.Response(
            200,
            json={"date": "2026-12-17", "base": "EUR", "quote": "USD", "rate": 1.0737},
        )

    prov_no_redis = FrankfurterExchangeRateProvider(
        transport=httpx.MockTransport(_counting),
        redis_client=broken_redis,  # type: ignore[arg-type]
    )
    batch = await asyncio.gather(
        *[prov_no_redis.get_rate(from_currency="EUR", to_currency="USD") for _ in range(10)]
    )
    assert http_calls == 1
    assert all(item.rate == Decimal("1.07370000") for item in batch)

    healthy_redis = _FakeRedis(fail=False)
    http_writer = 0

    def _writer(_req: httpx.Request) -> httpx.Response:
        nonlocal http_writer
        http_writer += 1
        return httpx.Response(
            200,
            json={"date": "2026-12-15", "base": "EUR", "quote": "GBP", "rate": 0.83},
        )

    p_writer = FrankfurterExchangeRateProvider(
        transport=httpx.MockTransport(_writer),
        redis_client=healthy_redis,  # type: ignore[arg-type]
    )
    await p_writer.get_rate(
        from_currency="EUR", to_currency="GBP", observation_date=date(2026, 12, 15)
    )
    assert http_writer == 1 and healthy_redis.set_calls == 1

    p_reader = FrankfurterExchangeRateProvider(
        transport=httpx.MockTransport(lambda _r: httpx.Response(500)),
        redis_client=healthy_redis,  # type: ignore[arg-type]
    )
    cached_q = await p_reader.get_rate(
        from_currency="EUR", to_currency="GBP", observation_date=date(2026, 12, 15)
    )
    assert cached_q.is_available is True and cached_q.rate == Decimal("0.83000000")


@pytest.mark.asyncio
async def test_postgres_historical_persistence_dedup_and_phase4_5_6_compatibility(
    db_session: AsyncSession,
) -> None:
    owner = User(
        email="fx-owner@competex.test",
        full_name="FX Audit Owner",
        password_hash="hashed-password",
    )
    db_session.add(owner)
    await db_session.flush()

    org = Organization(name="FX Audit Org", slug="fx-audit-org", owner_id=owner.id)
    mkt_de = Market(
        code="DE-FX", name="Germany", country_code="DE", currency_code="EUR", region="EU"
    )
    src = ResearchSource(
        source_key="permitted_jsonld",
        name="Permitted JSON-LD",
        source_type="structured_feed",
        base_url="https://example.org",
        supported_countries=["DE"],
        supported_methods=["http"],
        is_active=True,
    )
    db_session.add_all([org, mkt_de, src])
    await db_session.flush()

    comp = Competitor(
        organization_id=org.id,
        market_id=mkt_de.id,
        name="EuroAudio",
        slug="euroaudio",
        domain="euroaudio.example",
        website_url="https://euroaudio.example",
        source_key="permitted_jsonld",
    )
    db_session.add(comp)
    await db_session.flush()

    prod = Product(
        organization_id=org.id,
        competitor_id=comp.id,
        market_id=mkt_de.id,
        source_id=src.id,
        external_id="fx-sku-1",
        title="Studio Monitor EU",
        brand="EuroAudio",
        product_url="https://euroaudio.example/p1",
        source_url="https://euroaudio.example/p1",
        data_quality_status=DataQualityStatus.VALID.value,
        availability="in_stock",
        collected_at=datetime.now(UTC),
    )
    db_session.add(prod)
    await db_session.flush()

    today = datetime.now(UTC).date()
    d_hist_1 = today - timedelta(days=10)
    d_hist_2 = today - timedelta(days=5)
    d_hist_missing = today - timedelta(days=3)

    obs1 = PriceObservation(
        organization_id=org.id,
        product_id=prod.id,
        market_id=mkt_de.id,
        source_id=src.id,
        price_amount=Decimal("100.0000"),
        currency_code="EUR",
        normalized_currency_code="USD",
        normalized_price_amount=Decimal("105.0000"),
        exchange_rate_used=Decimal("1.05000000"),
        conversion_status="converted",
        source_url=prod.source_url,
        observed_at=datetime(d_hist_1.year, d_hist_1.month, d_hist_1.day, 12, 0, tzinfo=UTC),
    )
    obs2 = PriceObservation(
        organization_id=org.id,
        product_id=prod.id,
        market_id=mkt_de.id,
        source_id=src.id,
        price_amount=Decimal("100.0000"),
        currency_code="EUR",
        conversion_status="native",
        source_url=prod.source_url,
        observed_at=datetime(d_hist_2.year, d_hist_2.month, d_hist_2.day, 12, 0, tzinfo=UTC),
    )
    obs_missing = PriceObservation(
        organization_id=org.id,
        product_id=prod.id,
        market_id=mkt_de.id,
        source_id=src.id,
        price_amount=Decimal("100.0000"),
        currency_code="EUR",
        conversion_status="native",
        source_url=prod.source_url,
        observed_at=datetime(
            d_hist_missing.year, d_hist_missing.month, d_hist_missing.day, 12, 0, tzinfo=UTC
        ),
    )
    db_session.add_all([obs1, obs2, obs_missing])
    await db_session.commit()

    http_hits = 0

    def _hist_handler(request: httpx.Request) -> httpx.Response:
        nonlocal http_hits
        http_hits += 1
        q_date = request.url.params.get("date")
        if q_date == d_hist_1.isoformat():
            return httpx.Response(
                200, json={"date": q_date, "base": "EUR", "quote": "USD", "rate": 1.05}
            )
        if q_date == d_hist_2.isoformat():
            return httpx.Response(
                200, json={"date": q_date, "base": "EUR", "quote": "USD", "rate": 1.12}
            )
        if q_date == d_hist_missing.isoformat():
            return httpx.Response(404, json={"status": 404, "message": "not found"})
        return httpx.Response(
            200, json={"date": today.isoformat(), "base": "EUR", "quote": "USD", "rate": 1.25}
        )

    provider = FrankfurterExchangeRateProvider(
        transport=httpx.MockTransport(_hist_handler),
        session_factory=get_session_factory(),
        max_retries=0,
    )

    pricing_svc = PricingAnalyticsService(fx_provider=provider, fallback_policy="strict")
    hist = await pricing_svc.compute_pricing_history(
        db_session,
        organization_id=org.id,
        target_currency="USD",
    )
    pts = hist["observations"]
    assert len(pts) == 3
    assert pts[0]["converted_price_amount"] == "105.0000"
    assert pts[0]["exchange_rate_date"] == d_hist_1.isoformat()
    assert pts[1]["converted_price_amount"] == "112.0000"
    assert pts[1]["exchange_rate_date"] == d_hist_2.isoformat()
    assert pts[2]["converted_price_amount"] is None
    assert pts[2]["conversion_status"] == "unavailable"

    fx_rows = list((await db_session.execute(select(ExchangeRateObservation))).scalars().all())
    assert len(fx_rows) == 2

    offline_db_provider = FrankfurterExchangeRateProvider(
        transport=httpx.MockTransport(lambda _r: httpx.Response(500)),
        session_factory=get_session_factory(),
        max_retries=0,
    )
    rehydrated = await offline_db_provider.get_rate(
        from_currency="EUR", to_currency="USD", observation_date=d_hist_2
    )
    assert rehydrated.is_available is True
    assert rehydrated.rate == Decimal("1.12000000")
    assert rehydrated.exchange_rate_observation_id is not None

    await db_session.refresh(obs1)
    assert obs1.normalized_price_amount == Decimal("105.0000")

    cfg = MonitoringConfiguration(
        organization_id=org.id,
        name="Euro Monitor",
        created_by_id=owner.id,
        target_type=MonitoringTargetType.PRODUCT.value,
        target_identifiers=[str(prod.id)],
        market_id=mkt_de.id,
        selected_sources=[],
        frequency=MonitoringFrequency.DAILY.value,
        enabled=True,
        status="active",
    )
    db_session.add(cfg)
    await db_session.commit()

    detector_fx1 = ChangeDetectionEngine(fx_provider=provider)
    first = await detector_fx1.detect_and_persist(
        db_session,
        config=cfg,
        execution_id=None,
        products=[prod],
        source_succeeded=True,
        source_failures={},
    )
    assert first == []
    await db_session.commit()

    detector_fx2 = ChangeDetectionEngine(
        fx_provider=ConfiguredExchangeRateProvider(
            json.dumps({"source": "FX Moved", "base": "EUR", "rates": {"USD": "1.95"}})
        )
    )
    second = await detector_fx2.detect_and_persist(
        db_session,
        config=cfg,
        execution_id=None,
        products=[prod],
        source_succeeded=True,
        source_failures={},
    )
    assert [c for c in second if c.change_category == "pricing"] == []

    # Phase 6 preserves original currency + conversion methodology
    strat_analyzer = PricingStrategyAnalyzer(fx_provider=provider)
    strategies = await strat_analyzer.analyze(
        db_session,
        organization_id=org.id,
        products=[prod],
        target_currency="USD",
        precomputed_pricing={
            "summaries": [
                {
                    "product_id": str(prod.id),
                    "product_title": prod.title,
                    "competitor_id": str(comp.id),
                    "competitor_name": comp.name,
                    "country_code": "DE",
                    "currency_code": "EUR",
                    "match_group_key": None,
                    "current_price": "100.0000",
                    "converted_current_price": "112.0000",
                    "fx_source": "Frankfurter API v2 (Blended)",
                    "exchange_rate_used": "1.12000000",
                    "exchange_rate_timestamp": datetime(
                        2026, 12, 12, 16, 0, tzinfo=UTC
                    ).isoformat(),
                    "exchange_rate_date": "2026-12-12",
                    "fx_rate_type": "blended",
                    "fx_provider_key": "blended",
                    "data_freshness": "fresh",
                    "latest_observed_at": obs2.observed_at.isoformat(),
                    "availability": "in_stock",
                    "discount_percent": None,
                }
            ],
            "country_differences": [],
        },
        recent_changes=[],
    )
    assert len(strategies) == 1
    ps = strategies[0]
    assert ps.currency_code == "USD"
    assert ps.original_currency_code == "EUR"
    assert ps.original_observed_price == "100.0000"
    assert ps.exchange_rate_date == date(2026, 12, 12)
    assert ps.fx_rate_type == "blended"
    assert "Frankfurter API v2" in (ps.fx_conversion_methodology or "")

    bundle = StrategicSynthesisBundle(
        organization_id=org.id,
        country_code="DE",
        target_currency="USD",
        window_days=30,
        generated_at=datetime.now(UTC),
        executive_summary="FX compatibility summary.",
        overall_confidence=ConfidenceBreakdown(
            score=0.8,
            tier=ConfidenceTier.HIGH,
            sample_size_factor=0.8,
            match_factor=0.8,
            freshness_factor=0.9,
            source_diversity_factor=0.6,
            consistency_factor=1.0,
            limiting_factors=[],
        ),
        pricing_strategies=[ps],
        customer_needs=CustomerNeedsReportOut(
            availability_status="unavailable",
            minimum_sample_threshold=5,
            total_verified_reviews=0,
            text_reviews_count=0,
            sample_size_limitation="None",
            methodology="Test",
        ),
        limitations=[],
        data_quality={},
        methodology="Test",
    )
    rep_gen = ExecutiveReportGenerator()
    report_dict = rep_gen.build(bundle)
    assert report_dict["sections"]["pricing_strategy"][0]["original_currency_code"] == "EUR"
    assert "Original Price: 100.0000 EUR" in report_dict["markdown_content"]

    report_out = ExecutiveReportOut(
        id=uuid4(),
        organization_id=org.id,
        analysis_run_id=None,
        title=report_dict["title"],
        report_type="executive_strategy",
        country_code="DE",
        target_currency="USD",
        window_days=30,
        executive_summary=bundle.executive_summary,
        ai_enhanced=False,
        overall_confidence=0.8,
        sections=report_dict["sections"],
        markdown_content=report_dict["markdown_content"],
        evidence_refs=[],
        limitations=[],
        methodology="Test",
        generated_at=datetime.now(UTC),
    )
    pdf_bytes = ExecutivePdfRenderer().render(report_out)
    assert pdf_bytes.startswith(b"%PDF") and len(pdf_bytes) > 500
