# Phase 3 — API Configuration & AWS Secrets Manager Mapping

## 1. Required & Optional Environment Variables
All five provider keys are **optional at startup** (blank strings coerce to `None`). When absent, the provider reports `not_configured` honestly and never fakes success.

| Environment Variable | Provider | Default / Placeholder | Purpose |
|---|---|---|---|
| `GEMINI_API_KEY` | Google Gemini | `""` *(fallback: `GOOGLE_API_KEY`)* | Grounded AI synthesis, SWOT, news summaries |
| `TAVILY_API_KEY` | Tavily | `""` | Web search & research discovery |
| `FIRECRAWL_API_KEY` | Firecrawl | `""` | SSRF-guarded website scrape/crawl/map |
| `SERPAPI_API_KEY` | SerpApi | `""` | Organic Google search & snapshot tracking (shared with `SerpApiShoppingConnector`) |
| `NEWSAPI_API_KEY` | NewsAPI | `""` | Competitor & industry news metadata monitoring |

Non-secret tuning defaults added to `.env.example` and `backend/app/core/config.py`:
- `TAVILY_DEFAULT_DEPTH=basic`
- `FIRECRAWL_MAX_DEPTH=2`, `FIRECRAWL_MAX_PAGES=5`, `FIRECRAWL_MAX_CONTENT_BYTES=250000`, `FIRECRAWL_ALLOWED_DOMAINS=`, `FIRECRAWL_DENIED_DOMAINS=`, `FIRECRAWL_RESPECT_ROBOTS=true`
- `NEWSAPI_DEFAULT_LOOKBACK_DAYS=30`
- `EXTERNAL_API_CONNECT_TIMEOUT_SECONDS=8.0`, `EXTERNAL_API_READ_TIMEOUT_SECONDS=20.0`, `EXTERNAL_API_MAX_RETRIES=2`
- `INTELLIGENCE_PROVIDER_TIMEOUT_SECONDS=35.0`, `INTELLIGENCE_JOB_DEADLINE_SECONDS=150.0`

## 2. AWS Secrets Manager Mapping (No Invented ARNs)
CompeteX AI's existing `AwsSecretsManagerProvider` (`backend/app/core/secrets.py`) loads a single JSON secret bundle from `AWS_SECRETS_MANAGER_SECRET_ID` using `boto3` and caches it with TTL refresh. Add the five keys inside that JSON bundle (never commit values or paste them into chat):

```json
{
  "GEMINI_API_KEY": "<populate-in-aws-secrets-manager>",
  "TAVILY_API_KEY": "<populate-in-aws-secrets-manager>",
  "FIRECRAWL_API_KEY": "<populate-in-aws-secrets-manager>",
  "SERPAPI_API_KEY": "<populate-in-aws-secrets-manager>",
  "NEWSAPI_API_KEY": "<populate-in-aws-secrets-manager>"
}
```

- ECS Task Execution Role reads only the configured secret ARN via the existing `ecs_execution_secrets` IAM policy.
- `app/core/secrets.py` `_RECOMMENDED_SECRET_KEYS` now audits presence of all five keys at startup and reports only **key names** (zero secret values).
- For production/staging Terraform deployment, inject individual JSON keys via ECS `secrets` entries (`"<SECRET_ARN>:<KEY>::"`) once the real secret is provisioned. No Terraform files or AWS resources were modified or created during this integration.

## 3. NewsAPI & Provider Licensing Note
- Respect selected NewsAPI plan limits and redistribution terms; CompeteX stores only headline, source publisher, URL, `published_at`, `collected_at`, and truncated description (`NEWSAPI_MAX_DESCRIPTION_CHARS=400`), never full copyrighted article bodies.
- Respect Firecrawl / target site `robots.txt` policies (`FIRECRAWL_RESPECT_ROBOTS=true`) and domain allow/deny lists.
