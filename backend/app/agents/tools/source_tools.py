"""Controlled tools for inspecting authorized sources and configured markets."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.agents.tools.context import AgentToolContext
from app.models.connector import ConnectorConfiguration
from app.repositories.collection import ResearchSourceRepository
from app.repositories.market import MarketRepository


async def list_available_sources(ctx: AgentToolContext) -> list[dict[str, Any]]:
    """Sync registered Phase 2 connectors and return active source descriptors."""
    async with ctx.session_factory() as session:
        repo = ResearchSourceRepository(session)
        for connector in ctx.job_manager.registry.list_sources():
            await repo.upsert_from_descriptor(connector.describe())
        await session.commit()

        rows = await repo.list_all()
        active: list[dict[str, Any]] = []
        for src in rows:
            if not src.is_active or not ctx.job_manager.registry.has(src.source_key):
                continue
            active.append(
                {
                    "source_id": str(src.id),
                    "source_key": src.source_key,
                    "name": src.name,
                    "source_type": src.source_type,
                    "base_url": src.base_url,
                    "supported_countries": list(src.supported_countries),
                    "supported_methods": list(src.supported_methods),
                    "requires_proxy": src.requires_proxy,
                    "permissions_notes": src.permissions_notes,
                    "supports_reviews": bool(src.config_metadata.get("supports_reviews", False)),
                }
            )
        return active


async def check_market_configuration(
    ctx: AgentToolContext,
    target_countries: list[str],
) -> dict[str, Any]:
    """Validate requested country codes against configured active markets."""
    async with ctx.session_factory() as session:
        markets = await MarketRepository(session).list_all(active_only=True)

    by_country: dict[str, dict[str, str]] = {}
    for market in markets:
        by_country[market.country_code.strip().upper()] = {
            "market_id": str(market.id),
            "code": market.code,
            "name": market.name,
            "country_code": market.country_code.upper(),
            "currency_code": market.currency_code.upper(),
            "region": market.region,
        }

    supported: list[dict[str, str]] = []
    unsupported: list[str] = []
    for raw_code in target_countries:
        code = raw_code.strip().upper()
        if code in by_country:
            supported.append(by_country[code])
        elif code not in unsupported:
            unsupported.append(code)

    return {
        "configured_markets": supported,
        "unsupported_countries": unsupported,
        "all_active_countries": sorted(by_country.keys()),
    }


async def list_permitted_org_connectors(
    ctx: AgentToolContext,
    organization_id: UUID,
) -> list[dict[str, Any]]:
    """Return enabled Phase 8 tenant connectors with verified Source Policy permission."""
    async with ctx.session_factory() as session:
        rows = list(
            (
                await session.execute(
                    select(ConnectorConfiguration)
                    .options(selectinload(ConnectorConfiguration.policy))
                    .where(
                        ConnectorConfiguration.organization_id == organization_id,
                        ConnectorConfiguration.enabled.is_(True),
                    )
                )
            )
            .scalars()
            .all()
        )
        permitted: list[dict[str, Any]] = []
        for cfg in rows:
            if cfg.policy is None or not cfg.policy.permission_granted:
                continue
            permitted.append(
                {
                    "configuration_id": str(cfg.id),
                    "connector_key": cfg.connector_key,
                    "name": cfg.name,
                    "lifecycle_state": cfg.lifecycle_state,
                    "allowed_domains": list(cfg.policy.allowed_domains or cfg.allowed_domains),
                    "allowed_countries": list(cfg.policy.allowed_countries or []),
                    "allowed_categories": list(cfg.policy.allowed_categories or []),
                }
            )
        return permitted
