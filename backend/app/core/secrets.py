"""Pluggable cloud secrets provider (env fallback, AWS Secrets Manager, GCP Secret Manager)."""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from abc import ABC, abstractmethod
from typing import Any

from app.core.config import Settings

logger = logging.getLogger(__name__)


class SecretProvider(ABC):
    """Abstract runtime secret lookup interface supporting caching and rotation refresh."""

    @abstractmethod
    def get_secret(self, name: str, default: str | None = None) -> str | None:
        """Retrieve a secret value by key without ever logging its content."""

    def refresh(self) -> None:
        """Force reload of cached secret material after a rotation event."""
        return None

    def get_metadata(self) -> dict[str, Any]:
        """Return safe, non-secret audit metadata about loaded secrets."""
        return {"provider": type(self).__name__, "version_id": None, "keys_count": 0}


class EnvSecretProvider(SecretProvider):
    """Local development and container-injected environment variable provider."""

    def get_secret(self, name: str, default: str | None = None) -> str | None:
        raw = os.getenv(name)
        if raw is None or not raw.strip():
            return default
        return raw.strip()


class AwsSecretsManagerProvider(SecretProvider):
    """AWS Secrets Manager JSON bundle loader with TTL caching & env fallback.

    Uses `boto3` when installed and IAM role / STS credentials are configured.
    Never logs secret values or emits raw exception payloads containing credentials.
    """

    def __init__(self, *, secret_id: str, region: str = "us-east-1", cache_ttl_s: int = 300):
        self.secret_id = secret_id
        self.region = region
        self.cache_ttl_s = max(30, int(cache_ttl_s))
        self._cache: dict[str, str] = {}
        self._version_id: str | None = None
        self._loaded_at = 0.0
        self._lock = threading.Lock()

    def _load_bundle(self) -> dict[str, str]:
        try:
            import boto3  # type: ignore[import-not-found]
        except ImportError:
            logger.warning(
                "boto3 not installed; AWS Secrets Manager provider falling back to env variables"
            )
            return {}
        try:
            client = boto3.client("secretsmanager", region_name=self.region)
            resp = client.get_secret_value(SecretId=self.secret_id)
            self._version_id = str(resp.get("VersionId")) if resp.get("VersionId") else None
            raw = resp.get("SecretString") or "{}"
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return {str(k): str(v) for k, v in parsed.items() if v is not None}
        except Exception as exc:
            logger.warning(
                "Unable to load secret bundle from AWS Secrets Manager (%s); using env fallback",
                type(exc).__name__,
            )
        return {}

    def get_metadata(self) -> dict[str, Any]:
        with self._lock:
            return {
                "provider": "aws_secrets_manager",
                "secret_id_configured": bool(self.secret_id),
                "region": self.region,
                "version_id": self._version_id,
                "keys_count": len(self._cache),
                "key_names": sorted(self._cache.keys()),
            }

    def get_secret(self, name: str, default: str | None = None) -> str | None:
        now = time.monotonic()
        with self._lock:
            if not self._cache or (now - self._loaded_at) >= self.cache_ttl_s:
                loaded = self._load_bundle()
                if loaded:
                    self._cache = loaded
                self._loaded_at = now
            val = self._cache.get(name)
        if val is not None and val.strip():
            return val.strip()
        env_val = os.getenv(name)
        return env_val.strip() if env_val and env_val.strip() else default

    def refresh(self) -> None:
        with self._lock:
            self._loaded_at = 0.0


class GcpSecretManagerProvider(SecretProvider):
    """GCP Secret Manager provider using google-cloud-secret-manager when available."""

    def __init__(self, *, project_id: str, cache_ttl_s: int = 300):
        self.project_id = project_id
        self.cache_ttl_s = max(30, int(cache_ttl_s))
        self._cache: dict[str, tuple[str, float]] = {}
        self._lock = threading.Lock()

    def get_secret(self, name: str, default: str | None = None) -> str | None:
        now = time.monotonic()
        with self._lock:
            cached = self._cache.get(name)
            if cached and (now - cached[1]) < self.cache_ttl_s:
                return cached[0]
        try:
            from google.cloud import secretmanager  # type: ignore[import-not-found]

            client = secretmanager.SecretManagerServiceClient()
            secret_path = f"projects/{self.project_id}/secrets/{name}/versions/latest"
            resp = client.access_secret_version(request={"name": secret_path})
            val = resp.payload.data.decode("utf-8").strip()
            with self._lock:
                self._cache[name] = (val, now)
            return val
        except ImportError:
            logger.warning(
                "google-cloud-secret-manager not installed; falling back to env variables"
            )
        except Exception as exc:
            logger.warning(
                "Unable to access GCP secret %s (%s); using env fallback",
                name,
                type(exc).__name__,
            )
        env_val = os.getenv(name)
        return env_val.strip() if env_val and env_val.strip() else default

    def refresh(self) -> None:
        with self._lock:
            self._cache.clear()


