# Configurable Model Providers & Cost Controls

## Provider Interface (`app/agents/llm/provider.py`)

`BaseModelProvider` decouples agent orchestration from specific LLM vendors. `LangChainModelProvider` implements structured invocation over:
- **Gemini:** `langchain_google_genai.ChatGoogleGenerativeAI` (with `method="json_schema", include_raw=True`)
- **OpenAI:** `langchain_openai.ChatOpenAI` (with `include_raw=True`)

## Environment Configuration

Credentials and defaults are configured strictly through environment variables (never hardcoded):

```dotenv
LLM_PROVIDER=gemini                 # gemini | openai
LLM_MODEL=gemini-2.5-flash          # Optional explicit model override
GEMINI_DEFAULT_MODEL=gemini-2.5-flash
OPENAI_DEFAULT_MODEL=gpt-4o-mini
GEMINI_API_KEY=                     # Or GOOGLE_API_KEY
OPENAI_API_KEY=
LLM_TEMPERATURE=0.0
LLM_TIMEOUT_SECONDS=45
LLM_MAX_RETRIES=2
LLM_INPUT_COST_PER_1M_TOKENS=       # Optional global fallback input cost (USD / 1M tokens)
LLM_OUTPUT_COST_PER_1M_TOKENS=      # Optional global fallback output cost (USD / 1M tokens)
LLM_PRICING_JSON=                   # Optional per-model JSON map: {"model": {"input_per_1m": 0.15, "output_per_1m": 0.60}}
```

## Validation, Timeouts, Retries, and Failure Handling

1. **Strict Structured Validation:** All responses are validated via `schema.model_validate(...)` before returning to any node. Invalid outputs raise `ModelProviderError(code="MODEL_OUTPUT_INVALID")`.
2. **Timeouts & Bounded Retries:** Each invocation runs inside `asyncio.wait_for(..., timeout=LLM_TIMEOUT_SECONDS)` and retries only transient failures (timeouts, `429`/`5xx`, parse errors) up to `LLM_MAX_RETRIES` with exponential backoff.
3. **Token & Cost Telemetry:** `AIMessage.usage_metadata` records `prompt_tokens`, `completion_tokens`, and `total_tokens` on each `AgentRun` and `ResearchExecution`. `estimated_cost_usd` is logged only when pricing rates are configured (otherwise `null`).
4. **Budget Enforcement:** Before every model invocation, `enforce_execution_guards(..., require_model_budget=True)` verifies `total_tokens < max_tokens` and `estimated_cost < max_cost_usd`.
5. **Failure Recovery:** If credentials are missing (`MODEL_NOT_CONFIGURED`) or retries exhaust (`MODEL_TIMEOUT`, `MODEL_INVOCATION_ERROR`), the error is logged to `agent_execution_events` and `research_executions.error_summary`, preserving the LangGraph checkpoint for `POST /api/v1/agent-research/{research_id}/resume`.
