"""Unit tests for the configurable Gemini / OpenAI structured model provider."""

import asyncio
import json
from decimal import Decimal
from typing import Any

import pytest
from app.agents.llm.provider import (
    LangChainModelProvider,
    ModelProviderError,
    _sanitize_error_message,
)
from app.core.config import Settings
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import RunnableLambda
from pydantic import BaseModel, Field


class _SampleOutput(BaseModel):
    topic: str = Field(min_length=3)
    count: int = Field(ge=1)


class _DummyStructuredChatModel(BaseChatModel):
    """Deterministic BaseChatModel test double supporting with_structured_output."""

    responses: list[Any]
    delay_seconds: float = 0.0
    call_count: int = 0

    @property
    def _llm_type(self) -> str:
        return "dummy-structured-chat"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        msg = AIMessage(content="{}")
        return ChatResult(generations=[ChatGeneration(message=msg)])

    def with_structured_output(self, schema, *, include_raw: bool = True, **kwargs):
        async def _ainvoke(messages, **invoke_kwargs):
            idx = min(self.call_count, len(self.responses) - 1)
            self.call_count += 1
            if self.delay_seconds > 0:
                await asyncio.sleep(self.delay_seconds)
            item = self.responses[idx]
            if isinstance(item, Exception):
                raise item
            return item

        return RunnableLambda(lambda x: x).with_types() and _AsyncInvoker(_ainvoke)


class _AsyncInvoker:
    def __init__(self, fn) -> None:
        self._fn = fn

    async def ainvoke(self, messages, **kwargs):
        return await self._fn(messages, **kwargs)


def test_provider_resolution_gemini_openai_and_invalid() -> None:
    settings = Settings(
        llm_provider="gemini",
        gemini_default_model="gemini-2.5-flash",
        openai_default_model="gpt-4o-mini",
    )
    provider = LangChainModelProvider(settings)

    assert provider.resolve_provider_and_model() == ("gemini", "gemini-2.5-flash")
    assert provider.resolve_provider_and_model(provider_override="openai") == (
        "openai",
        "gpt-4o-mini",
    )
    assert provider.resolve_provider_and_model(
        provider_override="openai",
        model_override="gpt-4.1-mini",
    ) == ("openai", "gpt-4.1-mini")

    with pytest.raises(ModelProviderError) as exc_info:
        provider.resolve_provider_and_model(provider_override="anthropic")
    assert exc_info.value.code == "MODEL_PROVIDER_UNSUPPORTED"
    assert exc_info.value.status_code == 400


@pytest.mark.asyncio
async def test_missing_api_keys_raise_clear_configuration_errors() -> None:
    gemini_provider = LangChainModelProvider(
        Settings(llm_provider="gemini", gemini_api_key="", google_api_key="")
    )
    with pytest.raises(ModelProviderError) as gemini_exc:
        await gemini_provider.generate_structured(
            schema=_SampleOutput,
            system_prompt="sys",
            user_prompt="usr",
            node_name="planner",
        )
    assert gemini_exc.value.code == "MODEL_NOT_CONFIGURED"
    assert gemini_exc.value.status_code == 503
    assert gemini_exc.value.retryable is False

    openai_provider = LangChainModelProvider(Settings(llm_provider="openai", openai_api_key=""))
    with pytest.raises(ModelProviderError) as openai_exc:
        await openai_provider.generate_structured(
            schema=_SampleOutput,
            system_prompt="sys",
            user_prompt="usr",
            node_name="planner",
        )
    assert openai_exc.value.code == "MODEL_NOT_CONFIGURED"
    assert openai_exc.value.status_code == 503


