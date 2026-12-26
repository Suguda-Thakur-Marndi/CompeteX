"""Application configuration loaded from environment variables."""

import json
from functools import lru_cache
from typing import Any, Literal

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
    app_version: str = "0.5.0"
    environment: Literal["development", "test", "staging", "production"] = "development"
    log_level: str = "INFO"
    api_v1_prefix: str = "/api/v1"

    jwt_secret_key: str
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60

    database_url: str
    db_pool_size: int = 5
    db_max_overflow: int = 10
    db_pool_timeout: float = 30.0
    db_pool_recycle: int = 1800
    db_command_timeout_seconds: float = 30.0
    db_echo: bool = False
    db_ssl_mode: Literal["disable", "prefer", "require", "verify-ca", "verify-full"] = "prefer"
    db_ssl_ca_file: str | None = None
    run_migrations_on_startup: bool = True

    redis_url: str
    redis_ssl_ca_file: str | None = None
    redis_auth_mode: Literal["url", "aws_iam"] = "url"
    redis_username: str | None = None
    redis_iam_replication_group_id: str | None = None
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Phase 11 Production Security, Rate Limiting & Operational Controls
    rate_limit_enabled: bool = True
    rate_limit_auth_rpm: int = 20
    rate_limit_api_rpm: int = 240
    rate_limit_heavy_rpm: int = 30
    auth_lockout_max_attempts: int = 8
    auth_lockout_window_seconds: int = 900
    max_request_body_bytes: int = 2_097_152
    security_headers_enabled: bool = True
    csp_policy: str = (
        "default-src 'self'; img-src 'self' data: https:; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' data: https://fonts.gstatic.com; "
        "script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'"
    )
    metrics_enabled: bool = True
    metrics_bearer_token: str | None = None
    metrics_require_token_in_production: bool = True
    trusted_proxy_hops: int = 0
    redis_max_connections: int = 50
    job_retry_base_seconds: float = 2.0
    job_retry_max_seconds: float = 60.0
    job_lease_ttl_seconds: int = 300
    research_lease_ttl_seconds: int = 600
    dlq_max_entries: int = 1000
    backup_encryption_key: str | None = None
    backup_dir: str = "./backups"
    backup_retention_days: int = 14
    backup_s3_bucket: str | None = None
    backup_gcs_bucket: str | None = None
    backup_offsite_region: str = "us-east-1"
    tls_probe_status_file: str | None = None
    web_concurrency: int = 2

    # Phase 12 Cloud TLS, Secrets, Sessions, CSRF, SSO & Error Tracking
    cookie_secure: bool = False
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    cookie_domain: str | None = None
    refresh_token_expire_days: int = 14
    csrf_protection_enabled: bool = True
    max_concurrent_sessions_per_user: int = 10
    enforce_https_redirect: bool = False
    secrets_provider: Literal["env", "aws_secrets_manager", "gcp_secret_manager"] = "env"
    aws_secrets_manager_secret_id: str | None = None
    gcp_secret_manager_project_id: str | None = None
    sentry_dsn: str | None = None
    sentry_traces_sample_rate: float = 0.1
    sso_callback_base_url: str | None = None
    sso_state_ttl_seconds: int = 600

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
    collection_user_agent: str = "CompeteXAI/1.0"
    collection_http_timeout_seconds: float = 20.0
    collection_max_concurrency: int = 5
    collection_max_retries: int = 2
    collection_rate_limit_seconds: float = 0.5

    playwright_enabled: bool = True
    playwright_headless: bool = True
    playwright_timeout_ms: int = 30000

    # Open Food Facts API v3.6 compliance & environment configuration
    openfoodfacts_environment: Literal["staging", "production"] = "staging"
    openfoodfacts_contact_email: str | None = None
    openfoodfacts_app_name: str = "CompeteXAI/1.0"
    openfoodfacts_production_base_url: str = "https://world.openfoodfacts.org"
    openfoodfacts_staging_base_url: str = "https://world.openfoodfacts.net"
    openfoodfacts_prices_base_url: str = "https://prices.openfoodfacts.org"
    openfoodfacts_staging_username: str | None = None
    openfoodfacts_staging_password: str | None = None
    openfoodfacts_product_read_rpm: int = 15
    openfoodfacts_search_rpm: int = 10
    openfoodfacts_timeout_seconds: float = 15.0
    openfoodfacts_max_retries: int = 2
    openfoodfacts_circuit_failure_threshold: int = 5
    openfoodfacts_circuit_recovery_seconds: float = 60.0

    evidence_storage_dir: str = "./storage/raw-evidence"

    # Background collection job runner
    job_worker_enabled: bool = True
    job_max_concurrency: int = 2
    job_default_max_attempts: int = 3

    # Phase 3 LLM provider & agent orchestration settings (keys strictly from environment)
    llm_provider: Literal["gemini", "openai"] = "gemini"
    llm_model: str | None = None
    gemini_default_model: str = "gemini-2.5-flash"
    openai_default_model: str = "gpt-4o-mini"
    gemini_api_key: str | None = None
    google_api_key: str | None = None
    openai_api_key: str | None = None
    llm_temperature: float = 0.0
    llm_timeout_seconds: float = 45.0
    llm_max_retries: int = 2
    llm_input_cost_per_1m_tokens: float | None = None
    llm_output_cost_per_1m_tokens: float | None = None
    llm_pricing_json: str = ""

    # Phase 3 autonomous execution bounds & checkpointing
    agent_worker_enabled: bool = True
    agent_max_concurrency: int = 2
    agent_default_max_duration_seconds: int = 300
    agent_default_max_iterations: int = 12
    agent_default_max_collection_tasks: int = 10
    agent_default_max_retries: int = 2
    agent_default_max_tokens: int = 120000
    agent_default_max_cost_usd: float | None = None
    agent_stale_observation_days: int = 30
    agent_checkpoint_enabled: bool = True
    agent_scheduler_poll_seconds: float = 30.0

    # Phase 4 FX provider & analytics freshness settings (zero hardcoded FX rates)
    fx_provider_mode: Literal["auto", "frankfurter", "configured", "disabled"] = "auto"
    fx_frankfurter_base_url: str = "https://api.frankfurter.dev/v2"
    fx_frankfurter_providers: str = ""
    fx_historical_fallback_policy: Literal["strict", "prior_available"] = "strict"
    fx_rates_json: str = ""
    fx_timeout_seconds: float = 10.0
    fx_cache_ttl_seconds: int = 3600
    fx_historical_cache_ttl_seconds: int = 2592000
    fx_metadata_cache_ttl_seconds: int = 86400
    fx_max_retries: int = 2
    analytics_stale_days: int = 30

    # Phase 5 Continuous Monitoring, Alerts & Automated Research Bounds
    monitoring_worker_enabled: bool = True
    monitoring_max_concurrency: int = 2
    monitoring_min_interval_minutes: int = 60
    monitoring_max_monitors_per_org: int = 50
    monitoring_max_runs_per_day_per_org: int = 250
    monitoring_max_auto_research_per_day_per_org: int = 10
    monitoring_auto_research_cooldown_minutes: int = 360
    monitoring_lock_ttl_seconds: int = 600
    monitoring_default_timeout_seconds: int = 180
    monitoring_default_max_retries: int = 2
    monitoring_significant_price_pct: float = 10.0

    # Phase 5 Notifications & Configurable Email Provider (never expose secrets)
    smtp_enabled: bool = False
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_from_email: str | None = None
    smtp_use_tls: bool = True
    smtp_timeout_seconds: float = 10.0
    notification_max_retries: int = 3

    # Phase 6 Strategic Intelligence & Executive Reporting bounds
    strategic_default_window_days: int = 30
    strategic_min_reviews_threshold: int = 3
    strategic_ai_enabled: bool = True

    # Phase 8 Multi-Source Connector Ecosystem & Encrypted Vault Settings
    connector_secret_encryption_key: str | None = None
    connector_default_timeout_seconds: float = 20.0
    connector_default_freshness_hours: int = 24
    connector_max_feed_bytes: int = 5242880
    serpapi_api_key: str | None = None
    dataforseo_login: str | None = None
    dataforseo_password: str | None = None
    trustpilot_api_key: str | None = None
    trustpilot_api_secret: str | None = None
    yotpo_app_key: str | None = None
    yotpo_secret_key: str | None = None
    bazaarvoice_passkey: str | None = None

    # Phase 9 Predictive Market Intelligence & Forecasting bounds
    forecast_max_horizon_days: int = 90
    forecast_max_window_days: int = 365
    forecast_max_products_per_request: int = 20
    forecast_max_concurrency: int = 4
    forecast_cache_ttl_seconds: int = 300
    forecast_stale_days: int = 30
    forecast_ai_enabled: bool = True

    # Phase 10 Human-in-the-Loop Approval Governance defaults
    autonomous_approval_default_ttl_hours: int = 72
    autonomous_approval_require_separation_of_duties: bool = False
    autonomous_approval_max_auto_tool_calls: int | None = None
    autonomous_approval_max_auto_cost_usd: float | None = None

    # Five Core External Intelligence APIs (Gemini & SerpApi keys reused from above)
    tavily_api_key: str | None = None
    tavily_base_url: str = "https://api.tavily.com"
    tavily_default_depth: Literal["basic", "advanced"] = "basic"
    tavily_rate_limit_rpm: int = 30

    firecrawl_api_key: str | None = None
    firecrawl_base_url: str = "https://api.firecrawl.dev/v2"
    firecrawl_max_depth: int = 2
    firecrawl_max_pages: int = 5
    firecrawl_max_content_bytes: int = 250_000
    firecrawl_denied_domains: str = ""
    firecrawl_allowed_domains: str = ""
    firecrawl_respect_robots: bool = True
    firecrawl_rate_limit_rpm: int = 20

    serpapi_base_url: str = "https://serpapi.com"
    serpapi_rate_limit_rpm: int = 30

    newsapi_api_key: str | None = None
    newsapi_base_url: str = "https://newsapi.org/v2"
    newsapi_default_lookback_days: int = 30
    newsapi_max_description_chars: int = 400
    newsapi_rate_limit_rpm: int = 30

    external_api_connect_timeout_seconds: float = 8.0
    external_api_read_timeout_seconds: float = 20.0
    external_api_max_retries: int = 2
    external_api_circuit_failure_threshold: int = 4
    external_api_circuit_recovery_seconds: float = 60.0
    intelligence_provider_timeout_seconds: float = 35.0
    intelligence_job_deadline_seconds: float = 150.0

    @field_validator(
        "llm_model",
        "gemini_api_key",
        "google_api_key",
        "openai_api_key",
        "llm_input_cost_per_1m_tokens",
        "llm_output_cost_per_1m_tokens",
        "agent_default_max_cost_usd",
        "autonomous_approval_max_auto_tool_calls",
        "autonomous_approval_max_auto_cost_usd",
        "smtp_host",
        "smtp_username",
        "smtp_password",
        "smtp_from_email",
        "openfoodfacts_contact_email",
        "openfoodfacts_staging_username",
        "openfoodfacts_staging_password",
        "connector_secret_encryption_key",
        "metrics_bearer_token",
        "backup_encryption_key",
        "backup_s3_bucket",
        "backup_gcs_bucket",
        "db_ssl_ca_file",
        "redis_ssl_ca_file",
        "redis_username",
        "redis_iam_replication_group_id",
        "tls_probe_status_file",
        "cookie_domain",
        "aws_secrets_manager_secret_id",
        "gcp_secret_manager_project_id",
        "sentry_dsn",
        "sso_callback_base_url",
        "serpapi_api_key",
        "dataforseo_login",
        "dataforseo_password",
        "trustpilot_api_key",
        "trustpilot_api_secret",
        "yotpo_app_key",
        "yotpo_secret_key",
        "bazaarvoice_passkey",
        "tavily_api_key",
        "firecrawl_api_key",
        "newsapi_api_key",
        mode="before",
    )
    @classmethod
    def coerce_empty_str_to_none(cls, value: Any) -> Any:
        """Convert blank Docker Compose / .env defaults (`''`) to None cleanly."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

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

    @field_validator(
        "proxy_max_concurrency",
        "collection_max_concurrency",
        "job_max_concurrency",
        "agent_max_concurrency",
        "monitoring_max_concurrency",
        "forecast_max_concurrency",
        "forecast_max_horizon_days",
        "forecast_max_window_days",
        "forecast_max_products_per_request",
    )
    @classmethod
    def validate_positive_concurrency(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("Concurrency limits must be positive integers")
        return value

    @field_validator("openfoodfacts_product_read_rpm")
    @classmethod
    def validate_off_read_rpm(cls, value: int) -> int:
        if not 1 <= value <= 15:
            raise ValueError("OPENFOODFACTS_PRODUCT_READ_RPM must be between 1 and 15 per IP")
        return value

    @field_validator("openfoodfacts_search_rpm")
    @classmethod
    def validate_off_search_rpm(cls, value: int) -> int:
        if not 1 <= value <= 10:
            raise ValueError("OPENFOODFACTS_SEARCH_RPM must be between 1 and 10 per IP")
        return value

    @property
    def resolved_openfoodfacts_user_agent(self) -> str | None:
        """Build 'CompeteXAI/1.0 (CONTACT_EMAIL)' strictly when a contact email is configured."""
        raw = self.openfoodfacts_contact_email
        if not raw or not raw.strip():
            return None
        email = raw.strip()
        if "@" not in email or "." not in email.split("@", 1)[-1]:
            return None
        return f"{self.openfoodfacts_app_name.strip()} ({email})"

    @property
    def resolved_gemini_api_key(self) -> str | None:
        raw = self.gemini_api_key or self.google_api_key
        return raw.strip() if raw and raw.strip() else None

    @property
    def resolved_openai_api_key(self) -> str | None:
        raw = self.openai_api_key
        return raw.strip() if raw and raw.strip() else None

    @property
    def resolved_tavily_api_key(self) -> str | None:
        raw = self.tavily_api_key
        return raw.strip() if raw and raw.strip() else None

    @property
    def resolved_firecrawl_api_key(self) -> str | None:
        raw = self.firecrawl_api_key
        return raw.strip() if raw and raw.strip() else None

    @property
    def resolved_serpapi_api_key(self) -> str | None:
        raw = self.serpapi_api_key
        return raw.strip() if raw and raw.strip() else None

    @property
    def resolved_newsapi_api_key(self) -> str | None:
        raw = self.newsapi_api_key
        return raw.strip() if raw and raw.strip() else None

    @property
    def firecrawl_denied_domains_list(self) -> list[str]:
        return [
            d.strip().lower().lstrip(".")
            for d in self.firecrawl_denied_domains.split(",")
            if d.strip()
        ]

    @property
    def firecrawl_allowed_domains_list(self) -> list[str]:
        return [
            d.strip().lower().lstrip(".")
            for d in self.firecrawl_allowed_domains.split(",")
            if d.strip()
        ]

    @property
    def postgres_sync_dsn(self) -> str:
        """Return a psycopg-compatible PostgreSQL DSN for LangGraph checkpointing."""
        return self.database_url.replace("postgresql+asyncpg://", "postgresql://", 1)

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
    def smtp_configured(self) -> bool:
        """Return True when SMTP email delivery is enabled and minimally configured."""
        return bool(self.smtp_enabled and self.smtp_host and self.smtp_from_email)

    @property
    def dataimpulse_countries_list(self) -> list[str]:
        return [
            item.strip().upper()
            for item in self.dataimpulse_allowed_countries.split(",")
            if item.strip()
        ]


_INSECURE_PLACEHOLDER_MARKERS = (
    "replace-with",
    "changeme",
    "example-secret",
    "test-jwt",
    "dev-secret",
)


def validate_runtime_configuration(settings: Settings) -> list[str]:
    """Validate production/staging configuration invariants and return non-fatal warnings."""
    errors: list[str] = []
    warnings: list[str] = []
    is_strict = settings.environment in ("staging", "production")

    secret_lower = settings.jwt_secret_key.lower()
    if is_strict:
        if len(settings.jwt_secret_key.strip()) < 32:
            errors.append("JWT_SECRET_KEY must be at least 32 characters in staging/production")
        if any(marker in secret_lower for marker in _INSECURE_PLACEHOLDER_MARKERS):
            errors.append("JWT_SECRET_KEY uses an insecure placeholder value")

        origins = settings.cors_origins_list
        if not origins:
            errors.append("CORS_ORIGINS must define at least one explicit origin")
        if any(origin == "*" for origin in origins):
            errors.append("CORS_ORIGINS cannot contain wildcard '*' in staging/production")
        if settings.environment == "production" and any(
            "localhost" in origin.lower() or "127.0.0.1" in origin for origin in origins
        ):
            errors.append("CORS_ORIGINS cannot permit localhost/127.0.0.1 origins in production")

        db_lower = settings.database_url.lower()
        if db_lower.startswith("sqlite"):
            errors.append(
                "SQLite DATABASE_URL is unsupported in staging/production; use PostgreSQL"
            )
        if "replace-with" in db_lower:
            errors.append("DATABASE_URL contains an unreplaced placeholder password")

        if settings.environment == "production":
            if settings.db_echo:
                errors.append("DB_ECHO must be false in production")
            if not settings.rate_limit_enabled:
                errors.append("RATE_LIMIT_ENABLED must be true in production")
            if not settings.security_headers_enabled:
                errors.append("SECURITY_HEADERS_ENABLED must be true in production")
            if not settings.cookie_secure:
                errors.append("COOKIE_SECURE must be true in production")
            if not settings.csrf_protection_enabled:
                errors.append("CSRF_PROTECTION_ENABLED must be true in production")
            if any(origin.startswith("http://") for origin in origins):
                errors.append("CORS_ORIGINS must use https:// in production")
            if not settings.connector_secret_encryption_key:
                errors.append("CONNECTOR_SECRET_ENCRYPTION_KEY is required in production")
            elif (
                settings.connector_secret_encryption_key.strip() == settings.jwt_secret_key.strip()
            ):
                errors.append(
                    "CONNECTOR_SECRET_ENCRYPTION_KEY must be distinct from JWT_SECRET_KEY"
                )

    if settings.cookie_samesite == "none" and not settings.cookie_secure:
        errors.append("COOKIE_SAMESITE=none requires COOKIE_SECURE=true")

    if settings.redis_auth_mode == "aws_iam":
        if not settings.redis_url.lower().startswith("rediss://"):
            errors.append("REDIS_AUTH_MODE=aws_iam requires rediss:// TLS URL")
        if not settings.redis_username or settings.redis_username.lower() == "default":
            errors.append(
                "REDIS_AUTH_MODE=aws_iam requires a non-default least-privilege REDIS_USERNAME"
            )
        if not settings.redis_iam_replication_group_id:
            errors.append("REDIS_AUTH_MODE=aws_iam requires REDIS_IAM_REPLICATION_GROUP_ID")

    if not settings.resolved_gemini_api_key and not settings.resolved_openai_api_key:
        warnings.append("No live AI provider API key configured; agents will use safe fallback")
    if settings.smtp_enabled and not settings.smtp_configured:
        warnings.append("SMTP_ENABLED is true but SMTP host/from address are incomplete")
    if is_strict and not settings.backup_encryption_key:
        warnings.append("BACKUP_ENCRYPTION_KEY is unset; backups will rely on host disk security")
    if settings.environment == "production" and not (
        settings.backup_s3_bucket or settings.backup_gcs_bucket
    ):
        warnings.append(
            "No off-site backup bucket configured (BACKUP_S3_BUCKET / BACKUP_GCS_BUCKET)"
        )
    if settings.environment == "production" and not settings.sentry_dsn:
        warnings.append("SENTRY_DSN is unset; external error tracking is disabled")
    if settings.environment == "production" and settings.db_ssl_mode == "disable":
        warnings.append("DB_SSL_MODE is 'disable' in production; use 'require' or 'verify-full'")
    if settings.environment == "production" and settings.redis_url.lower().startswith("redis://"):
        warnings.append("REDIS_URL uses plaintext redis:// in production; prefer rediss:// TLS")
    if is_strict:
        sso_cb = (settings.sso_callback_base_url or "").strip().lower()
        if (
            not sso_cb
            or not sso_cb.startswith("https://")
            or "localhost" in sso_cb
            or "127.0.0.1" in sso_cb
        ):
            warnings.append(
                "SSO_CALLBACK_BASE_URL must use a non-localhost https:// URL in staging/production"
            )
    if settings.environment == "staging":
        if not settings.cookie_secure:
            warnings.append(
                "COOKIE_SECURE is false in staging; enable HTTPS and COOKIE_SECURE=true"
            )
        if settings.db_ssl_mode == "disable":
            warnings.append(
                "DB_SSL_MODE is 'disable' in staging; prefer 'require' or 'verify-full'"
            )
        if settings.redis_url.lower().startswith("redis://"):
            warnings.append("REDIS_URL uses plaintext redis:// in staging; prefer rediss:// TLS")

    if errors:
        raise ValueError("; ".join(errors))
    return warnings


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
