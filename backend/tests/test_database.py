"""Database connectivity and relational constraint tests."""

import pytest
from app.core.security import hash_password
from app.models.market import Market
from app.models.membership import OrganizationMembership, OrganizationRole
from app.models.organization import Organization
from app.models.user import User
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.mark.asyncio
async def test_database_connectivity_and_tables_exist(db_session: AsyncSession) -> None:
    result = await db_session.execute(text("SELECT 1"))
    assert result.scalar_one() == 1

    tables_result = await db_session.execute(
        text("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'")
    )
    table_names = {row[0] for row in tables_result.all()}
    expected = {
        "users",
        "organizations",
        "organization_memberships",
        "markets",
        "research_projects",
    }
    assert expected.issubset(table_names)


@pytest.mark.asyncio
async def test_unique_constraints_are_enforced(db_session: AsyncSession) -> None:
    user = User(
        email="owner@competex.ai",
        full_name="Owner User",
        password_hash=hash_password("StrongPassword123!"),
    )
    db_session.add(user)
    await db_session.flush()

    org = Organization(name="Alpha Intel", slug="alpha-intel", owner_id=user.id)
    db_session.add(org)
    await db_session.flush()

    membership = OrganizationMembership(
        organization_id=org.id,
        user_id=user.id,
        role=OrganizationRole.OWNER.value,
    )
    db_session.add(membership)
    await db_session.commit()

    duplicate_membership = OrganizationMembership(
        organization_id=org.id,
        user_id=user.id,
        role=OrganizationRole.ADMIN.value,
    )
    db_session.add(duplicate_membership)
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()

    market_one = Market(
        code="US",
        name="United States",
        country_code="US",
        currency_code="USD",
        region="North America",
    )
    market_two = Market(
        code="US",
        name="Duplicate US",
        country_code="US",
        currency_code="USD",
        region="North America",
    )
    db_session.add_all([market_one, market_two])
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()
