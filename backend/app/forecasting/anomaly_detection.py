"""Deterministic statistical pricing, divergence, discount, and quality anomaly detector."""

from __future__ import annotations

import hashlib
import math
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import asc, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.analytics.common import build_validated_match_groups, ensure_utc
from app.analytics.currency_conversion import CurrencyConversionEngine
from app.analytics.fx_provider import BaseExchangeRateProvider
from app.core.config import Settings, get_settings
from app.models.forecasting import AnomalyStatus, AnomalyType, MarketAnomaly
from app.models.monitoring import (
    AlertEvent,
    AlertSeverity,
    AlertStatus,
    ChangeCategory,
    DetectedChange,
    MonitoringConfiguration,
    MonitoringFrequency,
    MonitoringTargetType,
)
from app.models.price_observation import PriceObservation
from app.models.product import DataQualityStatus, Product
from app.notifications.provider import build_email_provider
from app.notifications.service import NotificationDispatcher

_Z_THRESHOLD_DEFAULT = 2.5
_MAD_THRESHOLD_DEFAULT = 3.0
_PCT_JUMP_THRESHOLD_DEFAULT = 20.0
_DIVERGENCE_PCT_THRESHOLD = 25.0


def _median(values: list[float]) -> float:
    s = sorted(values)
    n = len(s)
    mid = n // 2
    if n % 2 == 1:
        return s[mid]
    return (s[mid - 1] + s[mid]) / 2.0


def _mad_score(value: float, reference: list[float]) -> float | None:
    if len(reference) < 3:
        return None
    med = _median(reference)
    abs_devs = [abs(x - med) for x in reference]
    mad = _median(abs_devs)
    if mad <= 1e-9:
        return None
    return 0.6745 * (value - med) / mad


