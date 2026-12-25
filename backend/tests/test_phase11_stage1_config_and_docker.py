"""Stage 1 tests: production/staging configuration validation & Docker artifact invariants."""

from __future__ import annotations

from pathlib import Path

import pytest
from app.core.config import Settings, validate_runtime_configuration

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_validate_runtime_configuration_rejects_unsafe_production_defaults() -> None:
    """Reject weak secrets, placeholders, wildcard/localhost CORS, SQLite, & shared key."""
    # Valid production baseline
    valid = Settings(
        _env_file=None,
        environment="production",
        jwt_secret_key="xK9#pL2$mQ7!rT5^zW8*vB3&nN6@cV4(",
        connector_secret_encryption_key="aZ8!kM3$pR9@tY2^wX5*cB7&nL4#qJ6)",
        database_url="postgresql+asyncpg://prod_u:strong_db_pass@pg.internal:5432/competex",
        redis_url="redis://redis.internal:6379/0",
        cors_origins="https://app.competex.example.com",
        cookie_secure=True,
        gemini_api_key=None,
        google_api_key=None,
        openai_api_key=None,
    )
    warnings = validate_runtime_configuration(valid)
    assert any("No live AI provider" in w for w in warnings)

    # Weak JWT & localhost CORS in production must raise
    with pytest.raises(ValueError, match="JWT_SECRET_KEY"):
        validate_runtime_configuration(
            valid.model_copy(update={"jwt_secret_key": "short-prod-key123"})
        )

    with pytest.raises(ValueError, match="localhost"):
        validate_runtime_configuration(
            valid.model_copy(update={"cors_origins": "http://localhost:5173"})
        )

    with pytest.raises(ValueError, match="wildcard"):
        validate_runtime_configuration(valid.model_copy(update={"cors_origins": "*"}))

    with pytest.raises(ValueError, match="CONNECTOR_SECRET_ENCRYPTION_KEY"):
        validate_runtime_configuration(
            valid.model_copy(update={"connector_secret_encryption_key": None})
        )

    with pytest.raises(ValueError, match="distinct"):
        validate_runtime_configuration(
            valid.model_copy(update={"connector_secret_encryption_key": valid.jwt_secret_key})
        )

    with pytest.raises(ValueError, match="SQLite"):
        validate_runtime_configuration(
            valid.model_copy(update={"database_url": "sqlite+aiosqlite:///./bad.db"})
        )


def test_production_docker_and_env_templates_present_and_hardened() -> None:
    """Verify multi-stage Dockerfile, production Compose, Nginx config, and env templates exist."""
    dockerfile = (REPO_ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8")
    assert "AS production" in dockerfile
    assert "USER competex" in dockerfile
    assert "HEALTHCHECK" in dockerfile

    compose_prod = (REPO_ROOT / "docker-compose.prod.yml").read_text(encoding="utf-8")
    assert "target: production" in compose_prod
    assert "no-new-privileges:true" in compose_prod
    assert "frontend/Dockerfile.prod" in compose_prod
    assert '"-m", "app.worker"' in compose_prod

    nginx_conf = (REPO_ROOT / "infrastructure" / "nginx" / "nginx.conf").read_text(encoding="utf-8")
    assert "X-Content-Type-Options" in nginx_conf
    assert "X-Frame-Options" in nginx_conf
    assert "server_tokens off;" in nginx_conf
    assert "Content-Security-Policy" in nginx_conf
    assert "set $api_upstream http://backend:8000;" in nginx_conf
    assert "proxy_pass $api_upstream;" in nginx_conf

    frontend_dockerfile = (REPO_ROOT / "frontend" / "Dockerfile.prod").read_text(encoding="utf-8")
    assert "COPY frontend/package.json" in frontend_dockerfile
    assert "COPY infrastructure/nginx/nginx.conf" in frontend_dockerfile
    assert "../infrastructure" not in frontend_dockerfile

    root_dockerignore = (REPO_ROOT / ".dockerignore").read_text(encoding="utf-8")
    assert ".env" in root_dockerignore
    assert "backend/" in root_dockerignore

    assert (REPO_ROOT / ".env.staging.example").exists()
    assert (REPO_ROOT / ".env.production.example").exists()
