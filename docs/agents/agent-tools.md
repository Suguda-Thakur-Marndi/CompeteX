# Controlled Agent Tools & Security Boundaries

Agents interact exclusively through controlled application tools under `backend/app/agents/tools/` injected via `AgentToolContext`.

## Tool Inventory

| Module | Function | Underlying Service / Repository | Purpose |
| --- | --- | --- | --- |
| `source_tools.py` | `list_available_sources` | `SourceRegistry`, `ResearchSourceRepository` | Syncs and lists active connectors, supported countries, methods, and permissions notes. |
| `source_tools.py` | `check_market_configuration` | `MarketRepository` | Resolves configured active markets and flags unsupported countries. |
| `collection_tools.py` | `create_and_run_collection_job` | `CollectionJobRepository`, `JobManager`, `CollectionManager` | Validates source permissions, creates a `CollectionJob`, and executes Phase 2 acquisition/normalization/evidence storage. |
| `collection_tools.py` | `get_collection_job_results` | `CollectionJob` / `RawEvidenceMetadata` queries | Returns tenant-scoped job counts, checksums, and errors. |
| `product_tools.py` | `read_product_observations` | `Product` ORM queries | Reads normalized products, variants, specifications, GTIN/SKU/model, and UTC collection timestamps. |
| `product_tools.py` | `read_observed_competitor_evidence` | `Product`, `Competitor` ORM queries | Extracts deduplicated observed brands/stores/domains with source URLs. |
| `product_tools.py` | `retrieve_review_observations` | `ResearchSource`, `Product.raw_attributes` | Reads real Schema.org `review`/`aggregateRating` metadata when present; returns `available=False` otherwise. |
| `pricing_tools.py` | `read_historical_prices` | `PriceObservation` queries | Summarizes immutable historical prices in original currencies and flags >=20% swings. |
| `market_tools.py` | `save_research_plan`, `save_discovered_competitors`, `save_product_matches`, `save_validated_insights`, `save_evidence_references` | `ResearchExecutionRepository`, `ResearchResultsRepository` | Persists Phase 3 outputs scoped strictly to `(organization_id, execution_id)`. |

## Hard Security Constraints

- **Tenant Isolation:** Every query and mutation filters by `ctx.organization_id`; cross-organization resource access raises `AuthorizationError` (`403`).
- **No Unrestricted Database Access:** Agents never compose arbitrary SQL or access raw sessions directly.
- **No Arbitrary Code Execution:** No dynamic `eval`/`exec` or shell tool execution is exposed to agents.
- **Proxy Credential Isolation:** Proxy routing stays encapsulated inside Phase 2 `CollectionManager` -> `ProxyManager`. Proxy usernames, passwords, and gateway auth URLs never appear in `AgentToolContext`, `ResearchState`, `AgentExecutionEvent`, or API responses.
- **Source Limitations:**
  - `open_food_facts` exposes product metadata and Open Prices crowdsourced pricing, not customer reviews.
  - `permitted_jsonld` operates only on explicit caller-supplied `target_urls` without login/CAPTCHA bypass or stealth evasion.
