"""Deterministic Decimal calculation handlers for all seven Phase 7 scenario types."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from app.analytics.currency_conversion import (
    get_currency_decimal_places,
    round_monetary_amount,
    validate_monetary_amount,
)
from app.models.simulation import SimulationScenarioType, SimulationValueStatus
from app.simulation.evidence import summarize_metric_evidence
from app.simulation.schemas import (
    SimulationAssumptionOut,
    SimulationBaselineOut,
    SimulationResultMetricOut,
)

PCT_QUANT = Decimal("0.0001")
PCT_ROUNDING = "ROUND_HALF_UP_4DP"


def _d(val: Any) -> Decimal | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        dec = val if isinstance(val, Decimal) else Decimal(str(val).strip())
    except Exception:
        return None
    return dec if dec.is_finite() else None


def _fmt_money(val: Decimal, currency: str | None) -> str:
    if currency:
        rounded = round_monetary_amount(val, currency)
        return str(rounded)
    return str(val.quantize(PCT_QUANT, rounding=ROUND_HALF_UP))


def _rounding_label(currency: str | None) -> str:
    if currency:
        dp = get_currency_decimal_places(currency)
        return f"ROUND_HALF_UP_{dp}DP_ISO4217"
    return PCT_ROUNDING


def _pct_change(base: Decimal | None, sim: Decimal | None) -> str | None:
    if base is None or sim is None or base == Decimal("0"):
        return None
    pct = (((sim - base) / base) * Decimal("100")).quantize(PCT_QUANT, rounding=ROUND_HALF_UP)
    return str(pct)


def _metric(
    *,
    key: str,
    label: str,
    category: str,
    baseline: Decimal | None = None,
    simulated: Decimal | None = None,
    diff: Decimal | None = None,
    pct_diff: str | None = None,
    display_value: str | None = None,
    value_status: SimulationValueStatus = SimulationValueStatus.CALCULATED,
    unit: str | None = None,
    currency: str | None = None,
    formula_id: str | None = None,
    rounding_policy: str | None = None,
    methodology: str,
    inputs: dict[str, Any],
    source_urls: list[str],
    baseline_reference: str | None,
    calculated_at: datetime,
    confidence: float | None = None,
    missing_reason: str | None = None,
) -> SimulationResultMetricOut:
    return SimulationResultMetricOut(
        metric_key=key,
        metric_label=label,
        category=category,
        baseline_value=_fmt_money(baseline, currency)
        if (baseline is not None and unit == "currency")
        else (
            str(baseline.quantize(PCT_QUANT, rounding=ROUND_HALF_UP))
            if baseline is not None
            else None
        ),
        simulated_value=_fmt_money(simulated, currency)
        if (simulated is not None and unit == "currency")
        else (
            str(simulated.quantize(PCT_QUANT, rounding=ROUND_HALF_UP))
            if simulated is not None
            else None
        ),
        difference_value=_fmt_money(diff, currency)
        if (diff is not None and unit == "currency")
        else (str(diff.quantize(PCT_QUANT, rounding=ROUND_HALF_UP)) if diff is not None else None),
        percentage_difference=pct_diff,
        display_value=display_value,
        value_status=value_status,
        unit=unit,
        currency=currency,
        formula_id=formula_id,
        rounding_policy=rounding_policy
        or (_rounding_label(currency) if unit == "currency" else PCT_ROUNDING),
        methodology=methodology,
        confidence=confidence,
        evidence_metadata=summarize_metric_evidence(
            inputs=inputs,
            source_urls=source_urls,
            baseline_reference=baseline_reference,
            calculated_at=calculated_at,
            missing_reason=missing_reason,
        ),
        calculated_at=calculated_at,
    )


def _lookup_decimal(
    assumptions: dict[str, SimulationAssumptionOut],
    config: dict[str, Any],
    key: str,
) -> Decimal | None:
    if key in assumptions and assumptions[key].numeric_value is not None:
        return _d(assumptions[key].numeric_value)
    return _d(config.get(key))


def _resolve_baseline_price(
    baseline: SimulationBaselineOut,
    assumptions: dict[str, SimulationAssumptionOut],
    config: dict[str, Any],
) -> tuple[Decimal | None, bool, str | None]:
    obs_target = _d(baseline.observed_price_target_currency)
    if obs_target is not None:
        return obs_target, True, f"product:{baseline.product_id}"
    same_or_native_currency = (
        not baseline.target_currency
        or not baseline.observed_currency
        or baseline.target_currency.upper() == baseline.observed_currency.upper()
    )
    if same_or_native_currency:
        obs_native = _d(baseline.observed_price)
        if obs_native is not None:
            return obs_native, True, f"product:{baseline.product_id}"
    user_base = _lookup_decimal(assumptions, config, "baseline_price") or _lookup_decimal(
        assumptions, config, "regular_price"
    )
    if user_base is not None:
        return user_base, False, "user_assumption:baseline_price"
    return None, False, None


def calculate_scenario_results(
    *,
    scenario_type: SimulationScenarioType,
    config_payload: dict[str, Any],
    baseline: SimulationBaselineOut,
    assumptions: list[SimulationAssumptionOut],
) -> list[SimulationResultMetricOut]:
    """Execute deterministic Decimal calculations cleanly for the scenario category."""
    now = datetime.now(UTC)
    a_map = {a.assumption_key: a for a in assumptions}
    currency = (
        baseline.target_currency or baseline.observed_currency or baseline.market_currency_code
    )
    urls = [e.source_url for e in baseline.evidence_refs if e.source_url]
    base_price, price_is_observed, base_ref = _resolve_baseline_price(
        baseline, a_map, config_payload
    )
    peer_med = _d(baseline.peer_median_price)
    peer_min = _d(baseline.peer_min_price)
    peer_max = _d(baseline.peer_max_price)

    metrics: list[SimulationResultMetricOut] = []

    if scenario_type == SimulationScenarioType.PRICING_ADJUSTMENT:
        mode = str(config_payload.get("pricing_mode", "manual")).strip().lower()
        adj_pct = _lookup_decimal(a_map, config_payload, "adjustment_percent")
        proposed = _lookup_decimal(a_map, config_payload, "proposed_price")
        offset = _lookup_decimal(a_map, config_payload, "offset_amount") or Decimal("0")

        if proposed is None:
            if mode == "match_peer_median" and peer_med is not None:
                proposed = peer_med
            elif mode == "below_peer_median" and peer_med is not None:
                proposed = peer_med - abs(offset)
                if adj_pct is not None and offset == Decimal("0"):
                    proposed = peer_med * (Decimal("1") - abs(adj_pct) / Decimal("100"))
            elif mode == "above_peer_median" and peer_med is not None:
                proposed = peer_med + abs(offset)
                if adj_pct is not None and offset == Decimal("0"):
                    proposed = peer_med * (Decimal("1") + abs(adj_pct) / Decimal("100"))
            elif (
                mode in ("manual", "discount_percent")
                and base_price is not None
                and adj_pct is not None
            ):
                proposed = base_price * (Decimal("1") + adj_pct / Decimal("100"))

        if proposed is None or proposed <= Decimal("0"):
            metrics.append(
                _metric(
                    key="proposed_price",
                    label="Proposed Price Analysis",
                    category="pricing",
                    display_value="Unavailable (missing baseline or peer reference price)",
                    value_status=SimulationValueStatus.UNAVAILABLE,
                    unit="currency",
                    currency=currency,
                    formula_id="pricing_adjustment_target_v1",
                    methodology=(
                        "Requires either proposed_price, baseline_price + adjustment_percent, "
                        "or comparable peer median."
                    ),
                    inputs={"pricing_mode": mode, "peer_median": str(peer_med)},
                    source_urls=urls,
                    baseline_reference=base_ref,
                    calculated_at=now,
                    missing_reason=(
                        "Insufficient baseline or validated peer price data to resolve target."
                    ),
                )
            )
        else:
            diff = (proposed - base_price) if base_price is not None else None
            pct_diff = _pct_change(base_price, proposed)
            status_val = (
                SimulationValueStatus.CALCULATED
                if price_is_observed and "proposed_price" in config_payload
                else SimulationValueStatus.ASSUMPTION_BASED
            )
            metrics.append(
                _metric(
                    key="proposed_price",
                    label="Unit Price Impact",
                    category="pricing",
                    baseline=base_price,
                    simulated=proposed,
                    diff=diff,
                    pct_diff=pct_diff,
                    value_status=status_val,
                    unit="currency",
                    currency=currency,
                    formula_id="price_diff_v1",
                    methodology=(
                        "proposed_price - baseline_price and "
                        "((proposed_price - baseline_price) / baseline_price) * 100 in Decimal."
                    ),
                    inputs={
                        "baseline_price": str(base_price),
                        "proposed_price": str(proposed),
                        "mode": mode,
                    },
                    source_urls=urls,
                    baseline_reference=base_ref,
                    calculated_at=now,
                )
            )

            if peer_med is not None:
                peer_spread = proposed - peer_med
                base_spread = (base_price - peer_med) if base_price is not None else None
                pos_label = (
                    "below_peer_median"
                    if peer_spread < Decimal("0")
                    else ("at_peer_median" if peer_spread == Decimal("0") else "above_peer_median")
                )
                metrics.append(
                    _metric(
                        key="competitor_median_spread",
                        label="Spread vs. Validated Competitor Median",
                        category="positioning",
                        baseline=base_spread,
                        simulated=peer_spread,
                        diff=(peer_spread - base_spread) if base_spread is not None else None,
                        pct_diff=_pct_change(peer_med, proposed),
                        display_value=(
                            f"{pos_label} (median {_fmt_money(peer_med, currency)} "
                            f"{currency or ''})"
                        ).strip(),
                        value_status=SimulationValueStatus.CALCULATED,
                        unit="currency",
                        currency=currency,
                        formula_id="peer_median_spread_v1",
                        methodology=(
                            "proposed_price - validated_peer_median in currency-normalized "
                            "Decimal arithmetic."
                        ),
                        inputs={
                            "peer_median": str(peer_med),
                            "peer_min": str(peer_min),
                            "peer_max": str(peer_max),
                        },
                        source_urls=urls,
                        baseline_reference=f"peers:{baseline.validated_peer_count}",
                        calculated_at=now,
                    )
                )

            unit_cost = _lookup_decimal(a_map, config_payload, "unit_cost")
            if unit_cost is not None:
                sim_margin = proposed - unit_cost
                base_margin = (base_price - unit_cost) if base_price is not None else None
                sim_margin_pct = _pct_change(proposed, proposed - unit_cost)  # margin/price
                # Exact gross margin % = ((price - cost) / price) * 100
                exact_margin_pct = (
                    ((sim_margin / proposed) * Decimal("100")).quantize(
                        PCT_QUANT, rounding=ROUND_HALF_UP
                    )
                    if proposed > Decimal("0")
                    else None
                )
                metrics.append(
                    _metric(
                        key="unit_gross_margin",
                        label="Unit Gross Margin (User-Supplied Cost)",
                        category="margin",
                        baseline=base_margin,
                        simulated=sim_margin,
                        diff=(sim_margin - base_margin) if base_margin is not None else None,
                        pct_diff=str(exact_margin_pct)
                        if exact_margin_pct is not None
                        else sim_margin_pct,
                        value_status=SimulationValueStatus.ASSUMPTION_BASED,
                        unit="currency",
                        currency=currency,
                        formula_id="unit_margin_v1",
                        methodology=(
                            "unit_margin = price - user_unit_cost; "
                            "margin_pct = ((price - cost) / price) * 100."
                        ),
                        inputs={"unit_cost": str(unit_cost), "proposed_price": str(proposed)},
                        source_urls=urls,
                        baseline_reference="user_assumption:unit_cost",
                        calculated_at=now,
                    )
                )
            else:
                metrics.append(
                    _metric(
                        key="unit_gross_margin",
                        label="Unit Gross Margin",
                        category="margin",
                        display_value="Unavailable (unit cost not supplied)",
                        value_status=SimulationValueStatus.UNAVAILABLE,
                        unit="currency",
                        currency=currency,
                        formula_id="unit_margin_v1",
                        methodology="Gross margin requires verified or user-supplied unit_cost.",
                        inputs={"unit_cost": None},
                        source_urls=urls,
                        baseline_reference=base_ref,
                        calculated_at=now,
                        missing_reason="Product cost not provided; margins are never invented.",
                    )
                )

    elif scenario_type == SimulationScenarioType.DISCOUNT_CAMPAIGN:
        disc_pct = _lookup_decimal(a_map, config_payload, "discount_percentage")
        disc_amt = _lookup_decimal(a_map, config_payload, "discount_amount")
        duration = int(config_payload.get("campaign_duration_days", 14))
        daily_units = _lookup_decimal(a_map, config_payload, "baseline_daily_units")

        if base_price is None or base_price <= Decimal("0"):
            metrics.append(
                _metric(
                    key="promotional_price",
                    label="Promotional Price",
                    category="pricing",
                    display_value="Unavailable (missing regular/baseline price)",
                    value_status=SimulationValueStatus.UNAVAILABLE,
                    unit="currency",
                    currency=currency,
                    formula_id="discount_price_pct_v1",
                    methodology=(
                        "Requires regular or observed baseline price to compute "
                        "discounted offer price."
                    ),
                    inputs={"discount_percentage": str(disc_pct), "discount_amount": str(disc_amt)},
                    source_urls=urls,
                    baseline_reference=base_ref,
                    calculated_at=now,
                    missing_reason="No baseline or regular price was observed or provided.",
                )
            )
        else:
            if disc_pct is not None:
                promo_price = base_price * (Decimal("1") - disc_pct / Decimal("100"))
                exact_disc_amt = base_price - promo_price
                eff_pct = disc_pct
                formula_used = "discount_price_pct_v1"
            else:
                assert disc_amt is not None
                promo_price = max(Decimal("0"), base_price - disc_amt)
                exact_disc_amt = base_price - promo_price
                eff_pct = ((exact_disc_amt / base_price) * Decimal("100")).quantize(
                    PCT_QUANT, rounding=ROUND_HALF_UP
                )
                formula_used = "discount_price_fixed_amt_v1"

            metrics.append(
                _metric(
                    key="promotional_price",
                    label=f"Promotional Price ({duration}-Day Campaign)",
                    category="pricing",
                    baseline=base_price,
                    simulated=promo_price,
                    diff=promo_price - base_price,
                    pct_diff=f"-{eff_pct.quantize(PCT_QUANT, rounding=ROUND_HALF_UP)}"
                    if exact_disc_amt >= Decimal("0")
                    else _pct_change(base_price, promo_price),
                    value_status=(
                        SimulationValueStatus.CALCULATED
                        if price_is_observed
                        else SimulationValueStatus.ASSUMPTION_BASED
                    ),
                    unit="currency",
                    currency=currency,
                    formula_id=formula_used,
                    methodology=(
                        "promotional_price = regular_price * (1 - discount_pct / 100) in Decimal."
                    ),
                    inputs={
                        "regular_price": str(base_price),
                        "effective_discount_pct": str(eff_pct),
                        "campaign_duration_days": duration,
                    },
                    source_urls=urls,
                    baseline_reference=base_ref,
                    calculated_at=now,
                )
            )

            # Peer discounted count comparison
            discounted_peers = [p for p in baseline.peer_products if p.get("is_discounted")]
            metrics.append(
                _metric(
                    key="peer_discount_prevalence",
                    label="Observed Peers Currently Discounting",
                    category="competitor",
                    simulated=Decimal(len(discounted_peers)),
                    display_value=(
                        f"{len(discounted_peers)}/{len(baseline.peer_products)} "
                        "observed peers show active discounts"
                    ),
                    value_status=SimulationValueStatus.CALCULATED,
                    unit="count",
                    formula_id="peer_discount_prevalence_v1",
                    methodology=(
                        "Counts observed comparable competitor products with is_discounted=True."
                    ),
                    inputs={
                        "total_peers": len(baseline.peer_products),
                        "discounted_peers": len(discounted_peers),
                    },
                    source_urls=urls,
                    baseline_reference=f"peers:{len(baseline.peer_products)}",
                    calculated_at=now,
                )
            )

            if daily_units is not None:
                total_concession = exact_disc_amt * daily_units * Decimal(duration)
                metrics.append(
                    _metric(
                        key="campaign_price_concession",
                        label="Assumption-Based Promotional Concession",
                        category="margin",
                        simulated=total_concession,
                        value_status=SimulationValueStatus.ASSUMPTION_BASED,
                        unit="currency",
                        currency=currency,
                        formula_id="promo_concession_v1",
                        methodology=(
                            "unit_discount * user_baseline_daily_units * duration_days "
                            "(strictly assumption-based constant volume)."
                        ),
                        inputs={
                            "unit_discount": str(exact_disc_amt),
                            "baseline_daily_units": str(daily_units),
                            "duration_days": duration,
                        },
                        source_urls=urls,
                        baseline_reference="user_assumption:baseline_daily_units",
                        calculated_at=now,
                    )
                )

            metrics.append(
                _metric(
                    key="projected_conversion_and_revenue",
                    label="Campaign Conversion Lift & Revenue",
                    category="unavailable",
                    display_value="Unavailable (no validated demand/elasticity model)",
                    value_status=SimulationValueStatus.UNAVAILABLE,
                    unit="currency",
                    currency=currency,
                    formula_id="unverified_demand_guard_v1",
                    methodology=(
                        "CompeteX blocks fabricated conversion or revenue forecasts without "
                        "a calibrated historical elasticity model."
                    ),
                    inputs={"duration_days": duration},
                    source_urls=urls,
                    baseline_reference=base_ref,
                    calculated_at=now,
                    missing_reason=(
                        "No calibrated conversion or demand elasticity model exists for this org."
                    ),
                )
            )

    elif scenario_type == SimulationScenarioType.COMPETITOR_PRICE_CHANGE:
        chg_type = (
            str(config_payload.get("competitor_change_type", "price_reduction")).strip().lower()
        )
        comp_obs_price = (
            _d(
                baseline.peer_products[0].get("converted_price")
                or baseline.peer_products[0].get("observed_price")
            )
            if baseline.peer_products
            else peer_med
        )
        comp_new_price = _lookup_decimal(a_map, config_payload, "competitor_proposed_price")
        comp_delta_pct = _lookup_decimal(
            a_map, config_payload, "competitor_delta_percent"
        ) or _lookup_decimal(a_map, config_payload, "competitor_discount_percent")
        if comp_new_price is None and comp_obs_price is not None and comp_delta_pct is not None:
            factor = (
                (Decimal("1") - abs(comp_delta_pct) / Decimal("100"))
                if chg_type in ("price_reduction", "discount_introduced")
                else (Decimal("1") + comp_delta_pct / Decimal("100"))
            )
            comp_new_price = comp_obs_price * factor

        if chg_type == "availability_change":
            new_avail = str(config_payload.get("competitor_availability", "out_of_stock"))
            old_avail = (
                str(baseline.peer_products[0].get("availability", "unknown"))
                if baseline.peer_products
                else "unknown"
            )
            metrics.append(
                _metric(
                    key="competitor_availability_shift",
                    label="Hypothetical Competitor Availability Shift",
                    category="competitor",
                    display_value=f"Observed: {old_avail} -> Hypothetical: {new_avail}",
                    value_status=SimulationValueStatus.ASSUMPTION_BASED,
                    unit="state",
                    formula_id="competitor_availability_shift_v1",
                    methodology=(
                        "Compares latest observed competitor stock status against hypothetical "
                        "availability assumption."
                    ),
                    inputs={
                        "observed_availability": old_avail,
                        "hypothetical_availability": new_avail,
                    },
                    source_urls=urls,
                    baseline_reference="peer_observation",
                    calculated_at=now,
                )
            )
        elif comp_new_price is not None:
            comp_diff = (comp_new_price - comp_obs_price) if comp_obs_price is not None else None
            metrics.append(
                _metric(
                    key="hypothetical_competitor_price",
                    label="Competitor Price Shift (Observed vs. Hypothetical)",
                    category="competitor",
                    baseline=comp_obs_price,
                    simulated=comp_new_price,
                    diff=comp_diff,
                    pct_diff=_pct_change(comp_obs_price, comp_new_price),
                    value_status=SimulationValueStatus.ASSUMPTION_BASED,
                    unit="currency",
                    currency=currency,
                    formula_id="competitor_price_shift_v1",
                    methodology=(
                        "hypothetical_competitor_price - observed_competitor_price "
                        "(clearly separated as user assumption)."
                    ),
                    inputs={
                        "observed_competitor_price": str(comp_obs_price),
                        "hypothetical_competitor_price": str(comp_new_price),
                    },
                    source_urls=urls,
                    baseline_reference="peer_observation",
                    calculated_at=now,
                )
            )
            if base_price is not None:
                old_gap = (base_price - comp_obs_price) if comp_obs_price is not None else None
                new_gap = base_price - comp_new_price
                posture = (
                    "more_expensive_than_competitor"
                    if new_gap > Decimal("0")
                    else (
                        "parity_with_competitor"
                        if new_gap == Decimal("0")
                        else "cheaper_than_competitor"
                    )
                )
                metrics.append(
                    _metric(
                        key="relative_price_position_shift",
                        label="Your Relative Price Advantage / Gap",
                        category="positioning",
                        baseline=old_gap,
                        simulated=new_gap,
                        diff=(new_gap - old_gap) if old_gap is not None else None,
                        pct_diff=_pct_change(comp_new_price, base_price),
                        display_value=posture,
                        value_status=SimulationValueStatus.CALCULATED,
                        unit="currency",
                        currency=currency,
                        formula_id="relative_competitor_spread_v1",
                        methodology="your_reference_price - hypothetical_competitor_price.",
                        inputs={
                            "your_reference_price": str(base_price),
                            "hypothetical_competitor_price": str(comp_new_price),
                        },
                        source_urls=urls,
                        baseline_reference=base_ref,
                        calculated_at=now,
                    )
                )
        else:
            metrics.append(
                _metric(
                    key="hypothetical_competitor_price",
                    label="Competitor Price Shift",
                    category="competitor",
                    display_value=(
                        "Unavailable (missing observed competitor price or target price)"
                    ),
                    value_status=SimulationValueStatus.UNAVAILABLE,
                    unit="currency",
                    currency=currency,
                    formula_id="competitor_price_shift_v1",
                    methodology=(
                        "Requires observed competitor baseline or explicit "
                        "competitor_proposed_price."
                    ),
                    inputs={"change_type": chg_type},
                    source_urls=urls,
                    baseline_reference="peer_observation",
                    calculated_at=now,
                    missing_reason=(
                        "No comparable competitor price observed and only a delta % was given."
                    ),
                )
            )

    elif scenario_type == SimulationScenarioType.PRODUCT_FEATURE_CHANGE:
        adds = [
            str(x).strip()
            for x in (config_payload.get("feature_additions") or [])
            if str(x).strip()
        ]
        rems = [
            str(x).strip() for x in (config_payload.get("feature_removals") or []) if str(x).strip()
        ]
        mods = {
            str(k).strip(): str(v)
            for k, v in (config_payload.get("feature_modifications") or {}).items()
        }

        base_keys = {k.strip().lower() for k in baseline.observed_features}
        peer_keys: set[str] = set()
        for p in baseline.peer_products:
            specs = p.get("specifications") or {}
            if isinstance(specs, dict):
                peer_keys.update(str(k).strip().lower() for k in specs)

        sim_keys = (base_keys | {a.lower() for a in adds} | {k.lower() for k in mods}) - {
            r.lower() for r in rems
        }
        universe = base_keys | peer_keys | sim_keys
        base_cov = (
            (Decimal(len(base_keys)) / Decimal(len(universe)) * Decimal("100"))
            if universe
            else Decimal("0")
        )
        sim_cov = (
            (Decimal(len(sim_keys)) / Decimal(len(universe)) * Decimal("100"))
            if universe
            else Decimal("0")
        )
        unique_gain = len(sim_keys - peer_keys) - len(base_keys - peer_keys)
        parity_closed = len((sim_keys & peer_keys) - (base_keys & peer_keys))

        metrics.append(
            _metric(
                key="feature_coverage_ratio",
                label="Known Attribute Coverage Score",
                category="feature",
                baseline=base_cov,
                simulated=sim_cov,
                diff=sim_cov - base_cov,
                pct_diff=_pct_change(base_cov, sim_cov) if base_cov > Decimal("0") else None,
                value_status=SimulationValueStatus.ASSUMPTION_BASED,
                unit="percent",
                formula_id="feature_coverage_ratio_v1",
                methodology=(
                    "Percentage of observed + simulated product spec keys present relative "
                    "to combined cohort attribute set."
                ),
                inputs={
                    "additions": adds,
                    "removals": rems,
                    "modifications": mods,
                    "known_peer_attrs": len(peer_keys),
                },
                source_urls=urls,
                baseline_reference=base_ref,
                calculated_at=now,
            )
        )
        metrics.append(
            _metric(
                key="differentiation_delta",
                label="Net Unique Feature Differentiation & Parity Closure",
                category="feature",
                baseline=Decimal(len(base_keys - peer_keys)),
                simulated=Decimal(len(sim_keys - peer_keys)),
                diff=Decimal(unique_gain),
                display_value=(
                    f"+{parity_closed} parity gap(s) closed; net unique delta: {unique_gain:+d}"
                ),
                value_status=SimulationValueStatus.ASSUMPTION_BASED,
                unit="count",
                formula_id="feature_differentiation_v1",
                methodology=(
                    "Counts distinct simulated features absent from observed peer "
                    "specification dicts."
                ),
                inputs={"unique_gain": unique_gain, "parity_closed": parity_closed},
                source_urls=urls,
                baseline_reference=base_ref,
                calculated_at=now,
            )
        )
        metrics.append(
            _metric(
                key="projected_feature_sales_lift",
                label="Feature Sales Impact",
                category="unavailable",
                display_value="Unavailable (feature changes do not prove demand lift)",
                value_status=SimulationValueStatus.UNAVAILABLE,
                unit="percent",
                formula_id="unverified_feature_demand_guard_v1",
                methodology=(
                    "CompeteX distinguishes attribute parity/differentiation from unproven "
                    "conversion or sales claims."
                ),
                inputs={"additions": adds},
                source_urls=urls,
                baseline_reference=base_ref,
                calculated_at=now,
                missing_reason=(
                    "No controlled empirical conversion or willingness-to-pay dataset exists."
                ),
            )
        )

    elif scenario_type == SimulationScenarioType.MARKET_ENTRY:
        proposed = _lookup_decimal(a_map, config_payload, "proposed_price") or base_price
        ship_cost = _lookup_decimal(a_map, config_payload, "shipping_cost") or Decimal("0")
        duty_cost = _lookup_decimal(a_map, config_payload, "duties_cost") or Decimal("0")
        op_cost = _lookup_decimal(a_map, config_payload, "operational_cost_per_unit") or Decimal(
            "0"
        )
        unit_cost = _lookup_decimal(a_map, config_payload, "unit_cost")
        target_country = str(
            config_payload.get("target_country_code")
            or baseline.market_country_code
            or "UNSPECIFIED"
        ).upper()

        if proposed is not None:
            metrics.append(
                _metric(
                    key="target_market_entry_price",
                    label=f"Proposed Entry Price ({target_country})",
                    category="market_entry",
                    baseline=peer_med,
                    simulated=proposed,
                    diff=(proposed - peer_med) if peer_med is not None else None,
                    pct_diff=_pct_change(peer_med, proposed),
                    display_value=(
                        f"Range in {target_country}: "
                        f"{_fmt_money(peer_min, currency)}–{_fmt_money(peer_max, currency)} "
                        f"{currency or ''}"
                        if peer_min is not None and peer_max is not None
                        else f"No observed peer prices in {target_country}"
                    ),
                    value_status=SimulationValueStatus.ASSUMPTION_BASED,
                    unit="currency",
                    currency=currency,
                    formula_id="market_entry_price_spread_v1",
                    methodology=(
                        "Compares FX-normalized proposed entry price against observed "
                        "target-market peer min/median/max."
                    ),
                    inputs={
                        "target_country": target_country,
                        "peer_count": baseline.validated_peer_count,
                    },
                    source_urls=urls,
                    baseline_reference=f"market:{target_country}",
                    calculated_at=now,
                )
            )
        if (
            unit_cost is not None
            or ship_cost > Decimal("0")
            or duty_cost > Decimal("0")
            or op_cost > Decimal("0")
        ):
            landed = (unit_cost or Decimal("0")) + ship_cost + duty_cost + op_cost
            contribution = (proposed - landed) if proposed is not None else None
            metrics.append(
                _metric(
                    key="estimated_landed_cost_margin",
                    label="User-Assumed Landed Cost & Unit Contribution",
                    category="margin",
                    baseline=landed,
                    simulated=contribution,
                    pct_diff=_pct_change(proposed, contribution)
                    if (proposed and proposed > Decimal("0") and contribution is not None)
                    else None,
                    value_status=SimulationValueStatus.ASSUMPTION_BASED,
                    unit="currency",
                    currency=currency,
                    formula_id="market_entry_landed_cost_v1",
                    methodology=(
                        "landed_cost = unit_cost + shipping_cost + duties + ops_cost; "
                        "contribution = proposed_price - landed_cost."
                    ),
                    inputs={
                        "unit_cost": str(unit_cost),
                        "shipping": str(ship_cost),
                        "duties": str(duty_cost),
                        "ops": str(op_cost),
                    },
                    source_urls=urls,
                    baseline_reference="user_assumptions:landed_costs",
                    calculated_at=now,
                )
            )
        metrics.append(
            _metric(
                key="target_market_size_and_cac",
                label="Target Market Size, Share & CAC",
                category="unavailable",
                display_value="Unavailable (CompeteX never fabricates market demand or CAC)",
                value_status=SimulationValueStatus.UNAVAILABLE,
                unit="currency",
                currency=currency,
                formula_id="market_demand_guard_v1",
                methodology=(
                    "Catalog observations measure supply-side pricing/availability only; "
                    "demand, revenue, and CAC require external market telemetry."
                ),
                inputs={"target_country": target_country},
                source_urls=urls,
                baseline_reference=f"market:{target_country}",
                calculated_at=now,
                missing_reason=(
                    "Target market size, share, demand, and acquisition cost are unavailable."
                ),
            )
        )

    elif scenario_type == SimulationScenarioType.POSITIONING_CHANGE:
        tier = str(config_payload.get("positioning_tier", "mid_range")).strip().lower()
        proposed = _lookup_decimal(a_map, config_payload, "proposed_price") or base_price
        peer_vals = sorted(
            [
                d
                for d in (
                    _d(p.get("converted_price") or p.get("observed_price"))
                    for p in baseline.peer_products
                )
                if d is not None
            ]
        )
        tier_anchor: Decimal | None = None
        if peer_vals:
            if tier == "budget":
                tier_anchor = peer_vals[max(0, len(peer_vals) // 4 - 1)]
            elif tier in ("mid_range", "competitor_matching", "feature_led"):
                tier_anchor = peer_med
            elif tier == "premium":
                tier_anchor = peer_vals[min(len(peer_vals) - 1, (3 * len(peer_vals)) // 4)]

        if proposed is not None and tier_anchor is not None:
            metrics.append(
                _metric(
                    key="positioning_tier_price_gap",
                    label=f"Price Alignment vs. {tier.replace('_', ' ').title()} Cohort Benchmark",
                    category="positioning",
                    baseline=tier_anchor,
                    simulated=proposed,
                    diff=proposed - tier_anchor,
                    pct_diff=_pct_change(tier_anchor, proposed),
                    value_status=SimulationValueStatus.CALCULATED
                    if price_is_observed
                    else SimulationValueStatus.ASSUMPTION_BASED,
                    unit="currency",
                    currency=currency,
                    formula_id=f"positioning_{tier}_v1",
                    methodology=(
                        "Compares proposed/observed price against observed peer cohort "
                        "percentile anchor (p25/median/p75)."
                    ),
                    inputs={
                        "tier": tier,
                        "tier_anchor": str(tier_anchor),
                        "peer_count": len(peer_vals),
                    },
                    source_urls=urls,
                    baseline_reference=f"peers:{len(peer_vals)}",
                    calculated_at=now,
                )
            )
        else:
            metrics.append(
                _metric(
                    key="positioning_tier_price_gap",
                    label=f"{tier.replace('_', ' ').title()} Cohort Benchmark",
                    category="positioning",
                    display_value="Unavailable (insufficient peer pricing cohort)",
                    value_status=SimulationValueStatus.UNAVAILABLE,
                    unit="currency",
                    currency=currency,
                    formula_id=f"positioning_{tier}_v1",
                    methodology=(
                        "Requires comparable competitor observations to anchor percentile "
                        "positioning bands."
                    ),
                    inputs={"tier": tier, "peer_count": len(peer_vals)},
                    source_urls=urls,
                    baseline_reference=base_ref,
                    calculated_at=now,
                    missing_reason=(
                        "Insufficient peer prices observed to compute percentile anchors."
                    ),
                )
            )

    elif scenario_type == SimulationScenarioType.CUSTOM_SCENARIO:
        operations = config_payload.get("operations") or []
        for idx, op in enumerate(operations):
            op_key = str(op.get("operation_key", "")).strip()
            inputs_dict = op.get("inputs") if isinstance(op.get("inputs"), dict) else {}
            if op_key == "price_delta":
                b_val = _d(inputs_dict.get("baseline_price")) or base_price
                p_val = _d(inputs_dict.get("proposed_price")) or _lookup_decimal(
                    a_map, config_payload, "proposed_price"
                )
                if b_val is not None and p_val is not None:
                    metrics.append(
                        _metric(
                            key=f"custom_{idx}_price_delta",
                            label=str(op.get("label") or "Custom Price Delta"),
                            category="custom",
                            baseline=b_val,
                            simulated=p_val,
                            diff=p_val - b_val,
                            pct_diff=_pct_change(b_val, p_val),
                            value_status=SimulationValueStatus.ASSUMPTION_BASED,
                            unit="currency",
                            currency=currency,
                            formula_id="custom:price_delta_v1",
                            methodology="Registered safe op: proposed_price - baseline_price.",
                            inputs=inputs_dict,
                            source_urls=urls,
                            baseline_reference=base_ref,
                            calculated_at=now,
                        )
                    )
            elif op_key == "percentage_adjustment":
                b_val = _d(inputs_dict.get("baseline_price")) or base_price
                pct = _d(inputs_dict.get("percentage"))
                if b_val is not None and pct is not None:
                    sim_v = b_val * (Decimal("1") + pct / Decimal("100"))
                    metrics.append(
                        _metric(
                            key=f"custom_{idx}_pct_adj",
                            label=str(op.get("label") or "Custom Percentage Adjustment"),
                            category="custom",
                            baseline=b_val,
                            simulated=sim_v,
                            diff=sim_v - b_val,
                            pct_diff=str(pct.quantize(PCT_QUANT, rounding=ROUND_HALF_UP)),
                            value_status=SimulationValueStatus.ASSUMPTION_BASED,
                            unit="currency",
                            currency=currency,
                            formula_id="custom:percentage_adjustment_v1",
                            methodology=(
                                "Registered safe op: baseline_price * (1 + percentage / 100)."
                            ),
                            inputs=inputs_dict,
                            source_urls=urls,
                            baseline_reference=base_ref,
                            calculated_at=now,
                        )
                    )
            elif op_key == "cost_margin_delta":
                p_val = (
                    _d(inputs_dict.get("price"))
                    or _lookup_decimal(a_map, config_payload, "proposed_price")
                    or base_price
                )
                c_val = _d(inputs_dict.get("unit_cost")) or _lookup_decimal(
                    a_map, config_payload, "unit_cost"
                )
                if p_val is not None and c_val is not None and p_val > Decimal("0"):
                    margin = p_val - c_val
                    margin_pct = ((margin / p_val) * Decimal("100")).quantize(
                        PCT_QUANT, rounding=ROUND_HALF_UP
                    )
                    metrics.append(
                        _metric(
                            key=f"custom_{idx}_margin",
                            label=str(op.get("label") or "Custom Unit Margin"),
                            category="margin",
                            baseline=c_val,
                            simulated=margin,
                            pct_diff=str(margin_pct),
                            value_status=SimulationValueStatus.ASSUMPTION_BASED,
                            unit="currency",
                            currency=currency,
                            formula_id="custom:cost_margin_delta_v1",
                            methodology="Registered safe op: price - unit_cost.",
                            inputs=inputs_dict,
                            source_urls=urls,
                            baseline_reference="user_assumption",
                            calculated_at=now,
                        )
                    )
            elif op_key == "fx_spread_check":
                p_val = _d(inputs_dict.get("proposed_price")) or base_price
                if p_val is not None and peer_med is not None:
                    metrics.append(
                        _metric(
                            key=f"custom_{idx}_fx_spread",
                            label=str(op.get("label") or "Custom FX-Normalized Peer Spread"),
                            category="positioning",
                            baseline=peer_med,
                            simulated=p_val,
                            diff=p_val - peer_med,
                            pct_diff=_pct_change(peer_med, p_val),
                            value_status=SimulationValueStatus.CALCULATED,
                            unit="currency",
                            currency=currency,
                            formula_id="custom:fx_spread_check_v1",
                            methodology=(
                                "Registered safe op: proposed_price - fx_normalized_peer_median."
                            ),
                            inputs=inputs_dict,
                            source_urls=urls,
                            baseline_reference=f"peers:{baseline.validated_peer_count}",
                            calculated_at=now,
                        )
                    )
            elif op_key == "breakeven_price_floor":
                u_cost = validate_monetary_amount(
                    inputs_dict.get("unit_cost", "0"), allow_zero=True
                )
                s_cost = validate_monetary_amount(
                    inputs_dict.get("shipping_cost", "0"), allow_zero=True
                )
                floor = u_cost + s_cost
                metrics.append(
                    _metric(
                        key=f"custom_{idx}_breakeven_floor",
                        label=str(op.get("label") or "Minimum Unit Cost Floor"),
                        category="margin",
                        baseline=base_price,
                        simulated=floor,
                        diff=(base_price - floor) if base_price is not None else None,
                        value_status=SimulationValueStatus.ASSUMPTION_BASED,
                        unit="currency",
                        currency=currency,
                        formula_id="custom:breakeven_price_floor_v1",
                        methodology="Registered safe op: unit_cost + shipping_cost.",
                        inputs=inputs_dict,
                        source_urls=urls,
                        baseline_reference="user_assumption",
                        calculated_at=now,
                    )
                )

    return metrics
