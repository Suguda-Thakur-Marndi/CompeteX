"""Controlled tools for inspecting authorized sources and configured markets."""

from __future__ import annotations

from typing import Any

from app.agents.tools.context import AgentToolContext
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
