# CompeteX AI — Phase 7 Simulation Methodology

> **Important Scope Notice:** All CompeteX Phase 7 simulation outputs are **conditional estimates** determined strictly by persisted baseline observations and explicitly stated user assumptions. They do not represent guaranteed business performance, market share, conversion lift, unit demand, or profitability unless explicitly supported by verified empirical inputs.

---

## 1. Epistemic Distinction & Value Classification

Every metric row in `simulation_results` declares an explicit `value_status`:

1. **`calculated`:** Derived purely via deterministic arithmetic over observed historical baseline facts and explicit user pricing targets relative to verified/grouped peers.
2. **`assumption_based`:** Depends on one or more user-supplied assumptions (`user_input` such as `proposed_price`, `unit_cost`, `shipping_cost`, `discount_percentage`, `feature_additions`, or `baseline_daily_units`).
3. **`unavailable`:** Blocked transparently when required empirical inputs or calibrated predictive models do not exist (e.g., unit gross margin without supplied `unit_cost`, campaign conversion lift/revenue without an elasticity model, target market size/CAC).

Missing values are **never** fabricated or silently replaced with guessed defaults.

---

## 2. Supported Scenario Categories & Mathematical Formulas

All monetary arithmetic uses Python `Decimal` rounded under ISO-4217 minor-unit conventions via `round_monetary_amount(..., rounding=ROUND_HALF_UP)` (e.g., `2` decimal places for `USD`/`EUR`, `0` decimal places for `JPY`, `3` decimal places for `KWD`). Percentage metrics and ratios quantize to `0.0001` (`ROUND_HALF_UP_4DP`). Zero division is explicitly guarded.

### A. Pricing Adjustment (`pricing_adjustment`)
Supports `pricing_mode` values: `manual`, `match_peer_median`, `below_peer_median`, `above_peer_median`, `discount_percent`.
- **Price Difference:** `proposed_price - baseline_price`
- **Percentage Price Change:** `((proposed_price - baseline_price) / baseline_price) * 100`
- **Competitor Median Spread (`competitor_median_spread`):** `proposed_price - validated_peer_median`
- **Unit Gross Margin (`unit_gross_margin`):** Computed *only* when user-supplied `unit_cost` exists:
  - `unit_margin = proposed_price - unit_cost`
  - `margin_pct = ((proposed_price - unit_cost) / proposed_price) * 100`
  - Otherwise persisted as `value_status = "unavailable"`.

### B. Discount Campaign (`discount_campaign`)
Supports either exclusive `discount_percentage` `(0, 95]` or `discount_amount` `>= 0` (contradictory simultaneous supply rejected with HTTP `422`), plus bounded `campaign_duration_days` `[1, 365]`.
- **Percentage Discount:** `promotional_price = regular_price * (1 - discount_percentage / 100)`
- **Fixed Monetary Discount:** `promotional_price = max(0, regular_price - discount_amount)`
- **Peer Discount Prevalence:** Counts observed comparable peers currently marked `is_discounted = True`.
- **Assumption-Based Price Concession:** Calculated *only* when user provides constant `baseline_daily_units`: `unit_discount * baseline_daily_units * campaign_duration_days`.
- **Conversion & Revenue Lift:** Explicitly flagged `unavailable` (`unverified_demand_guard_v1`).

### C. Competitor Price Change (`competitor_price_change`)
Supports `price_reduction`, `price_increase`, `discount_introduced`, and `availability_change`.
- Computes `hypothetical_competitor_price - observed_competitor_price` (tagged `assumption_based`) and `your_reference_price - hypothetical_competitor_price` (`relative_price_position_shift`).

### D. Product Feature Change (`product_feature_change`)
Evaluates `feature_additions`, `feature_removals`, and `feature_modifications` against observed baseline specifications and peer cohort keys (rejecting contradictions where an attribute appears in both add and remove lists).
- **Known Attribute Coverage Score:** `len(known_present_keys) / len(cohort_attribute_universe) * 100`
- **Differentiation & Parity Delta:** Counts newly unique specifications and parity gaps closed.
- **Feature Sales Lift:** Explicitly flagged `unavailable` (`unverified_feature_demand_guard_v1`).

### E. Market Entry (`market_entry`)
Evaluates FX-normalized proposed entry price against observed peer pricing range (`peer_min` to `peer_max`) in target country, plus landed contribution (`proposed_price - (unit_cost + shipping_cost + duties_cost + operational_cost_per_unit)`) when cost inputs are provided.
- **Target Market Size, Share & CAC:** Explicitly flagged `unavailable` (`market_demand_guard_v1`).

### F. Positioning Change (`positioning_change`)
Anchors price alignment against observed cohort quartiles (`budget` ≈ cohort `p25`, `mid_range`/`feature_led`/`competitor_matching` ≈ median, `premium` ≈ `p75`) when peer observations exist.

### G. Custom Scenario (`custom_scenario`)
Executes ordered allow-listed operations from `CUSTOM_OPERATIONS_REGISTRY`:
- `price_delta`
- `percentage_adjustment`
- `cost_margin_delta`
- `fx_spread_check`
- `breakeven_price_floor` (`unit_cost + shipping_cost`)

Arbitrary expressions, `eval`, and unregistered operation keys return HTTP `422`.

---

## 3. Historical Currency Conversion Policy

Phase 7 reuses Phase 6.1's `CurrencyConversionEngine` backed by Frankfurter API v2 / configured FX providers:
- Every persisted baseline and peer price observation resolves FX strictly using its own historical `observed_at` date (never overridden by a caller's newer `effective_date`); `effective_date` applies only to user-supplied or hypothetical price inputs lacking an `observed_at` timestamp.
- Under the default **`strict`** policy (`fx_fallback_policy="strict"`), future dates, missing exact historical FX dates, or unavailable conversions return `None` (`unavailable` status in metrics rather than falling back to unconverted native currency amounts), attach `Missing FX conversion` warnings, and **never** silently substitute today's FX rate.
- Under explicit **`prior_available`** policy, the closest prior observation date may be applied with `fallback_applied=True` and explicit `fallback_reason` persisted in `fx_provenance`.

---

## 4. Documented Risk & Confidence Scoring

$$
\text{Confidence} = 0.25 \cdot E_{\text{coverage}} + 0.25 \cdot F_{\text{freshness}} + 0.20 \cdot M_{\text{match}} + 0.15 \cdot X_{\text{fx}} + 0.15 \cdot G_{\text{grounded}}
$$

- **Tiers:** `high` ($\ge 0.78$, valid FX, $\ge 2$ peers), `medium` ($\ge 0.52$), `low` ($\ge 0.30$), `insufficient` ($< 0.30$ or zero baseline + zero assumptions).
- **Automated Warnings Emitted:**
  - `Insufficient competitor coverage`
  - `Stale pricing observations`
  - `Unverified product equivalence`
  - `Missing FX conversion`
  - `User assumptions dominate the result`
  - `Insufficient review evidence`
