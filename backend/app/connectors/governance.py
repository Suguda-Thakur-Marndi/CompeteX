"""Source governance engine enforcing permissions, domains, licensing, and safety boundaries."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.connectors.contracts import ConnectorDescriptor, ConnectorLifecycleState
from app.connectors.security import SSRFBlockedError, validate_external_url
from app.core.exceptions import AppError

_DISALLOWED_PROXY_SOURCES = {"dataimpulse", "foxyproxy"}
_BYPASS_TERMS = ("bypass_captcha", "solve_captcha", "bypass_paywall", "bypass_auth", "evade_waf")


class PermissionGovernanceError(AppError):
    """Raised when a collection or test action violates source permission or policy constraints."""

    def __init__(self, message: str, *, lifecycle_state: ConnectorLifecycleState) -> None:
        super().__init__(
            message,
            code="SOURCE_PERMISSION_DENIED",
            status_code=403,
            details={"lifecycle_state": lifecycle_state.value},
        )
        self.lifecycle_state = lifecycle_state


@dataclass(frozen=True, slots=True)
class GovernanceDecision:
    """Evaluated source permission verdict and effective lifecycle state."""

    allowed: bool
    lifecycle_state: ConnectorLifecycleState
    reason: str | None = None
    policy_snapshot: dict[str, Any] = field(default_factory=dict)


class SourceGovernanceEngine:
    """Evaluates provider permission, credentials, domains, country scope, and license policies."""

    async def evaluate(
        self,
        *,
        descriptor: ConnectorDescriptor,
        enabled: bool,
        permission_granted: bool,
        credentials: dict[str, str],
        allowed_domains: list[str],
        allowed_countries: list[str],
        allowed_categories: list[str],
        target_country: str | None = None,
        requested_data_category: str | None = None,
        target_url: str | None = None,
        settings_payload: dict[str, Any] | None = None,
        validate_dns: bool = True,
    ) -> GovernanceDecision:
        """Verify all governance gates before enabling, testing, or executing collection."""
        if descriptor.connector_key.lower() in _DISALLOWED_PROXY_SOURCES:
            return GovernanceDecision(
                allowed=False,
                lifecycle_state=ConnectorLifecycleState.PERMISSION_REQUIRED,
                reason="Proxy routing utilities (DataImpulse/FoxyProxy) are not data sources.",
            )

        payload_str = str(settings_payload or {}).lower()
        if any(term in payload_str for term in _BYPASS_TERMS):
            return GovernanceDecision(
                allowed=False,
                lifecycle_state=ConnectorLifecycleState.PERMISSION_REQUIRED,
                reason="Security control or anti-bot bypass configurations are prohibited.",
            )

        if not enabled:
            return GovernanceDecision(
                allowed=False,
                lifecycle_state=ConnectorLifecycleState.DISABLED,
                reason="Connector configuration is disabled by organization policy.",
            )

        if not permission_granted:
            return GovernanceDecision(
                allowed=False,
                lifecycle_state=ConnectorLifecycleState.PERMISSION_REQUIRED,
                reason=(
                    "Provider access permission has not been attested or approved in Source Policy."
                ),
            )

        missing_auth = [k for k in descriptor.auth_requirements if not credentials.get(k)]
        if missing_auth:
            return GovernanceDecision(
                allowed=False,
                lifecycle_state=ConnectorLifecycleState.AUTHENTICATION_REQUIRED,
                reason=f"Missing required credentials: {', '.join(missing_auth)}.",
            )

        effective_countries = {c.strip().upper() for c in allowed_countries if c.strip()}
        if not effective_countries:
            effective_countries = {c.upper() for c in descriptor.supported_countries}
        if target_country:
            norm_country = target_country.strip().upper()
            if norm_country not in descriptor.supported_countries:
                return GovernanceDecision(
                    allowed=False,
                    lifecycle_state=ConnectorLifecycleState.PERMISSION_REQUIRED,
                    reason=(
                        f"Country '{norm_country}' is outside provider coverage "
                        f"{list(descriptor.supported_countries)}."
                    ),
                )
            if effective_countries and norm_country not in effective_countries:
                return GovernanceDecision(
                    allowed=False,
                    lifecycle_state=ConnectorLifecycleState.PERMISSION_REQUIRED,
                    reason=f"Country '{norm_country}' is restricted by organization Source Policy.",
                )

        if requested_data_category:
            cat = requested_data_category.strip().lower()
            allowed_cats = {c.strip().lower() for c in allowed_categories if c.strip()}
            if cat not in {c.lower() for c in descriptor.supported_data_categories}:
                return GovernanceDecision(
                    allowed=False,
                    lifecycle_state=ConnectorLifecycleState.PERMISSION_REQUIRED,
                    reason=f"Provider does not expose permitted '{cat}' data.",
                )
            if allowed_cats and cat not in allowed_cats:
                return GovernanceDecision(
                    allowed=False,
                    lifecycle_state=ConnectorLifecycleState.PERMISSION_REQUIRED,
                    reason=f"Data category '{cat}' is blocked by organization Source Policy.",
                )

        if descriptor.requires_target_url and not target_url:
            return GovernanceDecision(
                allowed=False,
                lifecycle_state=ConnectorLifecycleState.CONFIGURED,
                reason="A permitted target_url is required before collecting from this connector.",
            )

        if target_url:
            try:
                await validate_external_url(
                    target_url,
                    allowed_domains=allowed_domains,
                    resolve_dns=validate_dns,
                )
            except SSRFBlockedError as exc:
                return GovernanceDecision(
                    allowed=False,
                    lifecycle_state=ConnectorLifecycleState.PERMISSION_REQUIRED,
                    reason=exc.message,
                )

        return GovernanceDecision(
            allowed=True,
            lifecycle_state=ConnectorLifecycleState.CONFIGURED,
            policy_snapshot={
                "connector_key": descriptor.connector_key,
                "permission_granted": True,
                "allowed_domains": list(allowed_domains),
                "allowed_countries": sorted(effective_countries),
                "allowed_categories": list(
                    allowed_categories or descriptor.supported_data_categories
                ),
                "license_notes": descriptor.license_notes,
            },
        )
