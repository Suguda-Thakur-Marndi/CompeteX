"""Configurable model provider interface supporting Gemini and OpenAI structured outputs."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal, TypeVar

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, ValidationError

from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.observability import get_observability

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


_SECRET_RE = re.compile(
    r"(sk-[A-Za-z0-9_\-\*]{4,}|AIza[A-Za-z0-9_\-]{6,}|AQ\.[A-Za-z0-9_\-\.]{6,}|Bearer\s+\S+|(?<=key=)[A-Za-z0-9_\-\.]{6,})"
)


def _sanitize_error_message(message: str) -> str:
    """Mask API key fragments or bearer tokens that SDK exceptions sometimes echo."""
    return _SECRET_RE.sub("***REDACTED***", message)


class ModelProviderError(AppError):
    """Raised when an LLM call fails configuration, timeout, or schema validation checks."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "MODEL_INVOCATION_ERROR",
        status_code: int = 502,
        retryable: bool = False,
        provider: str | None = None,
        model_name: str | None = None,
    ) -> None:
        super().__init__(
            message,
            code=code,
            status_code=status_code,
            details={
                "provider": provider,
                "model_name": model_name,
                "retryable": retryable,
            },
        )
        self.retryable = retryable
        self.provider = provider
        self.model_name = model_name


@dataclass(frozen=True, slots=True)
class ModelCallUsage:
    """Token, cost, and latency telemetry captured from a single model call."""

    provider: str
    model_name: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    estimated_cost_usd: Decimal | None
    latency_ms: int


@dataclass(frozen=True, slots=True)
class StructuredModelResponse[T: BaseModel]:
    """Validated structured output paired with invocation telemetry."""

    parsed: T
    usage: ModelCallUsage


class BaseModelProvider(ABC):
    """Provider-agnostic interface for structured agent model calls."""

    @abstractmethod
    def resolve_provider_and_model(
        self,
        *,
        provider_override: str | None = None,
        model_override: str | None = None,
    ) -> tuple[str, str]:
        """Return effective (provider, model_name) tuple."""

    @abstractmethod
    async def generate_structured(
        self,
        *,
        schema: type[T],
        system_prompt: str,
        user_prompt: str,
        node_name: str,
        temperature: float | None = None,
        provider_override: str | None = None,
        model_override: str | None = None,
    ) -> StructuredModelResponse[T]:
        """Execute a bounded model invocation and validate output against `schema`."""


