"""Structured schemas for the Pricing Intelligence Agent."""

from typing import Literal

from pydantic import BaseModel, Field


class PriceAnomalyFlag(BaseModel):
    """Detected unusual price movement across historical observations."""

    product_id: str
    product_title: str
    currency_code: str
    previous_price: str
    latest_price: str
    change_percent: float
    direction: Literal["increase", "decrease"]
    observed_at: str
    source_url: str
    explanation: str


class MarketPriceSnapshot(BaseModel):
    """Currency-preserving price summary for a product in a market."""

    price_observation_id: str | None = None
    product_id: str
    product_title: str
    country_code: str | None = None
    currency_code: str
    latest_price: str
    original_price: str | None = None
    is_discounted: bool = False
    min_price: str
    max_price: str
    observation_count: int
    availability: str | None = None
    shipping_info: str | None = None
    conversion_status: str = "native"
    source_url: str
    observed_at: str


class PricingIntelligenceLLMOutput(BaseModel):
    """Structured LLM summary over currency-preserved pricing telemetry."""

    summary: str = Field(min_length=5, max_length=2000)
    regional_pricing_observations: list[str] = Field(default_factory=list)
    price_change_notes: list[str] = Field(default_factory=list)
    currency_notes: str = Field(default="", max_length=1000)
