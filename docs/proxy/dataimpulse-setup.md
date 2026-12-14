# DataImpulse Proxy Setup Guide

## Overview

CompeteX AI supports DataImpulse HTTP/HTTPS gateway proxies (`gw.dataimpulse.com`) via `backend/app/proxy/dataimpulse.py` and `ProxyManager`. Credentials are loaded exclusively from environment variables and never exposed via frontend APIs or logs.

## Verified Gateway Configuration

Per official DataImpulse proxy documentation:

- **Gateway Host:** `gw.dataimpulse.com`
- **Protocol:** `http` or `https` (matches account configuration)
- **Rotating HTTP/HTTPS Port:** `823`
- **Sticky Session Port Range:** `10000`–`20000` (default TTL 30 min; configurable 1–120 min via `sessttl`)
- **Inline Targeting Syntax:** `LOGIN__cr.<country_iso2>;sessid.<session_id>` (or `sessttl.<minutes>` on sticky ports)

## Environment Variables

Set these in your `.env` file (never commit `.env`):

```env
DATAIMPULSE_ENABLED=true
DATAIMPULSE_HOST=gw.dataimpulse.com
DATAIMPULSE_PORT=823
DATAIMPULSE_STICKY_PORT_START=10000
DATAIMPULSE_STICKY_PORT_END=20000
DATAIMPULSE_STICKY_TTL_MINUTES=30
DATAIMPULSE_PROTOCOL=http
DATAIMPULSE_USERNAME=your-dataimpulse-login
DATAIMPULSE_PASSWORD=your-dataimpulse-password
DATAIMPULSE_ALLOWED_COUNTRIES=IN,US,GB,DE
PROXY_TIMEOUT_SECONDS=15
PROXY_MAX_RETRIES=2
PROXY_MAX_CONCURRENCY=5
PROXY_HEALTHCHECK_URL=https://api.ipify.org?format=json
```

## Verification Without Exposing Credentials

Call the authenticated API endpoint or inspect **Settings → System Diagnostics → Proxy Infrastructure** in the web dashboard:

```bash
curl -H "Authorization: Bearer <ACCESS_TOKEN>" \
  "http://localhost:8000/api/v1/proxies/health?live_probe=true&country_code=US"
```

The response reports `configured`, `health_status`, `allowed_countries`, `gateway_host`, `rotating_port`, and probe latency without ever returning `DATAIMPULSE_USERNAME` or `DATAIMPULSE_PASSWORD`.
