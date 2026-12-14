"""Market repository."""

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.market import Market


class MarketRepository:
    """Queries and persistence operations for Market entities."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(self, market_id: UUID) -> Market | None:
        result = await self.session.execute(select(Market).where(Market.id == market_id))
        return result.scalar_one_or_none()

    async def get_by_code(self, code: str) -> Market | None:
        result = await self.session.execute(
            select(Market).where(Market.code == code.strip().upper())
        )
        return result.scalar_one_or_none()

    async def list_all(self, *, active_only: bool = False) -> list[Market]:
        stmt = select(Market)
        if active_only:
            stmt = stmt.where(Market.is_active.is_(True))
        stmt = stmt.order_by(Market.region.asc(), Market.name.asc())
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def create(self, **fields: Any) -> Market:
        market = Market(**fields)
        self.session.add(market)
        await self.session.flush()
        await self.session.refresh(market)
        return market

    async def update(self, market: Market, updates: dict[str, Any]) -> Market:
        for key, value in updates.items():
            setattr(market, key, value)
        await self.session.flush()
        await self.session.refresh(market)
        return market
