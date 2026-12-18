# CompeteX AI — Phase 8 Source Governance & Security Controls

## 1. Pre-Collection Permission Gate (`SourceGovernanceEngine`)

Every health verification (`POST /configurations/{id}/test`) and collection run (`POST /configurations/{id}/sync`) evaluates `SourceGovernanceEngine.evaluate()` before initiating network I/O:

1. **Non-Source Prohibition:** Rejects using `dataimpulse` or `foxyproxy` as data sources (`DataImpulse` is strictly network routing; `FoxyProxy` is manual QA).
2. **Anti-Bypass Enforcement:** Rejects configuration payloads requesting CAPTCHA solving, paywall bypassing, auth evasion, or WAF circumvention (`lifecycle_state=PERMISSION_REQUIRED`).
3. **Policy Attestation:** Requires `enabled=True` and explicit `SourcePolicy.permission_granted=True` per tenant configuration. Unapproved configurations remain `PERMISSION_REQUIRED` and return HTTP `403 SOURCE_PERMISSION_DENIED` on sync attempts.
4. **Credential Gate:** Connectors declaring `auth_requirements` (`api_key`, `login`/`password`, `app_key`, `passkey`) cannot enter `CONFIGURED` or `ACTIVE` until encrypted secrets exist (`AUTHENTICATION_REQUIRED`).
5. **Market & Category Bounds:** Rejects target countries or data categories missing from either the adapter descriptor or organization `SourcePolicy.allowed_countries` / `allowed_categories`.
6. **Domain Allowlist & SSRF Protection:** Validates every URL before persistence AND execution via `validate_external_url()`.

---

## 2. SSRF & Safe Feed Security (`security.py`)

- **Scheme & Auth Ban:** Permits strictly `http://` and `https://`; rejects embedded URL credentials (`user:pass@host`).
- **Internal Network Blocking:** Blocks `localhost`, `*.localhost`, `*.local`, `*.internal`, internal container hostnames (`postgres`, `redis`, `backend`, `frontend`), metadata endpoints (`169.254.169.254`, `metadata.google.internal`), and resolves DNS via `socket.getaddrinfo` to reject private, loopback, link-local, multicast, reserved, or unspecified IPv4/IPv6 addresses (`422 SSRF_URL_BLOCKED`).
- **XML & Feed Hardening:** `MerchantFeedConnector` enforces configurable maximum byte size (`connector_max_feed_bytes`, default `5 MiB`) and rejects XML `<!DOCTYPE` / `<!ENTITY` declarations to block XXE attacks.

---

## 3. Credential Encryption & Redaction (`SecretVault`)

- Credentials are encrypted server-side using `cryptography.fernet.Fernet` keyed via SHA-256 domain separation (`competex-connector-vault-v1`) over `CONNECTOR_SECRET_ENCRYPTION_KEY` (falling back cleanly to derived app secret when unset).
- Raw API secrets are **never stored in plaintext database columns**, **never returned by REST responses**, and **never logged**:
  - Responses expose only `has_credentials: bool` and masked `credential_hint` (`key:***last4`).
  - `redact_secrets()` scrubs stored secret values from upstream HTTP error strings before persistence or notification emission.
  - Review text undergoes `redact_pii()` scrubbing emails, phone numbers, and tokens on ingestion.
