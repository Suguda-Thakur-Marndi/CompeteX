"""Product and historical price intelligence endpoints."""

from uuid import UUID

from fastapi import APIRouter, Query

from app.api.deps import CurrentUser, DbSession
from app.schemas.collection import PriceObservationRead, ProductDetailRead, ProductRead
from app.services.collection import ProductQueryService

router = APIRouter(prefix="/products", tags=["Products"])


@router.get("", response_model=list[ProductRead], summary="List collected products")
async def list_products(
    current_user: CurrentUser,
    session: DbSession,
    organization_id: UUID | None = Query(default=None),
    project_id: UUID | None = Query(default=None),
    market_id: UUID | None = Query(default=None),
    source_id: UUID | None = Query(default=None),
    search: str | None = Query(default=None),
) -> list[ProductRead]:
    """List normalized collected products with latest observed price."""
    return await ProductQueryService(session).list_products(
        current_user,
        organization_id=organization_id,
        project_id=project_id,
        market_id=market_id,
        source_id=source_id,
        search=search,
    )


@router.get("/{product_id}", response_model=ProductDetailRead, summary="Get product details")
async def get_product(
    product_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
) -> ProductDetailRead:
    """Retrieve detailed product metadata, variants, specifications, and source attribution."""
    return await ProductQueryService(session).get_product(current_user, product_id)


@router.get(
    "/{product_id}/prices",
    response_model=list[PriceObservationRead],
    summary="List historical price observations for a product",
)
async def list_product_prices(
    product_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    market_id: UUID | None = Query(default=None),
) -> list[PriceObservationRead]:
    """Return historical price observations preserving original currencies and timestamps."""
    return await ProductQueryService(session).list_product_prices(
        current_user,
        product_id,
        market_id=market_id,
    )
