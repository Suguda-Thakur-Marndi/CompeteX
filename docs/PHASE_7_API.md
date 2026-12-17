# CompeteX AI — Phase 7 Simulation REST API Reference

Base Prefix: **`/api/v1/simulations`**

All endpoints require Bearer JWT authentication (`Authorization: Bearer <token>`). Tenant isolation is enforced on every read and write via `require_organization_membership`. Write endpoints (`POST`, `PATCH`, `DELETE`) require `owner`, `admin`, or `member` role (`VIEWER` receives `403`).

---

## 1. Scenario Management

### `POST /api/v1/simulations/scenarios`
Creates and validates a what-if strategy scenario and its initial attributed assumptions.
- **Status:** `201 Created` (`422` on invalid currency, range, contradiction, or disallowed custom op; `404` if `product_id` is absent from organization).
- **Request Body:**
  ```json
  {
    "organization_id": "uuid-optional-uses-default-org",
    "name": "Q1 10% Price Cut vs Peers",
    "description": "Compare matching cohort median",
    "scenario_type": "pricing_adjustment",
    "market_id": "uuid-optional",
    "product_id": "uuid-optional",
    "target_currency": "USD",
    "config_payload": {
      "pricing_mode": "manual",
      "proposed_price": "44.00",
      "unit_cost": "22.00"
    },
    "assumptions": [
      {
        "assumption_key": "supplier_cost_floor",
        "assumption_value": "22.00",
        "unit": "currency",
        "currency": "USD",
        "source_type": "user_input"
      }
    ]
  }
  ```

### `GET /api/v1/simulations/scenarios`
Lists saved organization scenarios (`scenario_type`, `status`, `include_archived=false`, `limit`, `offset` pagination). Archived scenarios are omitted unless `include_archived=true`.

### `GET /api/v1/simulations/scenarios/{scenario_id}`
Retrieves full scenario details, attributed assumptions, and latest run metadata (`404` if absent or cross-tenant).

### `PATCH /api/v1/simulations/scenarios/{scenario_id}`
Updates scenario configuration or assumptions. **Preserves all prior historical `simulation_runs` snapshots verbatim** to guarantee reproducibility. Returns `409 Conflict` (`SIMULATION_SCENARIO_ARCHIVED`) if the scenario has already been archived.

### `DELETE /api/v1/simulations/scenarios/{scenario_id}`
Returns `204 No Content`. Unused scenarios with zero execution runs are hard-deleted; executed scenarios with persisted `simulation_runs` are safely soft-archived (`status="archived"`, `archived_at=UTC now`) with database-enforced `ON DELETE RESTRICT` FKs so historical runs, results, comparisons, and export provenance remain permanently intact.

---

## 2. Deterministic Simulation Execution

### `POST /api/v1/simulations/scenarios/{scenario_id}/run`
Executes deterministic baseline resolution, Decimal calculations, confidence scoring, FX provenance capture, and bounded AI/deterministic interpretation. Returns `409 Conflict` (`SIMULATION_SCENARIO_ARCHIVED`) if the scenario is archived.
- **Status:** `201 Created`
- **Idempotency:** Passing `"idempotency_key"` returns the existing persisted run cleanly if already executed for that scenario.
- **Request Body:**
  ```json
  {
    "organization_id": "uuid-optional",
    "target_currency": "EUR",
    "effective_date": "2026-12-17",
    "fx_fallback_policy": "strict",
    "include_ai_interpretation": true,
    "idempotency_key": "run-key-001"
  }
  ```

### `GET /api/v1/simulations/runs`
Lists historical execution runs (`scenario_id`, `limit`, `offset` filters).

### `GET /api/v1/simulations/runs/{run_id}`
Retrieves complete persisted run record including `baseline_snapshot`, `assumptions_snapshot`, `results`, `fx_provenance`, `confidence_breakdown`, `warnings`, and `ai_interpretation`.

### `GET /api/v1/simulations/runs/{run_id}/results`
Returns `list[SimulationResultMetricOut]` for a specific run.

---

## 3. Sensitivity Analysis

### `POST /api/v1/simulations/runs/{run_id}/sensitivity`
Evaluates bounded deterministic sweeps (1–3 variables, max 25 steps per variable) against a completed run without altering persisted run records.
- **Allowed `parameter_key` values:** `price_change_pct`, `discount_percentage`, `competitor_delta_pct`, `fx_rate_shock_pct`, `shipping_cost_delta`, `unit_cost_delta`.
- **Returns:** `SensitivityAnalysisOut` containing deterministic sweep `points`, `ranked_drivers` (impact spans), methodology, and non-demand disclaimer.

---

## 4. Scenario Comparisons

### `POST /api/v1/simulations/comparisons`
Persists a side-by-side comparison across 2–8 completed simulation runs (`run_ids`).
- Enforces single-currency consistency (`422 COMPARISON_CURRENCY_MISMATCH` if runs use differing currencies).
- Emits comparability warnings if scenarios span distinct products or markets.

### `GET /api/v1/simulations/comparisons` & `GET /api/v1/simulations/comparisons/{comparison_id}`
Lists and retrieves saved comparison matrices.

---

## 5. Exports

### `GET /api/v1/simulations/runs/{run_id}/export?format=json|pdf`
- **`format=json`:** Downloads canonical reproducible JSON (`application/json`, `Content-Disposition: attachment; filename="competex-simulation-{prefix}.json"`).
- **`format=pdf`:** Downloads formatted ReportLab brief (`application/pdf`, `%PDF-` signature, `Page X of Y`, methodology disclaimer, observed vs. assumption table, Decimal metrics, FX provenance, confidence warnings, and evidence table).
- Repeated exports do not mutate or duplicate run records.
