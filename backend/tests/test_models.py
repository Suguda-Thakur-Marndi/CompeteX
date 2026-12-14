"""Pydantic schema and model validation tests."""

from uuid import uuid4

import pytest
from app.models.membership import OrganizationRole
from app.models.research_project import ProjectStatus
from app.schemas.auth import RegisterRequest
from app.schemas.market import MarketCreate
from app.schemas.organization import OrganizationMemberCreate
from app.schemas.research_project import ResearchProjectCreate
from pydantic import ValidationError


def test_register_request_rejects_short_password_and_blank_name() -> None:
    with pytest.raises(ValidationError):
        RegisterRequest(email="user@example.com", full_name="Valid Name", password="short")

    with pytest.raises(ValidationError):
        RegisterRequest(email="user@example.com", full_name="   ", password="ValidPassword123")


def test_market_create_normalizes_codes_and_validates_iso_lengths() -> None:
    market = MarketCreate(
        code=" us ",
        name="United States",
        country_code="us",
        currency_code="usd",
        region="North America",
        marketplace_domain="AMAZON.COM",
    )
    assert market.code == "US"
    assert market.country_code == "US"
    assert market.currency_code == "USD"
    assert market.marketplace_domain == "amazon.com"

    with pytest.raises(ValidationError):
        MarketCreate(
            code="INVALID CODE!",
            name="Test",
            country_code="US",
            currency_code="USD",
            region="North America",
        )

    with pytest.raises(ValidationError):
        MarketCreate(
            code="US",
            name="United States",
            country_code="US",
            currency_code="USDOLLAR",
            region="North America",
        )


def test_organization_member_cannot_directly_assign_owner_role() -> None:
    with pytest.raises(ValidationError):
        OrganizationMemberCreate(email="peer@competex.ai", role=OrganizationRole.OWNER)


def test_research_project_create_defaults_to_draft_and_cleans_text() -> None:
    project = ResearchProjectCreate(
        organization_id=uuid4(),
        name="  Nordic Audio Monitors  ",
        description="   ",
        target_category=" Consumer Electronics ",
    )
    assert project.name == "Nordic Audio Monitors"
    assert project.description is None
    assert project.target_category == "Consumer Electronics"
    assert project.status == ProjectStatus.DRAFT