class MarketAnomalyDetector:
    """Statistically detects market anomalies without misclassifying collection errors."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        fx_provider: BaseExchangeRateProvider | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.fx_provider = fx_provider

    async def scan_organization(
        self,
        session: AsyncSession,
        *,
        organization_id: UUID,
        window_days: int = 90,
        pct_threshold: float = _PCT_JUMP_THRESHOLD_DEFAULT,
        z_threshold: float = _Z_THRESHOLD_DEFAULT,
        mad_threshold: float = _MAD_THRESHOLD_DEFAULT,
        emit_alerts: bool = True,
    ) -> list[MarketAnomaly]:
        """Scan observations deterministically and upsert unique deduplicated anomaly rows."""
        now = datetime.now(UTC)
        cutoff = now - timedelta(days=max(1, window_days))

        stmt = (
            select(PriceObservation)
            .options(
                selectinload(PriceObservation.product).selectinload(Product.competitor),
                selectinload(PriceObservation.market),
            )
            .where(
                PriceObservation.organization_id == organization_id,
                PriceObservation.observed_at >= cutoff,
            )
            .order_by(asc(PriceObservation.observed_at), asc(PriceObservation.created_at))
        )
        rows = list((await session.execute(stmt)).scalars().all())
        if not rows:
            return []

        candidates: list[dict[str, Any]] = []
        by_series: dict[tuple[UUID, str], list[PriceObservation]] = defaultdict(list)

        for obs in rows:
            obs_ts = ensure_utc(obs.observed_at) or obs.observed_at
            curr = obs.currency_code.strip().upper()
            product = obs.product
            prod_title = product.title if product else str(obs.product_id)

            # Separate true source/quality errors from market moves cleanly
            if (
                obs.price_amount is None
                or obs.price_amount <= Decimal("0")
                or obs.data_quality_status == DataQualityStatus.INVALID.value
            ):
                dedup_key = f"{AnomalyType.DATA_QUALITY_ANOMALY.value}:{obs.id}"
                candidates.append(
                    {
                        "dedup_key": dedup_key,
                        "product_id": obs.product_id,
                        "competitor_id": product.competitor_id if product else None,
                        "market_id": obs.market_id,
                        "price_observation_id": obs.id,
                        "evidence_id": obs.evidence_id,
                        "anomaly_type": AnomalyType.DATA_QUALITY_ANOMALY.value,
                        "severity": "medium",
                        "currency_code": curr,
                        "observed_price": obs.price_amount or Decimal("0.0000"),
                        "reference_mean": None,
                        "reference_median": None,
                        "z_score": None,
                        "mad_score": None,
                        "pct_change": None,
                        "detection_method": "quality_and_zero_price_guard",
                        "reference_window_days": window_days,
                        "source_url": obs.source_url,
                        "summary": (
                            f"Data quality anomaly on {prod_title}: price={obs.price_amount} "
                            f"{curr} status={obs.data_quality_status}"
                        ),
                        "explanation": (
                            "Observation contains a zero/non-positive price or invalid source "
                            "quality status; separated from market PRICE_DROP signals."
                        ),
                        "metadata_json": {"data_quality_status": obs.data_quality_status},
                        "observed_at": obs_ts,
                    }
                )
                continue

            by_series[(obs.product_id, curr)].append(obs)

        # Evaluate time-series anomalies strictly within identical (product, currency) streams
        for (_pid, curr), series in by_series.items():
            # Deduplicate exact timestamp+price collisions so scraper retries don't alert falsely
            deduped: list[PriceObservation] = []
            seen_sig: set[tuple[datetime, Decimal]] = set()
            for obs in series:
                ts = ensure_utc(obs.observed_at) or obs.observed_at
                sig = (ts, obs.price_amount)
                if sig in seen_sig:
                    continue
                seen_sig.add(sig)
                deduped.append(obs)

            for idx in range(1, len(deduped)):
                cur = deduped[idx]
                prior_window = deduped[max(0, idx - 30) : idx]
                prior_prices = [float(p.price_amount) for p in prior_window]
                cur_val = float(cur.price_amount)
                prev_val = float(deduped[idx - 1].price_amount)

                if prev_val <= 1e-6 or not prior_prices:
                    continue

                ref_mean = sum(prior_prices) / len(prior_prices)
                ref_med = _median(prior_prices)
                pct_vs_prev = ((cur_val - prev_val) / prev_val) * 100.0
                pct_vs_med = (
                    ((cur_val - ref_med) / ref_med) * 100.0 if ref_med > 1e-6 else pct_vs_prev
                )

                z_val: float | None = None
                if len(prior_prices) >= 3:
                    var = sum((x - ref_mean) ** 2 for x in prior_prices) / (len(prior_prices) - 1)
                    std = math.sqrt(var)
                    if std > 1e-6:
                        z_val = (cur_val - ref_mean) / std

                mad_val = _mad_score(cur_val, prior_prices)

                product = cur.product
                prod_title = product.title if product else str(cur.product_id)
                cur_ts = ensure_utc(cur.observed_at) or cur.observed_at

                # Unusual discount check against prior discounts
                if (
                    cur.original_price_amount is not None
                    and cur.original_price_amount > cur.price_amount
                ):
                    disc_pct = float(
                        ((cur.original_price_amount - cur.price_amount) / cur.original_price_amount)
                        * Decimal("100")
                    )
                    prior_discs = [
                        float(
                            ((p.original_price_amount - p.price_amount) / p.original_price_amount)
                            * Decimal("100")
                        )
                        for p in prior_window
                        if p.original_price_amount and p.original_price_amount > p.price_amount
                    ]
                    avg_prior_disc = (sum(prior_discs) / len(prior_discs)) if prior_discs else 0.0
                    if disc_pct >= 25.0 and (disc_pct - avg_prior_disc) >= 15.0:
                        candidates.append(
                            {
                                "dedup_key": f"{AnomalyType.UNUSUAL_DISCOUNT.value}:{cur.id}",
                                "product_id": cur.product_id,
                                "competitor_id": product.competitor_id if product else None,
                                "market_id": cur.market_id,
                                "price_observation_id": cur.id,
                                "evidence_id": cur.evidence_id,
                                "anomaly_type": AnomalyType.UNUSUAL_DISCOUNT.value,
                                "severity": "high" if disc_pct >= 40.0 else "medium",
                                "currency_code": curr,
                                "observed_price": cur.price_amount,
                                "reference_mean": Decimal(str(round(ref_mean, 4))),
                                "reference_median": Decimal(str(round(ref_med, 4))),
                                "z_score": Decimal(str(round(z_val, 4)))
                                if z_val is not None
                                else None,
                                "mad_score": Decimal(str(round(mad_val, 4)))
                                if mad_val is not None
                                else None,
                                "pct_change": Decimal(str(round(-disc_pct, 2))),
                                "detection_method": "discount_baseline_comparison",
                                "reference_window_days": window_days,
                                "source_url": cur.source_url,
                                "summary": (
                                    f"Unusual {disc_pct:.1f}% discount on {prod_title} "
                                    f"(baseline avg {avg_prior_disc:.1f}%)"
                                ),
                                "explanation": (
                                    f"Observed discount of {disc_pct:.1f}% ({cur.price_amount} vs "
                                    f"original {cur.original_price_amount} {curr}) exceeds "
                                    f"historical discount baseline ({avg_prior_disc:.1f}%)."
                                ),
                                "metadata_json": {
                                    "discount_pct": round(disc_pct, 2),
                                    "baseline_avg_discount_pct": round(avg_prior_disc, 2),
                                },
                                "observed_at": cur_ts,
                            }
                        )

                is_spike = pct_vs_prev >= pct_threshold or (
                    abs(pct_vs_med) >= 10.0
                    and (
                        (z_val is not None and z_val >= z_threshold)
                        or (mad_val is not None and mad_val >= mad_threshold)
                    )
                    and cur_val > ref_med
                )
                is_drop = pct_vs_prev <= -pct_threshold or (
                    abs(pct_vs_med) >= 10.0
                    and (
                        (z_val is not None and z_val <= -z_threshold)
                        or (mad_val is not None and mad_val <= -mad_threshold)
                    )
                    and cur_val < ref_med
                )

                if is_spike or is_drop:
                    a_type = (
                        AnomalyType.PRICE_SPIKE.value if is_spike else AnomalyType.PRICE_DROP.value
                    )
                    eff_pct = pct_vs_prev if abs(pct_vs_prev) >= abs(pct_vs_med) else pct_vs_med
                    methods = ["pct_change_threshold"]
                    if z_val is not None and abs(z_val) >= z_threshold:
                        methods.append("rolling_z_score")
                    if mad_val is not None and abs(mad_val) >= mad_threshold:
                        methods.append("robust_mad")

                    sev = (
                        "critical"
                        if abs(eff_pct) >= 40.0
                        else ("high" if abs(eff_pct) >= 25.0 else "medium")
                    )
                    candidates.append(
                        {
                            "dedup_key": f"{a_type}:{cur.id}",
                            "product_id": cur.product_id,
                            "competitor_id": product.competitor_id if product else None,
                            "market_id": cur.market_id,
                            "price_observation_id": cur.id,
                            "evidence_id": cur.evidence_id,
                            "anomaly_type": a_type,
                            "severity": sev,
                            "currency_code": curr,
                            "observed_price": cur.price_amount,
                            "reference_mean": Decimal(str(round(ref_mean, 4))),
                            "reference_median": Decimal(str(round(ref_med, 4))),
                            "z_score": Decimal(str(round(z_val, 4))) if z_val is not None else None,
                            "mad_score": Decimal(str(round(mad_val, 4)))
                            if mad_val is not None
                            else None,
                            "pct_change": Decimal(str(round(eff_pct, 2))),
                            "detection_method": "+".join(methods),
                            "reference_window_days": window_days,
                            "source_url": cur.source_url,
                            "summary": (
                                f"{a_type.replace('_', ' ').title()}: {prod_title} shifted "
                                f"{eff_pct:+.2f}% to {cur.price_amount} {curr}"
                            ),
                            "explanation": (
                                f"Observed price {cur.price_amount} {curr} compared to trailing "
                                f"median {ref_med:.2f} {curr} over {len(prior_prices)} prior "
                                f"observation(s) via {'+'.join(methods)}."
                            ),
                            "metadata_json": {
                                "prior_points_count": len(prior_prices),
                                "pct_vs_previous": round(pct_vs_prev, 2),
                                "pct_vs_median": round(pct_vs_med, 2),
                            },
                            "observed_at": cur_ts,
                        }
                    )

        # Cross-competitor divergence strictly across validated equivalent product matches
        product_to_group = await build_validated_match_groups(
            session, organization_id=organization_id
        )
        grouped_pids: dict[str, list[UUID]] = defaultdict(list)
        for pid, gkey in product_to_group.items():
            grouped_pids[gkey].append(pid)

        latest_by_prod: dict[UUID, PriceObservation] = {}
        for (pid, _curr), s_list in by_series.items():
            if (
                pid not in latest_by_prod
                or s_list[-1].observed_at > latest_by_prod[pid].observed_at
            ):
                latest_by_prod[pid] = s_list[-1]

        fx_engine = (
            CurrencyConversionEngine(fx_provider=self.fx_provider, fallback_policy="strict")
            if self.fx_provider is not None
            else None
        )
        for gkey, pids in grouped_pids.items():
            group_obs = [latest_by_prod[pid] for pid in pids if pid in latest_by_prod]
            if len(group_obs) < 2:
                continue
            target_curr = group_obs[0].currency_code.strip().upper()
            comparable: list[tuple[PriceObservation, Decimal]] = []
            for ob in group_obs:
                c_code = ob.currency_code.strip().upper()
                if c_code == target_curr:
                    comparable.append((ob, ob.price_amount))
                elif fx_engine is not None:
                    ts = ensure_utc(ob.observed_at) or ob.observed_at
                    conv = await fx_engine.convert(
                        amount=ob.price_amount,
                        from_currency=c_code,
                        to_currency=target_curr,
                        observation_date=ts.date(),
                    )
                    if conv.converted_amount is not None:
                        comparable.append((ob, conv.converted_amount))
            if len(comparable) < 2:
                continue
            med_group = _median([float(amt) for _, amt in comparable])
            if med_group <= 1e-6:
                continue
            for ob, amt in comparable:
                div_pct = ((float(amt) - med_group) / med_group) * 100.0
                if abs(div_pct) >= _DIVERGENCE_PCT_THRESHOLD:
                    prod = ob.product
                    obs_ts = ensure_utc(ob.observed_at) or ob.observed_at
                    candidates.append(
                        {
                            "dedup_key": (
                                f"{AnomalyType.COMPETITOR_DIVERGENCE.value}:{gkey}:{ob.id}"
                            ),
                            "product_id": ob.product_id,
                            "competitor_id": prod.competitor_id if prod else None,
                            "market_id": ob.market_id,
                            "price_observation_id": ob.id,
                            "evidence_id": ob.evidence_id,
                            "anomaly_type": AnomalyType.COMPETITOR_DIVERGENCE.value,
                            "severity": "high" if abs(div_pct) >= 40.0 else "medium",
                            "currency_code": target_curr,
                            "observed_price": amt,
                            "reference_mean": Decimal(
                                str(
                                    round(sum(float(x) for _, x in comparable) / len(comparable), 4)
                                )
                            ),
                            "reference_median": Decimal(str(round(med_group, 4))),
                            "z_score": None,
                            "mad_score": None,
                            "pct_change": Decimal(str(round(div_pct, 2))),
                            "detection_method": "validated_match_peer_divergence",
                            "reference_window_days": window_days,
                            "source_url": ob.source_url,
                            "summary": (
                                f"Competitor divergence ({div_pct:+.1f}%) on matched group {gkey}"
                            ),
                            "explanation": (
                                f"Validated match product {prod.title if prod else ob.product_id} "
                                f"is priced {div_pct:+.1f}% vs peer median {med_group:.2f} "
                                f"{target_curr}."
                            ),
                            "metadata_json": {"match_group_key": gkey},
                            "observed_at": obs_ts,
                        }
                    )

        # Idempotent PostgreSQL insert preventing duplicates on repeated scans
        inserted_rows: list[MarketAnomaly] = []
        dispatcher = NotificationDispatcher(email_provider=build_email_provider(self.settings))
        sentinel_cfg: MonitoringConfiguration | None = None

        async def _get_or_create_sentinel() -> MonitoringConfiguration:
            nonlocal sentinel_cfg
            if sentinel_cfg is not None:
                return sentinel_cfg
            existing_cfg = (
                await session.execute(
                    select(MonitoringConfiguration).where(
                        MonitoringConfiguration.organization_id == organization_id,
                        MonitoringConfiguration.name == "Predictive Anomaly Sentinel",
                    )
                )
            ).scalar_one_or_none()
            if existing_cfg is None:
                existing_cfg = MonitoringConfiguration(
                    organization_id=organization_id,
                    name="Predictive Anomaly Sentinel",
                    target_type=MonitoringTargetType.MARKET.value,
                    target_identifiers=[],
                    selected_sources=[],
                    frequency=MonitoringFrequency.MANUAL.value,
                    enabled=False,
                    status="paused",
                    auto_research_enabled=False,
                )
                session.add(existing_cfg)
                await session.flush()
            sentinel_cfg = existing_cfg
            return sentinel_cfg

        for item in candidates:
            stmt_ins = (
                pg_insert(MarketAnomaly)
                .values(organization_id=organization_id, status=AnomalyStatus.OPEN.value, **item)
                .on_conflict_do_nothing(constraint="uq_market_anomalies_org_dedup")
                .returning(MarketAnomaly.id)
            )
            new_id = (await session.execute(stmt_ins)).scalar_one_or_none()
            if new_id is not None:
                row = await session.get(MarketAnomaly, new_id)
                if row is not None:
                    # Emit deduplicated Phase 5 alert for high/critical market price anomalies
                    if emit_alerts and row.severity in {
                        AlertSeverity.HIGH.value,
                        AlertSeverity.CRITICAL.value,
                    }:
                        cfg = await _get_or_create_sentinel()
                        change_fp = hashlib.sha256(
                            f"phase9_anomaly:{organization_id}:{row.dedup_key}".encode()
                        ).hexdigest()
                        change_cat = (
                            ChangeCategory.DATA_QUALITY.value
                            if row.anomaly_type == AnomalyType.DATA_QUALITY_ANOMALY.value
                            else ChangeCategory.PRICING.value
                        )
                        change_stmt = (
                            pg_insert(DetectedChange)
                            .values(
                                organization_id=organization_id,
                                monitoring_config_id=cfg.id,
                                target_id=str(row.product_id or organization_id),
                                target_type=(
                                    MonitoringTargetType.PRODUCT.value
                                    if row.product_id
                                    else MonitoringTargetType.MARKET.value
                                ),
                                product_id=row.product_id,
                                competitor_id=row.competitor_id,
                                market_id=row.market_id,
                                change_category=change_cat,
                                change_type=row.anomaly_type.lower(),
                                severity=row.severity,
                                new_value={
                                    "observed_price": (
                                        str(row.observed_price)
                                        if row.observed_price is not None
                                        else None
                                    ),
                                    "currency": row.currency_code,
                                },
                                absolute_diff=None,
                                percentage_diff=row.pct_change,
                                currency_code=row.currency_code,
                                source_url=row.source_url,
                                observation_timestamp=row.observed_at,
                                detected_at=now,
                                confidence=Decimal("0.900"),
                                verification_status="verified",
                                summary=row.summary,
                                change_fingerprint=change_fp,
                            )
                            .on_conflict_do_nothing(constraint="uq_detected_change_org_fingerprint")
                            .returning(DetectedChange.id)
                        )
                        change_id = (await session.execute(change_stmt)).scalar_one_or_none()
                        if change_id is not None:
                            alert = AlertEvent(
                                organization_id=organization_id,
                                monitoring_config_id=cfg.id,
                                detected_change_id=change_id,
                                alert_group_key=f"phase9_anomaly:{row.dedup_key}"[:160],
                                title=(
                                    f"[Forecast Anomaly] "
                                    f"{row.anomaly_type.replace('_', ' ').title()}"
                                )[:300],
                                summary=row.summary,
                                severity=row.severity,
                                status=AlertStatus.OPEN.value,
                                suppressed_count=0,
                                triggered_at=now,
                            )
                            session.add(alert)
                            await session.flush()
                            row.alert_event_id = alert.id
                            await dispatcher.dispatch_alerts(session, alerts=[alert])
                    inserted_rows.append(row)

        await session.flush()
        return inserted_rows
