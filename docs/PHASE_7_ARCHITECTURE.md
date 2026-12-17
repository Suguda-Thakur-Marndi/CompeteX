# CompeteX AI — Phase 7 Architecture
## Competitive Strategy Simulation & What-If Planning

**Revision Head:** `20261217_0009_phase7_preserve_simulation_history.py` (Parent: `20261217_0008`, Chain Head)

---

## 1. Architectural Overview

Phase 7 extends Phases 1–6.1 with a deterministic, tenant-isolated decision-support simulation subsystem without duplicating existing analytics, FX, monitoring, or research modules:

```
Phase 4 Analytics + Phase 5 Changes + Phase 6.1 Frankfurter v2
                        │
                        ▼
      backend/app/simulation/baseline_builder.py
   (Immutable Observed Baseline + Historical FX Provenance)
                        │
                        ▼
        backend/app/simulation/calculations.py
      (7 Scenario Categories · Strict Python Decimal Math)
                        │
          ┌─────────────┼─────────────┐
          ▼             ▼             ▼
   confidence.py  sensitivity.py  comparison.py
   (Multi-Factor   (Bounded ≤25   (Currency-Aligned
    Warnings)       Step Sweeps)   Cross-Run Matrix)
          └─────────────┬─────────────┘
                        ▼
       backend/app/simulation/interpreter.py
     (Bounded LangChain LLM + Deterministic Fallback)
                        │
                        ▼
   backend/app/simulation/export_service.py & service.py
     (PostgreSQL Persistence · JSON / ReportLab PDF)
```

---

## 2. Backend Domain Modules (`backend/app/simulation/`)

- **`schemas.py`:** Pydantic v2 DTOs enforcing typed scenario inputs, assumption provenance, baseline snapshots, Decimal string outputs, FX records, sensitivity sweeps, comparisons, and interpretation objects.
- **`scenario_validator.py`:** Enforces ISO-4217 currency validation, numeric positivity/bounds, contradictory parameter rejection (e.g., simultaneous discount percentage & monetary amount, overlapping feature additions & removals), expression token rejection (`eval`, `__`, `;`, etc.), sensitivity step limits (`max 25`), and the strict allow-list `CUSTOM_OPERATIONS_REGISTRY`.
- **`baseline_builder.py`:** Reuses `build_validated_match_groups`, `classify_freshness`, `CurrencyConversionEngine`, `DetectedChange`, `Product`, and `PriceObservation`. Prioritizes `ProductMatchResult`-validated cohorts and flags fallback category/market groups explicitly in `limitations`.
- **`assumptions.py`:** Records all simulation parameters explicitly separated by `source_type` (`user_input`, `observed_data`, `phase4_analytics`, `phase5_monitoring`, `phase6_strategy`, `fx_provider`), units, currencies, source references, and UTC timestamps.
- **`calculations.py`:** Stateless deterministic calculators across all 7 scenario types returning `SimulationResultMetricOut` with exact `formula_id`, `rounding_policy`, `value_status` (`calculated` | `assumption_based` | `unavailable`), and `evidence_metadata`.
- **`confidence.py`:** Five-factor transparent scoring emitting structured warnings (`Insufficient competitor coverage`, `Stale pricing observations`, `Unverified product equivalence`, `Missing FX conversion`, `User assumptions dominate the result`, `Insufficient review evidence`).
- **`sensitivity.py`:** Bounded single-factor sweeps across `price_change_pct`, `discount_percentage`, `competitor_delta_pct`, `fx_rate_shock_pct`, `shipping_cost_delta`, and `unit_cost_delta`, ranking impact spans in a deterministic driver summary.
- **`comparison.py`:** Validates currency consistency across persisted runs (returning HTTP `422` on currency conflicts rather than mixing currencies silently) and produces aligned comparison tables + cross-market/cross-product comparability warnings.
- **`interpreter.py`:** Wraps `LangChainModelProvider` with strict regex guardrails (`_UNSUPPORTED_SIM_CLAIM_RE`) rejecting fabricated sales/ROI/demand claims and degrading deterministically whenever LLM credentials are absent or errors occur.
- **`export_service.py`:** Exports reproducible JSON payloads and publication-formatted multi-section ReportLab PDF briefs (`_NumberedCanvas` with `Page X of Y`, methodology notice, baseline vs. assumption tables, calculated outcomes, FX provenance, warnings, and evidence table).
- **`engine.py` & `service.py`:** Coordinates `asyncio.wait_for(..., timeout=35.0)` bounded execution, idempotency key deduplication (`uq_sim_runs_scenario_idempotency`), RBAC checks (`WRITE_ROLES`), and tenant membership enforcement via `require_organization_membership`.

