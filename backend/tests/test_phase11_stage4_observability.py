"""Stage 4 tests: structured JSON logging, redaction, tracing, metrics & alert rules."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest
import yaml
from app.core.config import get_settings
from app.core.logging import JsonLogFormatter, redact_sensitive_text
from app.core.observability import (
    get_observability,
    normalize_route_label,
    parse_or_create_trace_context,
    reset_observability,
)
from app.main import create_app
from httpx import ASGITransport, AsyncClient

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_secret_redaction_and_json_log_formatter() -> None:
    """Verify logs emit valid JSON and scrub passwords, keys, bearer tokens & DSN credentials."""
    raw = (
        "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.secret.sig "
        "gemini=AIzaSyDummyKeyValue1234567890 openai=sk-proj-abcdef123456 "
        "dsn=postgresql+asyncpg://admin:SuperSecretPass99@db:5432/competex "
        "password=MyPassword123?api_key=leakvalue99"
    )
    cleaned = redact_sensitive_text(raw)
    assert "SuperSecretPass99" not in cleaned
    assert "AIzaSyDummyKeyValue1234567890" not in cleaned
    assert "sk-proj-abcdef123456" not in cleaned
    assert "eyJhbGciOiJIUzI1NiJ9" not in cleaned
    assert "MyPassword123" not in cleaned
    assert "leakvalue99" not in cleaned
    assert "***REDACTED***" in cleaned

    formatter = JsonLogFormatter()
    rec = logging.LogRecord(
        name="competex.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Login failed for user password=%s token=Bearer abcdefgh1234",
        args=("TopSecretPass!",),
        exc_info=None,
    )
    rec.event_type = "auth_test"
    rec.status_code = 401
    parsed = json.loads(formatter.format(rec))
    assert parsed["level"] == "INFO"
    assert parsed["event_type"] == "auth_test"
    assert parsed["status_code"] == 401
    assert "TopSecretPass!" not in parsed["message"]
    assert "abcdefgh1234" not in parsed["message"]
    assert "trace_id" in parsed and "request_id" in parsed


def test_traceparent_parsing_and_route_cardinality_normalization() -> None:
    """Verify W3C traceparent extraction and UUID/numeric segment collapsing."""
    tp = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"
    trace_id, span_id = parse_or_create_trace_context(tp, None)
    assert trace_id == "4bf92f3577b34da6a3ce929d0e0e4736"
    assert len(span_id) == 16

    norm = normalize_route_label(
        "/api/v1/autonomous-research/projects/11111111-2222-3333-4444-555555555555/items/42"
    )
    assert norm == "/api/v1/autonomous-research/projects/{id}/items/{n}"


@pytest.mark.asyncio
async def test_metrics_endpoint_auth_tracing_and_health_details() -> None:
    """Verify /metrics Prometheus format, bearer token auth, trace headers & health/details."""
    reset_observability()
    obs = get_observability()
    obs.record_ai_call(
        provider="gemini",
        model="gemini-2.5-flash",
        status="success",
        latency_ms=420,
        prompt_tokens=150,
        completion_tokens=75,
    )
    obs.record_error(
        exc_type="RuntimeError",
        message="Upstream failed with api_key=AIzaSySecretLeak987654321",
        route="/api/v1/test",
        request_id="req-1",
        trace_id="trace-1",
    )

    dev_app = create_app(
        get_settings().model_copy(
            update={
                "metrics_enabled": True,
                "metrics_bearer_token": None,
                "rate_limit_enabled": False,
            }
        )
    )
    async with AsyncClient(transport=ASGITransport(app=dev_app), base_url="http://testserver") as c:
        h = await c.get(
            "/api/v1/health",
            headers={
                "X-Request-ID": "p11-req-abc",
                "traceparent": "00-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa-bbbbbbbbbbbbbbbb-01",
            },
        )
        assert h.status_code == 200
        assert h.headers["x-request-id"] == "p11-req-abc"
        assert h.headers["x-trace-id"] == "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
        assert h.headers["traceparent"].startswith("00-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa-")

        m = await c.get("/api/v1/metrics")
        assert m.status_code == 200
        assert "competex_http_requests_total" in m.text
        assert "competex_db_healthy" in m.text
        assert "competex_redis_healthy" in m.text
        assert (
            'competex_ai_calls_total{provider="gemini",model="gemini-2.5-flash",status="success"} 1'
            in m.text
        )

        d = await c.get("/api/v1/health/details")
        assert d.status_code == 200
        body = d.json()
        assert body["database"]["status"] == "healthy"
        assert body["redis"]["status"] == "healthy"
        assert "queues" in body
        assert "AIzaSySecretLeak987654321" not in json.dumps(body)

    # Token-protected /metrics enforcement
    tok_app = create_app(
        get_settings().model_copy(
            update={
                "metrics_enabled": True,
                "metrics_bearer_token": "super-secret-scrape-token-xyz",
                "rate_limit_enabled": False,
            }
        )
    )
    async with AsyncClient(transport=ASGITransport(app=tok_app), base_url="http://testserver") as c:
        assert (await c.get("/api/v1/metrics")).status_code == 401
        assert (
            await c.get("/api/v1/metrics", headers={"Authorization": "Bearer wrong-token"})
        ).status_code == 403
        ok = await c.get(
            "/api/v1/metrics",
            headers={"Authorization": "Bearer super-secret-scrape-token-xyz"},
        )
        assert ok.status_code == 200

    # Production fail-closed when token is missing
    prod_no_tok_app = create_app(
        get_settings().model_copy(
            update={
                "environment": "production",
                "metrics_enabled": True,
                "metrics_bearer_token": None,
                "metrics_require_token_in_production": True,
                "rate_limit_enabled": False,
            }
        )
    )
    async with AsyncClient(
        transport=ASGITransport(app=prod_no_tok_app), base_url="http://testserver"
    ) as c:
        assert (await c.get("/api/v1/metrics")).status_code == 403


def test_monitoring_configs_and_alert_rules_valid_yaml() -> None:
    """Validate Prometheus config, 9 required alert rules, and Grafana dashboard JSON."""
    prom_path = REPO_ROOT / "infrastructure" / "monitoring" / "prometheus.yml"
    alerts_path = REPO_ROOT / "infrastructure" / "monitoring" / "alerts.yml"
    dash_path = REPO_ROOT / "infrastructure" / "monitoring" / "grafana-dashboard.json"

    prom = yaml.safe_load(prom_path.read_text(encoding="utf-8"))
    assert prom["scrape_configs"][0]["metrics_path"] == "/api/v1/metrics"

    alerts = yaml.safe_load(alerts_path.read_text(encoding="utf-8"))
    rule_names = {r["alert"] for r in alerts["groups"][0]["rules"]}
    expected = {
        "CompeteXApiErrorSpike",
        "CompeteXHighResponseLatencyP95",
        "CompeteXDatabaseUnavailable",
        "CompeteXRedisUnavailable",
        "CompeteXMemoryExhaustionRisk",
        "CompeteXCpuSaturation",
        "CompeteXQueueBacklog",
        "CompeteXAiProviderFailures",
        "CompeteXAuthAnomalySpike",
    }
    assert expected.issubset(rule_names)

    dash = json.loads(dash_path.read_text(encoding="utf-8"))
    assert len(dash["panels"]) >= 6
