# CompeteX AI — Intelligent Alert Engine (`backend/app/monitoring/alerts/`)

## 1. Configurable Rules & Comparison Methods

Alert rules target an organization and optional specific monitoring configuration, target type/ID, category, or change type. Supported `comparison_method` evaluators:
- `changed` (any verified transition in category/type)
- `pct_drop_gte` (`percentage_diff <= -threshold`)
- `pct_rise_gte` (`percentage_diff >= threshold`)
- `abs_pct_gte` (`abs(percentage_diff) >= threshold`)
- `gte`, `lte`, `gt`, `lt`, `eq`

## 2. Deterministic Severity Scoring

Base severities are computed deterministically from verified observation facts (never AI hallucination):
- **Pricing:** `>= 25%` -> `critical`, `>= significant_pct (10%)` -> `high`, `>= 5%` -> `medium`, `>= 1%` -> `low`, `< 1%` -> `informational`.
- **Availability:** Stockout (`product_became_unavailable`) -> `high`; restock -> `medium`; status/missing -> `low`.
- **Data Quality:** `source_stopped_responding`, `currency_information_missing`, `conflicting_identifiers_detected` -> `high`.

Rules may override severity cleanly via `severity_override`. When no custom rule covers a category, baseline alerting fires only on verified `high` or `critical` events.

## 3. Grouping, Cooldown Suppression & Triage

- Alerts group via `alert_group_key = "{rule_id}:{config_id}:{target_id}:{change_type}"`.
- Repeating triggers within `cooldown_minutes` for non-resolved group alerts increment `suppressed_count` instead of creating duplicate `AlertEvent` rows or re-sending duplicate notifications.
- Triage endpoints support `/acknowledge` (records `acknowledged_by_id` + UTC timestamp) and `/resolve` (records `resolved_by_id`, UTC timestamp, and `resolution_note`).
