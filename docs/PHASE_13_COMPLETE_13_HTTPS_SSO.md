# CompeteX AI — Phase 13 Complete 13: Live HTTPS & Enterprise SSO

**Status:** **`BLOCKED` (`NOT EXECUTED` against live staging / real IdP tenant)**.  
- **Live HTTPS:** Pending registered staging domain, Route 53/DNS validation, ACM certificate, and deployed ALB.
- **Live Enterprise SSO:** Pending one real test tenant (recommended first: **Microsoft Entra ID**; Google Workspace and Okta also supported).
- **Local Hardening Verified (`competex-backend:p13-complete`):** Real RSA-2048 X.509 `xmlsec1 1.2.41` XML-DSig suite **`8/8` PASS** + **NEW Phase 13 Complete XSW defense** (`test_phase13_complete_saml_xsw_rejects_duplicate_assertion` PASS — strictly 1 direct-child `Assertion`, rejects `>1` `ds:Signature`, binds `ds:Reference URI` to `Assertion`/`Response` `ID`, scopes all claim reads inside `assertion_el`).
- **Rule honored:** Local cryptographic tests are NOT counted as live Enterprise SSO acceptance.