class LangChainModelProvider(BaseModelProvider):
    """LangChain-backed structured output provider for Gemini and OpenAI."""

    def __init__(
        self,
        settings: Settings,
        *,
        chat_model_factory: Callable[[str, str, float], BaseChatModel] | None = None,
    ) -> None:
        self.settings = settings
        self._chat_model_factory = chat_model_factory
        self._pricing_table = self._parse_pricing_table(settings.llm_pricing_json)

    def resolve_provider_and_model(
        self,
        *,
        provider_override: str | None = None,
        model_override: str | None = None,
    ) -> tuple[str, str]:
        provider = (provider_override or self.settings.llm_provider).strip().lower()
        if provider not in ("gemini", "openai"):
            raise ModelProviderError(
                f"Unsupported LLM provider '{provider}'. Expected 'gemini' or 'openai'.",
                code="MODEL_PROVIDER_UNSUPPORTED",
                status_code=400,
                retryable=False,
                provider=provider,
            )

        if model_override and model_override.strip():
            model_name = model_override.strip()
        elif provider_override and provider != self.settings.llm_provider:
            model_name = (
                self.settings.gemini_default_model
                if provider == "gemini"
                else self.settings.openai_default_model
            )
        elif self.settings.llm_model and self.settings.llm_model.strip():
            model_name = self.settings.llm_model.strip()
        else:
            model_name = (
                self.settings.gemini_default_model
                if provider == "gemini"
                else self.settings.openai_default_model
            )
        return provider, model_name

    async def generate_structured(
        self,
        *,
        schema: type[T],
        system_prompt: str,
        user_prompt: str,
        node_name: str,
        temperature: float | None = None,
        provider_override: str | None = None,
        model_override: str | None = None,
    ) -> StructuredModelResponse[T]:
        provider, model_name = self.resolve_provider_and_model(
            provider_override=provider_override,
            model_override=model_override,
        )
        eff_temp = self.settings.llm_temperature if temperature is None else temperature
        chat_model = self._build_chat_model(provider, model_name, eff_temp)
        structured_runnable = self._bind_structured_output(
            chat_model, schema=schema, provider=provider
        )

        messages = [
            SystemMessage(content=system_prompt),
            HumanMessage(content=user_prompt),
        ]

        max_attempts = max(1, self.settings.llm_max_retries + 1)
        last_error: ModelProviderError | None = None

        for attempt in range(max_attempts):
            started = time.perf_counter()
            try:
                raw_response = await asyncio.wait_for(
                    structured_runnable.ainvoke(messages),
                    timeout=self.settings.llm_timeout_seconds,
                )
                latency_ms = max(0, round((time.perf_counter() - started) * 1000))
                parsed, raw_message = self._extract_and_validate(
                    raw_response,
                    schema=schema,
                    provider=provider,
                    model_name=model_name,
                )
                usage = self._extract_usage(
                    raw_message=raw_message,
                    provider=provider,
                    model_name=model_name,
                    latency_ms=latency_ms,
                )
                logger.info(
                    "Model invocation succeeded node=%s provider=%s model=%s "
                    "tokens=%s cost_usd=%s latency_ms=%s",
                    node_name,
                    provider,
                    model_name,
                    usage.total_tokens,
                    str(usage.estimated_cost_usd)
                    if usage.estimated_cost_usd is not None
                    else "n/a",
                    usage.latency_ms,
                )
                get_observability().record_ai_call(
                    provider=provider,
                    model=model_name,
                    status="success",
                    latency_ms=usage.latency_ms,
                    prompt_tokens=usage.prompt_tokens,
                    completion_tokens=usage.completion_tokens,
                )
                return StructuredModelResponse(parsed=parsed, usage=usage)
            except TimeoutError as exc:
                get_observability().record_ai_call(
                    provider=provider,
                    model=model_name,
                    status="timeout",
                    latency_ms=round((time.perf_counter() - started) * 1000),
                )
                last_error = ModelProviderError(
                    f"Model call timed out after {self.settings.llm_timeout_seconds:.1f}s "
                    f"(node={node_name}, attempt={attempt + 1}/{max_attempts})",
                    code="MODEL_TIMEOUT",
                    status_code=504,
                    retryable=True,
                    provider=provider,
                    model_name=model_name,
                )
                logger.warning(
                    "Model timeout node=%s provider=%s model=%s attempt=%s/%s",
                    node_name,
                    provider,
                    model_name,
                    attempt + 1,
                    max_attempts,
                )
                if attempt + 1 >= max_attempts:
                    raise last_error from exc
            except ModelProviderError as exc:
                last_error = exc
                if not exc.retryable or attempt + 1 >= max_attempts:
                    raise
            except Exception as exc:
                retryable = self._is_retryable_exception(exc)
                get_observability().record_ai_call(
                    provider=provider,
                    model=model_name,
                    status="rate_limited"
                    if "429" in str(exc) or "rate" in str(exc).lower()
                    else "error",
                    latency_ms=round((time.perf_counter() - started) * 1000),
                )
                last_error = ModelProviderError(
                    f"Model call failed ({type(exc).__name__}): "
                    f"{_sanitize_error_message(str(exc))}",
                    code="MODEL_INVOCATION_ERROR",
                    status_code=502,
                    retryable=retryable,
                    provider=provider,
                    model_name=model_name,
                )
                logger.warning(
                    "Model error node=%s provider=%s model=%s attempt=%s/%s err=%s",
                    node_name,
                    provider,
                    model_name,
                    attempt + 1,
                    max_attempts,
                    type(exc).__name__,
                )
                if not retryable or attempt + 1 >= max_attempts:
                    raise last_error from exc

            await asyncio.sleep(min(4.0, 0.5 * (2**attempt)))

        assert last_error is not None
        raise last_error

    def _build_chat_model(
        self,
        provider: str,
        model_name: str,
        temperature: float,
    ) -> BaseChatModel:
        if self._chat_model_factory is not None:
            return self._chat_model_factory(provider, model_name, temperature)

        if provider == "gemini":
            api_key = self.settings.resolved_gemini_api_key
            if not api_key:
                raise ModelProviderError(
                    "Gemini model provider selected, but GEMINI_API_KEY / GOOGLE_API_KEY "
                    "is not configured in the environment.",
                    code="MODEL_NOT_CONFIGURED",
                    status_code=503,
                    retryable=False,
                    provider=provider,
                    model_name=model_name,
                )
            return ChatGoogleGenerativeAI(
                model=model_name,
                google_api_key=api_key,
                temperature=temperature,
                timeout=self.settings.llm_timeout_seconds,
                max_retries=0,
            )

        api_key = self.settings.resolved_openai_api_key
        if not api_key:
            raise ModelProviderError(
                "OpenAI model provider selected, but OPENAI_API_KEY is not configured "
                "in the environment.",
                code="MODEL_NOT_CONFIGURED",
                status_code=503,
                retryable=False,
                provider=provider,
                model_name=model_name,
            )
        return ChatOpenAI(
            model=model_name,
            api_key=api_key,
            temperature=temperature,
            timeout=self.settings.llm_timeout_seconds,
            max_retries=0,
        )

    @staticmethod
    def _bind_structured_output(
        chat_model: BaseChatModel,
        *,
        schema: type[T],
        provider: str,
    ) -> Any:
        if provider == "gemini":
            return chat_model.with_structured_output(
                schema,
                method="json_schema",
                include_raw=True,
            )
        return chat_model.with_structured_output(
            schema,
            include_raw=True,
        )

    @staticmethod
    def _extract_and_validate(
        raw_response: Any,
        *,
        schema: type[T],
        provider: str,
        model_name: str,
    ) -> tuple[T, Any]:
        raw_message = None
        candidate: Any = raw_response

        if isinstance(raw_response, dict) and "parsed" in raw_response:
            raw_message = raw_response.get("raw")
            parsing_error = raw_response.get("parsing_error")
            if parsing_error is not None:
                raise ModelProviderError(
                    f"Structured output parsing failed: {parsing_error}",
                    code="MODEL_OUTPUT_INVALID",
                    status_code=502,
                    retryable=True,
                    provider=provider,
                    model_name=model_name,
                )
            candidate = raw_response.get("parsed")

        try:
            if isinstance(candidate, (schema, BaseModel)):
                validated = schema.model_validate(candidate.model_dump())
            elif isinstance(candidate, dict):
                validated = schema.model_validate(candidate)
            else:
                raise ValueError(f"Unexpected structured response type: {type(candidate).__name__}")
        except (ValidationError, ValueError) as exc:
            raise ModelProviderError(
                f"Structured output failed {schema.__name__} validation: {exc}",
                code="MODEL_OUTPUT_INVALID",
                status_code=502,
                retryable=True,
                provider=provider,
                model_name=model_name,
            ) from exc

        return validated, raw_message

    def _extract_usage(
        self,
        *,
        raw_message: Any,
        provider: str,
        model_name: str,
        latency_ms: int,
    ) -> ModelCallUsage:
        usage_meta = getattr(raw_message, "usage_metadata", None) or {}
        prompt_tokens = int(usage_meta.get("input_tokens") or 0)
        completion_tokens = int(usage_meta.get("output_tokens") or 0)
        total_tokens = int(usage_meta.get("total_tokens") or (prompt_tokens + completion_tokens))
        estimated_cost = self._compute_cost_usd(
            model_name=model_name,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
        )
        return ModelCallUsage(
            provider=provider,
            model_name=model_name,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            estimated_cost_usd=estimated_cost,
            latency_ms=latency_ms,
        )

    def _compute_cost_usd(
        self,
        *,
        model_name: str,
        prompt_tokens: int,
        completion_tokens: int,
    ) -> Decimal | None:
        rates = self._pricing_table.get(model_name)
        in_rate: Decimal | None = None
        out_rate: Decimal | None = None
        if rates:
            in_rate = rates.get("input_per_1m")
            out_rate = rates.get("output_per_1m")
        elif (
            self.settings.llm_input_cost_per_1m_tokens is not None
            and self.settings.llm_output_cost_per_1m_tokens is not None
        ):
            in_rate = Decimal(str(self.settings.llm_input_cost_per_1m_tokens))
            out_rate = Decimal(str(self.settings.llm_output_cost_per_1m_tokens))

        if in_rate is None or out_rate is None:
            return None

        million = Decimal("1000000")
        cost = (
            (Decimal(prompt_tokens) * in_rate) + (Decimal(completion_tokens) * out_rate)
        ) / million
        return cost.quantize(Decimal("0.000001"))

    @staticmethod
    def _parse_pricing_table(
        raw_json: str,
    ) -> dict[str, dict[Literal["input_per_1m", "output_per_1m"], Decimal]]:
        cleaned = (raw_json or "").strip()
        if not cleaned:
            return {}
        try:
            parsed = json.loads(cleaned)
        except json.JSONDecodeError:
            logger.warning("Invalid LLM_PRICING_JSON; ignoring configured pricing map")
            return {}
        if not isinstance(parsed, dict):
            return {}

        table: dict[str, dict[Literal["input_per_1m", "output_per_1m"], Decimal]] = {}
        for model_key, entry in parsed.items():
            if not isinstance(entry, dict):
                continue
            raw_in = entry.get("input_per_1m")
            raw_out = entry.get("output_per_1m")
            if raw_in is not None and raw_out is not None:
                table[str(model_key)] = {
                    "input_per_1m": Decimal(str(raw_in)),
                    "output_per_1m": Decimal(str(raw_out)),
                }
        return table

    @staticmethod
    def _is_retryable_exception(exc: Exception) -> bool:
        name = type(exc).__name__.lower()
        msg = str(exc).lower()
        if any(
            token in name for token in ("ratelimit", "timeout", "connection", "serviceunavailable")
        ):
            return True
        return any(code in msg for code in ("429", "502", "503", "504", "timed out"))
