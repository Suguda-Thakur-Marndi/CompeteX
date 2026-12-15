# CompeteX AI — Notification System & Environment Configuration

## 1. Provider-Independent Delivery (`backend/app/notifications/`)

- **In-App Channel:** Always writes auditable rows to `notification_deliveries` tracked per user & organization with `is_read` and `read_at`.
- **Configurable Email Channel (`SMTPEmailProvider` / `DisabledEmailProvider`):** Controlled purely via environment variables:
  - `SMTP_ENABLED=true|false`
  - `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, `SMTP_USE_TLS`
- When SMTP is unconfigured (`SMTP_ENABLED=false` or missing host/sender), `DisabledEmailProvider` records `delivery_status="unavailable"` cleanly on deliveries and exposes `email_provider_configured=false` in the API/UI without faking successful email dispatch.
- Credentials (`SMTP_PASSWORD`, `SMTP_USERNAME`) are never returned in API responses or written to logs.

## 2. User Preferences, Quiet Hours & Daily Digest

Per `(organization_id, user_id)` `NotificationPreference` supports:
- `in_app_enabled` and `email_enabled` toggles
- `min_severity` threshold (`informational` -> `critical`)
- `quiet_hours_start` / `quiet_hours_end` (`HH:MM`) evaluated in validated IANA `timezone` (supporting overnight windows such as `22:00`–`07:00`)
- `immediate_high_priority` bypass for `high` and `critical` alerts
- `daily_digest_enabled` + `daily_digest_hour_utc` batching non-urgent alerts into one daily summary email
- Duplicate prevention per `(alert_event_id, channel, recipient)` and bounded backoff retries up to `NOTIFICATION_MAX_RETRIES`.
