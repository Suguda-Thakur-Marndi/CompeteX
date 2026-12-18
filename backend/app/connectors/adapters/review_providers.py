"""Permitted customer review provider adapters (Trustpilot, Yotpo, Bazaarvoice)."""

from __future__ import annotations

import asyncio
import json
import time
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from app.collectors.base import RawEvidencePayload
from app.collectors.http.client import AsyncHttpCollectionClient, HttpCollectionError
from app.connectors.contracts import (
    ConnectorAdapter,
    ConnectorCategory,
    ConnectorCollectOutput,
    ConnectorDescriptor,
    ConnectorHealthResult,
    ConnectorLifecycleState,
    NormalizedReviewRecord,
    ProvenanceOrigin,
)
from app.connectors.security import extract_source_http_status, redact_secrets
from app.core.config import Settings
from app.proxy.config import ProxyEndpoint
from app.strategic_intelligence.evidence import redact_pii


def _parse_iso_dt(raw: Any) -> datetime | None:
    if not raw or not isinstance(raw, str):
        return None
    try:
        dt = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    except ValueError:
        return None


def _to_decimal(val: Any) -> Decimal | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        return Decimal(str(val))
    except (InvalidOperation, ValueError):
        return None


class TrustpilotLicensedConnector(ConnectorAdapter):
    """Official Trustpilot licensed Business Unit / Service Review API connector."""

    descriptor = ConnectorDescriptor(
        connector_key="trustpilot_business",
        provider_name="Trustpilot",
        name="Trustpilot Licensed Review API",
        category=ConnectorCategory.REVIEW_INTELLIGENCE,
        base_url="https://api.trustpilot.com/v1",
        documentation_url="https://developers.trustpilot.com/",
        supported_countries=("IN", "US", "GB", "DE"),
        supported_data_categories=("reviews",),
        auth_requirements=("api_key",),
        permission_requirements=(
            "Requires authorized Trustpilot API credentials and Business Unit ID. Distinguishes "
            "aggregate TrustScore summaries from licensed individual review text access."
        ),
        rate_limit_rpm=20,
        available_fields=(
            "aggregate_rating",
            "review_count",
            "individual_review_text",
            "verified_order",
            "review_date",
        ),
        default_freshness_sla_hours=24,
        supports_reviews=True,
        supports_individual_reviews=True,
        license_notes="Trustpilot Data Licensing & API Terms prohibit unauthorized HTML scraping.",
    )

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def _resolve_key(self, credentials: dict[str, str]) -> str | None:
        return (
            credentials.get("api_key") or self._settings.trustpilot_api_key or ""
        ).strip() or None

    async def test_connection(
        self,
        *,
        settings_payload: dict[str, Any],
        credentials: dict[str, str],
        http_client: AsyncHttpCollectionClient,
    ) -> ConnectorHealthResult:
        api_key = self._resolve_key(credentials)
        if not api_key:
            return ConnectorHealthResult(
                lifecycle_state=ConnectorLifecycleState.AUTHENTICATION_REQUIRED,
                healthy=False,
                message="Trustpilot api_key is required in encrypted credentials.",
            )
        domain = str(settings_payload.get("business_domain") or "").strip()
        url = (
            "https://api.trustpilot.com/v1/business-units/find"
            if domain
            else "https://api.trustpilot.com/v1/categories"
        )
        params = {"name": domain, "apikey": api_key} if domain else {"apikey": api_key}
        t0 = time.perf_counter()
        try:
            resp = await http_client.get(url, params=params)
        except HttpCollectionError as exc:
            upstream = extract_source_http_status(exc)
            state = (
                ConnectorLifecycleState.AUTHENTICATION_REQUIRED
                if upstream in (401, 403)
                else ConnectorLifecycleState.ERROR
            )
            return ConnectorHealthResult(
                lifecycle_state=state,
                healthy=False,
                http_status=upstream,
                message=redact_secrets(exc.message, [api_key]),
            )
        latency = int((time.perf_counter() - t0) * 1000)
        return ConnectorHealthResult(
            lifecycle_state=ConnectorLifecycleState.ACTIVE,
            healthy=True,
            latency_ms=latency,
            http_status=resp.status_code,
            message="Trustpilot licensed API connectivity verified cleanly.",
        )

    async def collect(
        self,
        *,
        organization_id: str,
        country_code: str,
        currency_code: str,
        query: str | None,
        target_url: str | None,
        max_items: int,
        settings_payload: dict[str, Any],
        credentials: dict[str, str],
        http_client: AsyncHttpCollectionClient,
        proxy: ProxyEndpoint | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> ConnectorCollectOutput:
        _ = organization_id, country_code, currency_code, target_url, proxy
        api_key = self._resolve_key(credentials)
        if not api_key:
            raise HttpCollectionError("Missing Trustpilot api_key", status_code=401)
        business_unit_id = str(settings_payload.get("business_unit_id") or query or "").strip()
        if not business_unit_id:
            raise HttpCollectionError(
                "Trustpilot collection requires business_unit_id in settings or query",
                status_code=422,
            )

        summary_url = f"https://api.trustpilot.com/v1/business-units/{business_unit_id}"
        summary_resp = await http_client.get(
            summary_url,
            params={"apikey": api_key},
            cancel_event=cancel_event,
        )
        summary_data = json.loads(summary_resp.content.decode("utf-8"))
        evidence = [
            RawEvidencePayload(
                source_url=summary_url,
                content=summary_resp.content,
                content_type=summary_resp.content_type,
                http_status=summary_resp.status_code,
                captured_at=summary_resp.fetched_at,
            )
        ]

        text_permitted = bool(settings_payload.get("individual_reviews_permitted", False))
        reviews: list[NormalizedReviewRecord] = []
        warnings: list[str] = []

        if text_permitted:
            rev_url = f"https://api.trustpilot.com/v1/business-units/{business_unit_id}/reviews"
            try:
                rev_resp = await http_client.get(
                    rev_url,
                    params={"apikey": api_key, "perPage": min(max_items, 20)},
                    cancel_event=cancel_event,
                )
                evidence.append(
                    RawEvidencePayload(
                        source_url=rev_url,
                        content=rev_resp.content,
                        content_type=rev_resp.content_type,
                        http_status=rev_resp.status_code,
                        captured_at=rev_resp.fetched_at,
                    )
                )
                rev_payload = json.loads(rev_resp.content.decode("utf-8"))
                for item in list(rev_payload.get("reviews") or [])[:max_items]:
                    if not isinstance(item, dict):
                        continue
                    reviews.append(
                        NormalizedReviewRecord(
                            external_review_id=str(item.get("id") or ""),
                            product_external_id=business_unit_id,
                            product_title=summary_data.get("displayName"),
                            rating=_to_decimal(item.get("stars")),
                            rating_scale_max=Decimal("5"),
                            review_title=redact_pii(item.get("title"), max_length=200) or None,
                            review_text=redact_pii(item.get("text"), max_length=1500) or None,
                            reviewed_at=_parse_iso_dt(item.get("createdAt")),
                            verified_purchase=bool(item.get("isVerified")),
                            language=str(item.get("language") or "").strip() or None,
                            source_url=rev_url,
                            text_access_permitted=True,
                            is_aggregate_only=False,
                            consent_metadata={"provider": "trustpilot", "licensed_api": True},
                            provenance_origin=ProvenanceOrigin.PROVIDER_SUPPLIED,
                            raw_payload=item,
                        )
                    )
            except HttpCollectionError as exc:
                if extract_source_http_status(exc) in (401, 403):
                    warnings.append(
                        "Individual Trustpilot reviews denied (401/403); storing aggregate score."
                    )
                else:
                    raise

        if not reviews:
            score = summary_data.get("score") if isinstance(summary_data.get("score"), dict) else {}
            num_rev = summary_data.get("numberOfReviews")
            total_cnt = (
                num_rev.get("total")
                if isinstance(num_rev, dict)
                else (int(num_rev) if isinstance(num_rev, int) else None)
            )
            agg_rating = _to_decimal(score.get("trustScore") or summary_data.get("trustScore"))
            if agg_rating is not None:
                reviews.append(
                    NormalizedReviewRecord(
                        external_review_id=f"trustpilot-agg:{business_unit_id}",
                        product_external_id=business_unit_id,
                        product_title=summary_data.get("displayName"),
                        rating=agg_rating,
                        rating_scale_max=Decimal("5"),
                        review_text=None,
                        reviewed_at=datetime.now(UTC),
                        verified_purchase=None,
                        source_url=summary_url,
                        text_access_permitted=False,
                        is_aggregate_only=True,
                        aggregate_review_count=total_cnt,
                        consent_metadata={
                            "provider": "trustpilot",
                            "note": "Aggregate rating only; individual review text not accessed.",
                        },
                        provenance_origin=ProvenanceOrigin.PROVIDER_SUPPLIED,
                        raw_payload=summary_data,
                    )
                )

        return ConnectorCollectOutput(
            products=[],
            reviews=reviews,
            evidence=evidence,
            warnings=warnings,
            provider_metadata={
                "business_unit_id": business_unit_id,
                "text_permitted": text_permitted,
            },
            provenance_origin=ProvenanceOrigin.PROVIDER_SUPPLIED,
        )


class YotpoMerchantConnector(ConnectorAdapter):
    """Merchant-authorized Yotpo Reviews & UGC API connector."""

    descriptor = ConnectorDescriptor(
        connector_key="yotpo_reviews",
        provider_name="Yotpo",
        name="Yotpo Merchant-Authorized Reviews API",
        category=ConnectorCategory.REVIEW_INTELLIGENCE,
        base_url="https://api.yotpo.com/v1",
        documentation_url="https://apidocs.yotpo.com/",
        supported_countries=("IN", "US", "GB", "DE"),
        supported_data_categories=("reviews",),
        auth_requirements=("app_key",),
        permission_requirements=(
            "Requires merchant-authorized Yotpo app_key (and optional secret_key). Only accesses "
            "published/permitted UGC reviews with verified-buyer indicators."
        ),
        rate_limit_rpm=30,
        available_fields=("rating", "title", "content", "verified_buyer", "created_at"),
        default_freshness_sla_hours=24,
        supports_reviews=True,
        supports_individual_reviews=True,
    )

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def _resolve_app_key(self, credentials: dict[str, str]) -> str | None:
        return (credentials.get("app_key") or self._settings.yotpo_app_key or "").strip() or None

    async def test_connection(
        self,
        *,
        settings_payload: dict[str, Any],
        credentials: dict[str, str],
        http_client: AsyncHttpCollectionClient,
    ) -> ConnectorHealthResult:
        _ = settings_payload
        app_key = self._resolve_app_key(credentials)
        if not app_key:
            return ConnectorHealthResult(
                lifecycle_state=ConnectorLifecycleState.AUTHENTICATION_REQUIRED,
                healthy=False,
                message="Yotpo merchant app_key is required in encrypted configuration.",
            )
        url = f"https://api.yotpo.com/v1/widget/{app_key}/products/yotpo_site_reviews/reviews.json"
        t0 = time.perf_counter()
        try:
            resp = await http_client.get(url, params={"per_page": 1})
        except HttpCollectionError as exc:
            upstream = extract_source_http_status(exc)
            state = (
                ConnectorLifecycleState.AUTHENTICATION_REQUIRED
                if upstream in (401, 403)
                else ConnectorLifecycleState.ERROR
            )
            return ConnectorHealthResult(
                lifecycle_state=state,
                healthy=False,
                http_status=upstream,
                message=redact_secrets(exc.message, [app_key]),
            )
        latency = int((time.perf_counter() - t0) * 1000)
        return ConnectorHealthResult(
            lifecycle_state=ConnectorLifecycleState.ACTIVE,
            healthy=True,
            latency_ms=latency,
            http_status=resp.status_code,
            message="Yotpo merchant review API endpoint verified cleanly.",
        )

    async def collect(
        self,
        *,
        organization_id: str,
        country_code: str,
        currency_code: str,
        query: str | None,
        target_url: str | None,
        max_items: int,
        settings_payload: dict[str, Any],
        credentials: dict[str, str],
        http_client: AsyncHttpCollectionClient,
        proxy: ProxyEndpoint | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> ConnectorCollectOutput:
        _ = organization_id, country_code, currency_code, target_url, proxy
        app_key = self._resolve_app_key(credentials)
        if not app_key:
            raise HttpCollectionError("Missing Yotpo app_key", status_code=401)
        product_key = str(
            settings_payload.get("domain_key") or query or "yotpo_site_reviews"
        ).strip()
        url = f"https://api.yotpo.com/v1/widget/{app_key}/products/{product_key}/reviews.json"
        resp = await http_client.get(
            url,
            params={"per_page": min(max_items, 50)},
            cancel_event=cancel_event,
        )
        payload = json.loads(resp.content.decode("utf-8"))
        evidence = RawEvidencePayload(
            source_url=f"https://api.yotpo.com/v1/widget/reviews?product={product_key}",
            content=resp.content,
            content_type=resp.content_type,
            http_status=resp.status_code,
            captured_at=resp.fetched_at,
        )
        raw_reviews = list((payload.get("response") or {}).get("reviews") or [])[:max_items]
        reviews: list[NormalizedReviewRecord] = []
        for item in raw_reviews:
            if not isinstance(item, dict):
                continue
            reviews.append(
                NormalizedReviewRecord(
                    external_review_id=str(item.get("id") or ""),
                    product_external_id=product_key,
                    product_title=None,
                    rating=_to_decimal(item.get("score")),
                    rating_scale_max=Decimal("5"),
                    review_title=redact_pii(item.get("title"), max_length=200) or None,
                    review_text=redact_pii(item.get("content"), max_length=1500) or None,
                    reviewed_at=_parse_iso_dt(item.get("created_at")),
                    verified_purchase=bool(item.get("verified_buyer")),
                    source_url=evidence.source_url,
                    text_access_permitted=True,
                    is_aggregate_only=False,
                    consent_metadata={"provider": "yotpo", "merchant_authorized": True},
                    provenance_origin=ProvenanceOrigin.MERCHANT_SUBMITTED,
                    raw_payload=item,
                )
            )
        return ConnectorCollectOutput(
            products=[],
            reviews=reviews,
            evidence=[evidence],
            provider_metadata={"product_key": product_key, "reviews_count": len(reviews)},
            provenance_origin=ProvenanceOrigin.MERCHANT_SUBMITTED,
        )


class BazaarvoiceMerchantConnector(ConnectorAdapter):
    """Licensed Bazaarvoice Conversations Display API connector."""

    descriptor = ConnectorDescriptor(
        connector_key="bazaarvoice_conversations",
        provider_name="Bazaarvoice",
        name="Bazaarvoice Conversations Review API",
        category=ConnectorCategory.REVIEW_INTELLIGENCE,
        base_url="https://api.bazaarvoice.com/data",
        documentation_url="https://developer.bazaarvoice.com/conversations-api",
        supported_countries=("IN", "US", "GB", "DE"),
        supported_data_categories=("reviews",),
        auth_requirements=("passkey",),
        permission_requirements=(
            "Requires licensed Bazaarvoice passkey and ApiVersion=5.4 agreement. Syndicated "
            "reviews retain explicit Bazaarvoice attribution metadata."
        ),
        rate_limit_rpm=30,
        available_fields=("Rating", "Title", "ReviewText", "IsSyndicated", "SubmissionTime"),
        default_freshness_sla_hours=24,
        supports_reviews=True,
        supports_individual_reviews=True,
        license_notes="Bazaarvoice Conversations API passkey licensing terms apply.",
    )

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def _resolve_passkey(self, credentials: dict[str, str]) -> str | None:
        return (
            credentials.get("passkey") or self._settings.bazaarvoice_passkey or ""
        ).strip() or None

    async def test_connection(
        self,
        *,
        settings_payload: dict[str, Any],
        credentials: dict[str, str],
        http_client: AsyncHttpCollectionClient,
    ) -> ConnectorHealthResult:
        _ = settings_payload
        passkey = self._resolve_passkey(credentials)
        if not passkey:
            return ConnectorHealthResult(
                lifecycle_state=ConnectorLifecycleState.AUTHENTICATION_REQUIRED,
                healthy=False,
                message="Bazaarvoice Conversations passkey is required.",
            )
        t0 = time.perf_counter()
        try:
            resp = await http_client.get(
                "https://api.bazaarvoice.com/data/reviews.json",
                params={"apiversion": "5.4", "passkey": passkey, "Limit": 1},
            )
        except HttpCollectionError as exc:
            upstream = extract_source_http_status(exc)
            state = (
                ConnectorLifecycleState.AUTHENTICATION_REQUIRED
                if upstream in (401, 403)
                else ConnectorLifecycleState.ERROR
            )
            return ConnectorHealthResult(
                lifecycle_state=state,
                healthy=False,
                http_status=upstream,
                message=redact_secrets(exc.message, [passkey]),
            )
        latency = int((time.perf_counter() - t0) * 1000)
        return ConnectorHealthResult(
            lifecycle_state=ConnectorLifecycleState.ACTIVE,
            healthy=True,
            latency_ms=latency,
            http_status=resp.status_code,
            message="Bazaarvoice Conversations API passkey verified cleanly.",
        )

    async def collect(
        self,
        *,
        organization_id: str,
        country_code: str,
        currency_code: str,
        query: str | None,
        target_url: str | None,
        max_items: int,
        settings_payload: dict[str, Any],
        credentials: dict[str, str],
        http_client: AsyncHttpCollectionClient,
        proxy: ProxyEndpoint | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> ConnectorCollectOutput:
        _ = organization_id, country_code, currency_code, target_url, proxy
        passkey = self._resolve_passkey(credentials)
        if not passkey:
            raise HttpCollectionError("Missing Bazaarvoice passkey", status_code=401)
        params: dict[str, str | int] = {
            "apiversion": "5.4",
            "passkey": passkey,
            "Limit": min(max_items, 50),
        }
        prod_filter = str(settings_payload.get("product_id") or query or "").strip()
        if prod_filter:
            params["Filter"] = f"ProductId:{prod_filter}"
        resp = await http_client.get(
            "https://api.bazaarvoice.com/data/reviews.json",
            params=params,
            cancel_event=cancel_event,
        )
        payload = json.loads(resp.content.decode("utf-8"))
        clean_url = "https://api.bazaarvoice.com/data/reviews.json?apiversion=5.4"
        evidence = RawEvidencePayload(
            source_url=clean_url,
            content=resp.content,
            content_type=resp.content_type,
            http_status=resp.status_code,
            captured_at=resp.fetched_at,
        )
        reviews: list[NormalizedReviewRecord] = []
        for item in list(payload.get("Results") or [])[:max_items]:
            if not isinstance(item, dict):
                continue
            reviews.append(
                NormalizedReviewRecord(
                    external_review_id=str(item.get("Id") or ""),
                    product_external_id=str(item.get("ProductId") or prod_filter or "") or None,
                    product_title=None,
                    rating=_to_decimal(item.get("Rating")),
                    rating_scale_max=_to_decimal(item.get("RatingRange")) or Decimal("5"),
                    review_title=redact_pii(item.get("Title"), max_length=200) or None,
                    review_text=redact_pii(item.get("ReviewText"), max_length=1500) or None,
                    reviewed_at=_parse_iso_dt(item.get("SubmissionTime")),
                    verified_purchase=bool(
                        "VerifiedPurchaser" in (item.get("ContextDataValues") or {})
                    ),
                    source_url=clean_url,
                    text_access_permitted=True,
                    is_aggregate_only=False,
                    consent_metadata={
                        "provider": "bazaarvoice",
                        "is_syndicated": bool(item.get("IsSyndicated")),
                    },
                    provenance_origin=ProvenanceOrigin.PROVIDER_SUPPLIED,
                    raw_payload=item,
                )
            )
        return ConnectorCollectOutput(
            products=[],
            reviews=reviews,
            evidence=[evidence],
            provider_metadata={"reviews_count": len(reviews)},
            provenance_origin=ProvenanceOrigin.PROVIDER_SUPPLIED,
        )
