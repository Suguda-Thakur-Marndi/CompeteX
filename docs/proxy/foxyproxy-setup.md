# FoxyProxy Developer & QA Setup Guide

> **Scope Notice:** FoxyProxy is a **browser extension** used manually by developers and QA engineers to verify geo-routed page behavior and compare browser responses against backend collectors. FoxyProxy is **not** automated by the backend or exposed in end-user dashboard UI.

## 1. Prerequisites

- Active DataImpulse account credentials (`DATAIMPULSE_USERNAME` and `DATAIMPULSE_PASSWORD`).
- FoxyProxy browser extension installed in Chrome or Firefox.
- Authorized test destination URL (e.g., `https://api.ipify.org?format=json` or your permitted catalog endpoint).

## 2. Manual Country Profile Configuration

Create one FoxyProxy profile per target country (`IN`, `US`, `GB`, `DE`) using DataImpulse's gateway syntax:

| Country Profile | Proxy Type | Hostname | Port | Username Format |
| --- | --- | --- | --- | --- |
| India (`IN`) | HTTP | `gw.dataimpulse.com` | `823` (or `10001` sticky) | `<LOGIN>__cr.in` |
| United States (`US`) | HTTP | `gw.dataimpulse.com` | `823` (or `10002` sticky) | `<LOGIN>__cr.us` |
| United Kingdom (`GB`) | HTTP | `gw.dataimpulse.com` | `823` (or `10003` sticky) | `<LOGIN>__cr.gb` |
| Germany (`DE`) | HTTP | `gw.dataimpulse.com` | `823` (or `10004` sticky) | `<LOGIN>__cr.de` |

1. Open **FoxyProxy Options → Proxies → Add**.
2. Set **Proxy Type** to `HTTP` (or `HTTPS` if your account requires TLS to the proxy gateway).
3. Set **Hostname** to `gw.dataimpulse.com` and **Port** to `823` (for per-request rotation) or a port in `10000`–`20000` (for sticky browser sessions, optionally appending `;sessttl.30` to the username).
4. Enter the country-scoped username (e.g. `<LOGIN>__cr.de`) and your DataImpulse password in the **Credentials** section.
5. Repeat for each supported country (`in`, `us`, `gb`, `de`).

## 3. Verifying Exit IP & Country Routing

1. Select a country profile (e.g. `DE`) in the FoxyProxy toolbar menu.
2. Visit `https://api.ipify.org?format=json` or a geo-IP check page in your browser and confirm the returned IP resolves to the selected country (`DE`).
3. Switch FoxyProxy back to **Turn Off** when browsing unrelated sites.

## 4. Comparing Browser Results vs. Backend Collection

1. Open the permitted target URL in your browser with the `DE` FoxyProxy profile active and inspect the displayed price/currency (e.g., `EUR`) and Schema.org JSON-LD `<script type="application/ld+json">` block in DevTools.
2. Trigger a matching backend check (`GET /api/v1/proxies/health?live_probe=true&country_code=DE` or a `permitted_jsonld` collection job targeting the same market).
3. Compare the `price_amount` and `currency_code` recorded in **Price Intelligence** against what the browser rendered for that country profile.

## 5. Credential Handling Rules

- Never save screenshots showing FoxyProxy credential inputs or proxy URLs containing passwords.
- Never commit FoxyProxy export JSON files containing `username` or `password` fields into Git.
- Rotate DataImpulse passwords immediately if accidentally shared or logged.