---

## 3. PostgreSQL Data Model (`backend/app/models/simulation.py`)

Six tables introduced via `20261217_0008_phase7_simulation_engine.py` and hardened for historical immutability via `20261217_0009_phase7_preserve_simulation_history.py`:

| Table | Purpose | Key Constraints & Indexes |
|---|---|---|
| `simulation_scenarios` | Scenario metadata, status (`active`/`archived`), & archival timestamp | `organization_id` FK (`CASCADE`), `archived_at` (`TIMESTAMPTZ`, indexed `ix_sim_scenarios_archived_at`), indexes on `(organization_id, scenario_type)`, `(organization_id, status)`, `market_id`, `product_id` |
| `simulation_assumptions` | Source-attributed scenario parameters | `UniqueConstraint(scenario_id, assumption_key)`, `Numeric(18, 6)` precision, `(organization_id, scenario_id)` index |
| `simulation_runs` | Immutable execution snapshot | `scenario_id` FK (`RESTRICT` + `passive_deletes=True`), `UniqueConstraint(scenario_id, idempotency_key)`, frozen `baseline_snapshot`, `assumptions_snapshot`, `fx_provenance`, `calculation_version` |
| `simulation_results` | Persisted Decimal metric rows | `simulation_run_id` FK (`CASCADE`), `Numeric(18, 6)` / `Numeric(12, 4)`, `(simulation_run_id, metric_key)` index |
| `simulation_comparisons` | Saved multi-scenario comparison headers | `organization_id` FK (`CASCADE`), `(organization_id, created_at)` index |
| `simulation_comparison_items` | Ordered run links inside a comparison | `simulation_run_id` FK (`RESTRICT`), `UniqueConstraint(comparison_id, simulation_run_id)` |

---

## 4. Observatory Frontend (`frontend/src/`)

Mounted on `/simulations` in [App.tsx](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/frontend/src/App.tsx) and linked in [AppLayout.tsx](file:///c:/Users/sugud/OneDrive/Documents/CompeteX/frontend/src/layouts/AppLayout.tsx):

- **Page:** `pages/SimulationsPage.tsx`
- **Modules (`modules/simulation/`):**
  - `SimulationsModule.tsx`: Live persisted telemetry cards + 4 tabs (`Scenario Builder`, `Results & Sensitivity`, `Comparisons`, `History`).
  - `ScenarioBuilderPanel.tsx`: Supports all 7 scenario types, product/market selectors, target currency selector, historical FX fallback policy (`strict` vs `prior_available`), effective date picker, and attributed assumption rows.
  - `SimulationResultsPanel.tsx`: Displays observed facts vs. attributed assumptions, Decimal metric table with `value_status` badges, collapsible `<FxProvenanceDetails />`, Recharts sensitivity line chart + ranked driver cards, deterministic/AI narrative, and authenticated JSON/PDF downloads.
  - `ScenarioComparisonPanel.tsx`: Multi-run selection, currency alignment enforcement, and side-by-side comparison matrix.
  - `SimulationHistoryPanel.tsx`: Historical run ledger (`sim-v1.0.0`) preserving frozen inputs plus one-click scenario re-run and safe deletion (archiving executed scenarios while keeping runs and comparisons intact, and deleting unused drafts).

---

## 5. Non-Negotiable Analytical Boundaries

- **Conditional Decision Support:** Outputs quantify mathematical consequences of user assumptions relative to verified baselines; they are not demand forecasts, revenue predictions, or automated repricing actions.
- **Zero Code Execution:** Custom scenarios evaluate only registered allow-listed operations in `CUSTOM_OPERATIONS_REGISTRY`.
- **Single FX Authority:** Reuses Phase 6.1 Frankfurter API v2 (`CurrencyConversionEngine`); future rates are never silently applied to past observation dates.