@pytest.mark.asyncio
async def test_structured_output_tracks_tokens_and_configured_cost() -> None:
    raw_msg = AIMessage(
        content="{}",
        usage_metadata={"input_tokens": 1000, "output_tokens": 500, "total_tokens": 1500},
    )
    chat = _DummyStructuredChatModel(
        responses=[
            {
                "raw": raw_msg,
                "parsed": _SampleOutput(topic="espresso machines", count=3),
                "parsing_error": None,
            }
        ]
    )
    pricing = json.dumps({"gemini-2.5-flash": {"input_per_1m": 0.15, "output_per_1m": 0.60}})
    settings = Settings(
        llm_provider="gemini",
        gemini_default_model="gemini-2.5-flash",
        llm_pricing_json=pricing,
    )
    provider = LangChainModelProvider(settings, chat_model_factory=lambda *_: chat)

    result = await provider.generate_structured(
        schema=_SampleOutput,
        system_prompt="sys",
        user_prompt="usr",
        node_name="planner",
    )

    assert result.parsed.topic == "espresso machines"
    assert result.parsed.count == 3
    assert result.usage.prompt_tokens == 1000
    assert result.usage.completion_tokens == 500
    assert result.usage.total_tokens == 1500
    # (1000 * 0.15 + 500 * 0.60) / 1_000_000 = 0.000450
    assert result.usage.estimated_cost_usd == Decimal("0.000450")

    unpriced_provider = LangChainModelProvider(
        Settings(llm_provider="gemini", gemini_default_model="gemini-2.5-flash"),
        chat_model_factory=lambda *_: chat,
    )
    unpriced_result = await unpriced_provider.generate_structured(
        schema=_SampleOutput,
        system_prompt="sys",
        user_prompt="usr",
        node_name="planner",
    )
    assert unpriced_result.usage.estimated_cost_usd is None


@pytest.mark.asyncio
async def test_invalid_structured_output_and_timeout_respect_retry_limits() -> None:
    bad_chat = _DummyStructuredChatModel(
        responses=[
            {"raw": AIMessage(content="bad"), "parsed": None, "parsing_error": "invalid json"},
            {
                "raw": AIMessage(
                    content="ok",
                    usage_metadata={"input_tokens": 10, "output_tokens": 5, "total_tokens": 15},
                ),
                "parsed": {"topic": "valid topic", "count": 2},
                "parsing_error": None,
            },
        ]
    )
    provider = LangChainModelProvider(
        Settings(llm_provider="openai", llm_max_retries=1, llm_timeout_seconds=5.0),
        chat_model_factory=lambda *_: bad_chat,
    )
    recovered = await provider.generate_structured(
        schema=_SampleOutput,
        system_prompt="sys",
        user_prompt="usr",
        node_name="quality",
    )
    assert recovered.parsed.topic == "valid topic"
    assert bad_chat.call_count == 2

    always_bad_chat = _DummyStructuredChatModel(
        responses=[
            {
                "raw": AIMessage(content="x"),
                "parsed": {"topic": "x", "count": 0},
                "parsing_error": None,
            }
        ]
    )
    fail_provider = LangChainModelProvider(
        Settings(llm_provider="openai", llm_max_retries=1, llm_timeout_seconds=5.0),
        chat_model_factory=lambda *_: always_bad_chat,
    )
    with pytest.raises(ModelProviderError) as validation_exc:
        await fail_provider.generate_structured(
            schema=_SampleOutput,
            system_prompt="sys",
            user_prompt="usr",
            node_name="market",
        )
    assert validation_exc.value.code == "MODEL_OUTPUT_INVALID"
    assert always_bad_chat.call_count == 2

    slow_chat = _DummyStructuredChatModel(
        responses=[{"raw": AIMessage(content="{}"), "parsed": None, "parsing_error": None}],
        delay_seconds=0.3,
    )
    timeout_provider = LangChainModelProvider(
        Settings(llm_provider="gemini", llm_max_retries=1, llm_timeout_seconds=0.05),
        chat_model_factory=lambda *_: slow_chat,
    )
    with pytest.raises(ModelProviderError) as timeout_exc:
        await timeout_provider.generate_structured(
            schema=_SampleOutput,
            system_prompt="sys",
            user_prompt="usr",
            node_name="planner",
        )
    assert timeout_exc.value.code == "MODEL_TIMEOUT"
    assert timeout_exc.value.status_code == 504
    assert slow_chat.call_count == 2


def test_secret_sanitization_redacts_openai_gemini_and_aq_tokens() -> None:
    raw = (
        "Error calling https://generativelanguage.googleapis.com?key=AQ.TestSecretToken_123 "
        "with Bearer abcdef123456 or AIzaSyFakeKey999999 and sk-FakeOpenAIKey999"
    )
    scrubbed = _sanitize_error_message(raw)
    assert "AQ.TestSecretToken_123" not in scrubbed
    assert "abcdef123456" not in scrubbed
    assert "AIzaSyFakeKey999999" not in scrubbed
    assert "sk-FakeOpenAIKey999" not in scrubbed
    assert "***REDACTED***" in scrubbed
