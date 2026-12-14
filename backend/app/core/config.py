"""Application configuration loaded from environment variables."""

import json
from functools import lru_cache
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings for the CompeteX AI API service."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "CompeteX AI"
    app_version: str = "0.2.0"
    environment: Literal["development", "test", "staging", "production"] = "development"
    log_level: str = "INFO"
    api_v1_prefix: str = "/api/v1"

    jwt_secret_key: str
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60

    database_url: str
    db_pool_size: int = 5
    db_max_overflow: int = 10
    db_echo: bool = False

    redis_url: str
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # DataImpulse proxy configuration (credentials loaded strictly from environment)
    dataimpulse_enabled: bool = False
    dataimpulse_host: str = "gw.dataimpulse.com"
    dataimpulse_port: int = 823
    dataimpulse_sticky_port_start: int = 10000
    dataimpulse_sticky_port_end: int = 20000
    dataimpulse_sticky_ttl_minutes: int = 30
    dataimpulse_protocol: Literal["http", "https"] = "http"
    dataimpulse_username: str | None = None
    dataimpulse_password: str | None = None
    dataimpulse_allowed_countries: str = "IN,US,GB,DE"
    dataimpulse_reseller_api_url: str = "https://api.dataimpulse.com/reseller"

    proxy_timeout_seconds: float = 15.0
    proxy_max_retries: int = 2
    proxy_max_concurrency: int = 5
    proxy_healthcheck_url: str = "https://api.ipify.org?format=json"

    # Collection engine & evidence storage
    collection_user_agent: str = "CompeteX-AI/0.2 (research-collector@competex.local)"
    collection_http_timeout_seconds: float = 20.0
    collection_max_concurrency: int = 5
    collection_max_retries: int = 2
    collection_rate_limit_seconds: float = 0.5

    playwright_enabled: bool = True
    playwright_headless: bool = True
    playwright_timeout_ms: int = 30000

    evidence_storage_dir: str = "./storage/raw-evidence"

    # Background collection job runner
    job_worker_enabled: bool = True
    job_max_concurrency: int = 2
    job_default_max_attempts: int = 3

    @field_validator("jwt_secret_key")
    @classmethod
    def validate_jwt_secret(cls, value: str) -> str:
        secret = value.strip()
        if len(secret) < 16:
            raise ValueError("JWT_SECRET_KEY must be at least 16 characters long")
        return secret

    @field_validator("access_token_expire_minutes")
    @classmethod
    def validate_token_ttl(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("ACCESS_TOKEN_EXPIRE_MINUTES must be positive")
        return value

    @field_validator("dataimpulse_sticky_ttl_minutes")
    @classmethod
    def validate_sticky_ttl(cls, value: int) -> int:
        if not 1 <= value <= 120:
            raise ValueError("DATAIMPULSE_STICKY_TTL_MINUTES must be between 1 and 120")
        return value

    @field_validator("proxy_max_concurrency", "collection_max_concurrency", "job_max_concurrency")
    @classmethod
    def validate_positive_concurrency(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("Concurrency limits must be positive integers")
        return value

    @property
    def cors_origins_list(self) -> list[str]:
        raw = self.cors_origins.strip()
        if not raw:
            return []
        if raw.startswith("["):
            parsed = json.loads(raw)
            return [str(origin).strip() for origin in parsed if str(origin).strip()]
        return [origin.strip() for origin in raw.split(",") if origin.strip()]

    @property
    def dataimpulse_countries_list(self) -> list[str]:
        return [
            item.strip().upper()
            for item in self.dataimpulse_allowed_countries.split(",")
            if item.strip()
        ]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
