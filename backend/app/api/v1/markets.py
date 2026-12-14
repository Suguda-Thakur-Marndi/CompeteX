"""Global e-commerce market endpoints."""

from uuid import UUID

from fastapi import APIRouter, Query, status

from app.api.deps import CurrentUser, DbSession
from app.schemas.market import MarketCreate, MarketRead, MarketUpdate
from app.services.market import MarketService

router = APIRouter(prefix="/markets", tags=["Markets"])


@router.get("", response_model=list[MarketRead], summary="List configured markets")
async def list_markets(
    _: CurrentUser,
    session: DbSession,
    active_only: bool = Query(default=False),
) -> list[MarketRead]:
    """Return configured e-commerce markets."""
    return await MarketService(session).list_markets(active_only=active_only)


@router.post(
    "",
    response_model=MarketRead,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new market",
)
async def create_market(
    payload: MarketCreate,
    _: CurrentUser,
    session: DbSession,
) -> MarketRead:
    """Create a new target global e-commerce market definition."""
    return await MarketService(session).create_market(payload)


@router.patch("/{market_id}", response_model=MarketRead, summary="Update market")
async def update_market(
    market_id: UUID,
    payload: MarketUpdate,
    _: CurrentUser,
    session: DbSession,
) -> MarketRead:
    """Update market metadata or active state."""
    return await MarketService(session).update_market(market_id, payload)
