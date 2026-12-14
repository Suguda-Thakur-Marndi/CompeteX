"""Market configuration service."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError
from app.repositories.market import MarketRepository
from app.schemas.market import MarketCreate, MarketRead, MarketUpdate


class MarketService:
    """Manages target global e-commerce markets."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.market_repo = MarketRepository(session)

    async def list_markets(self, *, active_only: bool = False) -> list[MarketRead]:
        markets = await self.market_repo.list_all(active_only=active_only)
        return [MarketRead.model_validate(market) for market in markets]

    async def create_market(self, payload: MarketCreate) -> MarketRead:
        existing = await self.market_repo.get_by_code(payload.code)
        if existing is not None:
            raise ConflictError(f"Market with code '{payload.code}' already exists")

        market = await self.market_repo.create(**payload.model_dump())
        await self.session.commit()
        return MarketRead.model_validate(market)

    async def update_market(self, market_id: UUID, payload: MarketUpdate) -> MarketRead:
        market = await self.market_repo.get_by_id(market_id)
        if market is None:
            raise NotFoundError("Market not found")

        updates = payload.model_dump(exclude_unset=True)
        if updates:
            market = await self.market_repo.update(market, updates)
            await self.session.commit()
        return MarketRead.model_validate(market)
