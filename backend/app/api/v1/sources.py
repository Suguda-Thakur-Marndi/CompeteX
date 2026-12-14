"""Data acquisition source endpoints."""

from uuid import UUID

from fastapi import APIRouter

from app.api.deps import CurrentUser, DbSession
from app.schemas.collection import ResearchSourceRead
from app.services.collection import SourceService

router = APIRouter(prefix="/sources", tags=["Sources"])


@router.get("", response_model=list[ResearchSourceRead], summary="List configured data sources")
async def list_sources(_: CurrentUser, session: DbSession) -> list[ResearchSourceRead]:
    """Return configured and active research data sources."""
    return await SourceService(session).sync_and_list()


@router.get("/{source_id}", response_model=ResearchSourceRead, summary="Get data source detail")
async def get_source(
    source_id: UUID,
    _: CurrentUser,
    session: DbSession,
) -> ResearchSourceRead:
    """Retrieve metadata for a specific configured data source."""
    return await SourceService(session).get_source(source_id)
