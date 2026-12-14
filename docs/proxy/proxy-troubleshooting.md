# Proxy Troubleshooting Guide

## Common Failures & Remediation

### 1. `health_status: "unconfigured"`
- **Cause:** `DATAIMPULSE_ENABLED` is `false` or `DATAIMPULSE_USERNAME` / `DATAIMPULSE_PASSWORD` are empty.
- **Fix:** Populate credentials in `.env`, set `DATAIMPULSE_ENABLED=true`, and restart the backend service.

### 2. HTTP `407 Proxy Authentication Required`
- **Cause:** Incorrect `DATAIMPULSE_USERNAME` / `DATAIMPULSE_PASSWORD`, account quota exhausted, or invalid parameter syntax after `__`.
- **Fix:**
  - Verify credentials in the DataImpulse dashboard.
  - Check inline username syntax uses `__` between login and parameters, `.` for key-value pairs, and `;` between parameters (e.g. `login__cr.us;sessid.job_1`).
  - Verify IP allowlist settings if enabled on your DataImpulse account.

### 3. `ProxyCountryUnsupportedError`
- **Cause:** Requested `country_code` is not listed in `DATAIMPULSE_ALLOWED_COUNTRIES`.
- **Fix:** Add the ISO-2 country code (e.g., `IN,US,GB,DE`) to `DATAIMPULSE_ALLOWED_COUNTRIES` in `.env` after verifying your proxy plan covers that region.

### 4. Connection Timeout (`504` / `ProxyTimeoutError`)
- **Cause:** Gateway unreachable from container network, excessive concurrency, or `PROXY_TIMEOUT_SECONDS` set too low.
- **Fix:**
  - Test DNS/TCP reachability to `gw.dataimpulse.com:823`.
  - Increase `PROXY_TIMEOUT_SECONDS` (e.g., `15` → `30`) and reduce `PROXY_MAX_CONCURRENCY`.
  - Note: Playwright also surfaces proxy auth/connectivity errors as `TimeoutError`; test the same endpoint with `GET /api/v1/proxies/health?live_probe=true` first.

### 5. Verifying No Credentials Leak in Logs
- `ProxyEndpoint.to_sanitized_dict()` and `ProxyManager.get_public_status()` strip `username` and `password`.
- Backend structured logs record only `gateway` (`host:port`), `country_code`, and `sticky` status.