def build_secret_provider(settings: Settings) -> SecretProvider:
    """Instantiate the configured secret manager provider cleanly."""
    if (
        settings.secrets_provider == "aws_secrets_manager"
        and settings.aws_secrets_manager_secret_id
    ):
        return AwsSecretsManagerProvider(
            secret_id=settings.aws_secrets_manager_secret_id,
            region=settings.backup_offsite_region,
        )
    if settings.secrets_provider == "gcp_secret_manager" and settings.gcp_secret_manager_project_id:
        return GcpSecretManagerProvider(project_id=settings.gcp_secret_manager_project_id)
    return EnvSecretProvider()


_REQUIRED_SECRET_KEYS: tuple[str, ...] = (
    "JWT_SECRET_KEY",
    "DATABASE_URL",
    "REDIS_URL",
    "CONNECTOR_SECRET_ENCRYPTION_KEY",
)

_RECOMMENDED_SECRET_KEYS: tuple[str, ...] = (
    "BACKUP_ENCRYPTION_KEY",
    "METRICS_BEARER_TOKEN",
    "GEMINI_API_KEY",
    "TAVILY_API_KEY",
    "FIRECRAWL_API_KEY",
    "SERPAPI_API_KEY",
    "NEWSAPI_API_KEY",
    "SENTRY_DSN",
)


def validate_required_secrets(settings: Settings, provider: SecretProvider) -> dict[str, Any]:
    """Audit presence of critical and recommended secrets without exposing any values."""
    env_map = {
        "JWT_SECRET_KEY": settings.jwt_secret_key,
        "DATABASE_URL": settings.database_url,
        "REDIS_URL": settings.redis_url,
        "CONNECTOR_SECRET_ENCRYPTION_KEY": settings.connector_secret_encryption_key,
        "BACKUP_ENCRYPTION_KEY": settings.backup_encryption_key,
        "METRICS_BEARER_TOKEN": settings.metrics_bearer_token,
        "GEMINI_API_KEY": settings.resolved_gemini_api_key,
        "TAVILY_API_KEY": settings.resolved_tavily_api_key,
        "FIRECRAWL_API_KEY": settings.resolved_firecrawl_api_key,
        "SERPAPI_API_KEY": settings.resolved_serpapi_api_key,
        "NEWSAPI_API_KEY": settings.resolved_newsapi_api_key,
        "SENTRY_DSN": settings.sentry_dsn,
    }
    missing_required: list[str] = []
    missing_recommended: list[str] = []
    present: list[str] = []

    for key in _REQUIRED_SECRET_KEYS:
        val = env_map.get(key) or provider.get_secret(key)
        if val:
            present.append(key)
        else:
            missing_required.append(key)
    for key in _RECOMMENDED_SECRET_KEYS:
        val = env_map.get(key) or provider.get_secret(key)
        if val:
            present.append(key)
        else:
            missing_recommended.append(key)

    return {
        "provider": settings.secrets_provider,
        "present_keys": sorted(present),
        "missing_required": missing_required,
        "missing_recommended": missing_recommended,
        "metadata": provider.get_metadata(),
    }


def audit_and_load_runtime_secrets(settings: Settings) -> dict[str, Any]:
    """Initialize secret provider at startup and emit non-secret audit telemetry."""
    provider = build_secret_provider(settings)
    report = validate_required_secrets(settings, provider)
    logger.info(
        "Secret provider initialized (%s): %d present, %d missing_required",
        settings.secrets_provider,
        len(report["present_keys"]),
        len(report["missing_required"]),
        extra={"event_type": "secrets_loaded", "secrets_provider": settings.secrets_provider},
    )
    if settings.environment == "production" and report["missing_required"]:
        raise RuntimeError(
            "Missing required production secrets: " + ", ".join(report["missing_required"])
        )
    return report


def get_secret_provider_status(settings: Settings) -> dict[str, Any]:
    """Return safe, non-secret status metadata about secret backend & TLS configuration."""
    return {
        "provider": settings.secrets_provider,
        "aws_configured": bool(
            settings.secrets_provider == "aws_secrets_manager"
            and settings.aws_secrets_manager_secret_id
        ),
        "gcp_configured": bool(
            settings.secrets_provider == "gcp_secret_manager"
            and settings.gcp_secret_manager_project_id
        ),
        "tls_redirect_enabled": settings.enforce_https_redirect,
        "cookie_secure": settings.cookie_secure,
        "db_ssl_mode": settings.db_ssl_mode,
        "redis_tls_enabled": settings.redis_url.lower().startswith("rediss://"),
    }
