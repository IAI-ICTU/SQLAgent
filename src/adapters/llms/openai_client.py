"""
OpenAI API client — direct OpenAI endpoint, defaulting to ``gpt-4o-mini``.

Usage::

    from src.adapters.llms.openai_client import OpenAIClient, OpenAIConfig
    from src.domains.llm import Message

    client = OpenAIClient(OpenAIConfig())
    resp = client.complete([Message(role="user", content="Hello")])
    print(resp.content)
"""
import logging
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Generator

import openai
import tiktoken

from src.core.configs import llm_config
from src.domains.llm import (
    CompletionResponse,
    LLMAuthError,
    LLMConnectionError,
    LLMError,
    LLMModelError,
    LLMRateLimitError,
    Message,
    StreamChunk,
)
from src.adapters.llms.base_client import LLMClient

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------


@dataclass
class OpenAIConfig:
    """
    Configuration for the OpenAI client.

    All defaults are read from the centralized ``llm_config`` in
    ``src.core.configs`` — env vars are read once there.
    """

    api_key: str = field(default_factory=lambda: llm_config.openai_api_key)
    base_url: str = field(default_factory=lambda: llm_config.openai_base_url)
    model: str = field(default_factory=lambda: llm_config.openai_model)
    max_tokens: int = field(default_factory=lambda: llm_config.openai_max_tokens)
    temperature: float = field(default_factory=lambda: llm_config.openai_temperature)

    def __post_init__(self) -> None:
        if not self.api_key:
            raise LLMError(
                "OpenAI API key is required. Set OPENAI_API_KEY env var "
                "or pass api_key to OpenAIConfig."
            )


# ---------------------------------------------------------------------------
# Client
# ---------------------------------------------------------------------------


class OpenAIClient(LLMClient):
    """
    OpenAI client using the official ``openai`` SDK.

    Defaults to ``gpt-4o-mini``. Only ``max_tokens`` and ``temperature`` are
    forwarded to the API; all other LLMClient fields are silently ignored.
    """

    def __init__(self, config: OpenAIConfig | None = None) -> None:
        super().__init__()
        self._config = config or OpenAIConfig()
        self._sync = openai.OpenAI(
            api_key=self._config.api_key,
            base_url=self._config.base_url,
        )
        self._async = openai.AsyncOpenAI(
            api_key=self._config.api_key,
            base_url=self._config.base_url,
        )
        try:
            self._enc = tiktoken.encoding_for_model(self._config.model)
        except KeyError:
            self._enc = tiktoken.encoding_for_model("gpt-4o")

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @property
    def _default_model(self) -> str:
        return self._config.model

    def _build_params(
        self,
        messages: list[Message],
        model: str,
        max_tokens: int,
        temperature: float,
    ) -> dict[str, Any]:
        return {
            "model": model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "max_tokens": max_tokens,
            "temperature": temperature,
        }

    def _parse_response(self, raw: Any, model: str) -> CompletionResponse:
        msg = raw.choices[0].message
        content = (msg.content or "").strip()

        usage = raw.usage
        prompt_tokens = getattr(usage, "prompt_tokens", 0) or 0
        completion_tokens = getattr(usage, "completion_tokens", 0) or 0

        return CompletionResponse(
            model=model,
            content=content,
            input_tokens=prompt_tokens,
            output_tokens=completion_tokens,
        )

    def _map_error(self, exc: Exception) -> LLMError:
        msg = str(exc).lower()
        cls = type(exc).__name__.lower()
        if any(k in cls or k in msg for k in ("auth", "401", "api key", "invalid_api_key")):
            return LLMAuthError(f"OpenAI auth error: {exc}")
        if any(k in msg for k in ("rate", "429", "overload", "exhaust")):
            return LLMRateLimitError(f"OpenAI rate limit: {exc}")
        if any(k in msg for k in ("connection", "timeout", "network", "unavailable")):
            return LLMConnectionError(f"OpenAI connection error: {exc}")
        return LLMModelError(f"OpenAI model error: {exc}")

    # ------------------------------------------------------------------
    # Sync
    # ------------------------------------------------------------------

    def _call(
        self,
        messages: list[Message],
        model: str,
        max_tokens: int,
        temperature: float,
        **kwargs: Any,
    ) -> CompletionResponse:
        params = self._build_params(messages, model, max_tokens, temperature)
        try:
            raw = self._sync.chat.completions.create(**params)
        except Exception as exc:
            raise self._map_error(exc) from exc
        return self._parse_response(raw, model)

    def _call_stream(
        self,
        messages: list[Message],
        model: str,
        max_tokens: int,
        temperature: float,
        **kwargs: Any,
    ) -> Generator[StreamChunk, None, None]:
        params = {
            **self._build_params(messages, model, max_tokens, temperature),
            "stream": True,
        }
        try:
            stream = self._sync.chat.completions.create(**params)
        except Exception as exc:
            raise self._map_error(exc) from exc

        for chunk in stream:
            delta = chunk.choices[0].delta.content or ""
            if delta:
                yield StreamChunk(delta=delta)
        yield StreamChunk(delta="", is_final=True)

    # ------------------------------------------------------------------
    # Async
    # ------------------------------------------------------------------

    async def _acall(
        self,
        messages: list[Message],
        model: str,
        max_tokens: int,
        temperature: float,
        **kwargs: Any,
    ) -> CompletionResponse:
        params = self._build_params(messages, model, max_tokens, temperature)
        try:
            raw = await self._async.chat.completions.create(**params)
        except Exception as exc:
            raise self._map_error(exc) from exc
        return self._parse_response(raw, model)

    async def _async_stream(
        self,
        messages: list[Message],
        model: str,
        max_tokens: int,
        temperature: float,
        **kwargs: Any,
    ) -> AsyncIterator[StreamChunk]:
        params = {
            **self._build_params(messages, model, max_tokens, temperature),
            "stream": True,
        }
        try:
            stream = await self._async.chat.completions.create(**params)
        except Exception as exc:
            raise self._map_error(exc) from exc

        async for chunk in stream:
            delta = chunk.choices[0].delta.content or ""
            if delta:
                yield StreamChunk(delta=delta)
        yield StreamChunk(delta="", is_final=True)

    # ------------------------------------------------------------------
    # Token counting
    # ------------------------------------------------------------------

    def count_tokens(self, messages: list[Message]) -> int:
        return sum(len(self._enc.encode(m.content)) for m in messages)

    def count_response_tokens(self, text: str) -> int:
        return len(self._enc.encode(text))
