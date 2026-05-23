"""
LLM Client Hierarchy
~~~~~~~~~~~~~~~~~~~
Abstract base class and concrete implementations for calling LLM providers.

Import everything from this module — it is the single entry point::

    from src.llm import LLMClient, GeminiClient, Message

Quickstart
---------
    # Anthropic
    client = AnthropicClient(api_key="sk-...")
    resp = client.complete([Message("user", "Hello")])

    # Gemini
    client = GeminiClient()
    resp = client.complete([Message("user", "Hello")])

    # Swap providers — same interface
    from src.llm import AnthropicClient, GeminiClient
    clients = [AnthropicClient(...), GeminiClient()]
    for client in clients:
        print(client.complete([Message("user", "Hi")]).content)
"""

import abc
import logging
from collections.abc import AsyncGenerator, Generator
from typing import Any

from src.domains.llm import (
    CompletionResponse,
    LLMRateLimitError,
    Message,
    StreamChunk,
    map_llm_error,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Abstract base
# ---------------------------------------------------------------------------


class LLMClient(abc.ABC):
    """
    Abstract base for all LLM clients.

    Subclasses must implement the ``_call`` and ``_call_stream`` hooks.
    The base class provides:

    - Uniform public API: ``complete``, ``stream``, ``acomplete``, ``astream``.
    - Consistent parameter resolution: per-call ``model`` overrides config default.
    - ``complete`` / ``acomplete`` retry on ``LLMRateLimitError`` via tenacity.
    - ``stream`` / ``astream`` manual retry loop with key rotation (Gemini).
    - All exceptions translated to typed ``LLMError`` subclasses via ``map_llm_error``.

    Subclass responsibilities
    -------------------------
    _call(messages, model, max_tokens, temperature, **kwargs) -> CompletionResponse
        Make a single blocking completion request.

    _call_stream(messages, model, max_tokens, temperature, **kwargs) -> Iterable[StreamChunk]
        Yield streaming chunks from a single request.

    _get_retry_exc(exc: Exception) -> LLMError | None
        Return an LLMError subclass if ``exc`` should trigger retry,
        or None to raise immediately.  Default implementation uses
        ``map_llm_error`` and checks for ``LLMRateLimitError``.
    """

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def complete(
        self,
        messages: list[Message],
        *,
        model: str | None = None,
        max_tokens: int = 1024,
        temperature: float = 0.7,
        **kwargs: Any,
    ) -> CompletionResponse:
        """
        Blocking non-streaming completion.

        Parameters
        ----------
        messages:
            Conversation turns.
        model:
            Override the configured default model.
        max_tokens:
            Maximum output tokens.
        temperature:
            Sampling temperature.
        **kwargs:
            Forwarded to the subclass ``_call`` hook.
        """
        resolved = model or self._default_model
        return self._complete_with_retry(
            messages=messages,
            model=resolved,
            max_tokens=max_tokens,
            temperature=temperature,
            **kwargs,
        )

    def stream(
        self,
        messages: list[Message],
        *,
        model: str | None = None,
        max_tokens: int = 1024,
        temperature: float = 0.7,
        **kwargs: Any,
    ) -> Generator[StreamChunk, None, None]:
        """
        Blocking streaming completion.

        Yields ``StreamChunk`` objects; the last has ``is_final=True``.
        Subclasses that need retry logic (Gemini) should override
        ``_stream_with_retry`` instead of ``_call_stream``.
        """
        resolved = model or self._default_model
        yield from self._stream_with_retry(
            messages=messages,
            model=resolved,
            max_tokens=max_tokens,
            temperature=temperature,
            **kwargs,
        )

    async def acomplete(
        self,
        messages: list[Message],
        *,
        model: str | None = None,
        max_tokens: int = 1024,
        temperature: float = 0.7,
        **kwargs: Any,
    ) -> CompletionResponse:
        """Async non-streaming completion."""
        resolved = model or self._default_model
        return await self._acomplete_impl(
            messages=messages,
            model=resolved,
            max_tokens=max_tokens,
            temperature=temperature,
            **kwargs,
        )

    async def astream(
        self,
        messages: list[Message],
        *,
        model: str | None = None,
        max_tokens: int = 1024,
        temperature: float = 0.7,
        **kwargs: Any,
    ) -> AsyncGenerator[StreamChunk, None]:
        """Async streaming completion."""
        resolved = model or self._default_model
        async for chunk in self._astream_impl(
            messages=messages,
            model=resolved,
            max_tokens=max_tokens,
            temperature=temperature,
            **kwargs,
        ):
            yield chunk

    # ------------------------------------------------------------------
    # Properties subclasses must / may override
    # ------------------------------------------------------------------

    @property
    @abc.abstractmethod
    def _default_model(self) -> str:
        """Return the default model string (used when caller passes no model)."""
        ...  # pragma: no cover

    # ------------------------------------------------------------------
    # Retry hooks — override for custom retry behaviour
    # ------------------------------------------------------------------

    def _get_retry_exc(self, exc: Exception) -> LLMRateLimitError | None:
        """
        Return an LLMError subclass to retry on, or None to re-raise immediately.

        Override this in subclasses that need multi-key rotation (Gemini) to
        return ``None`` for all exceptions, delegating retry logic to
        ``_stream_with_retry``.
        """
        llm_exc = map_llm_error(exc)
        if isinstance(llm_exc, LLMRateLimitError):
            return llm_exc
        return None

    def _stream_with_retry(
        self,
        messages: list[Message],
        model: str,
        max_tokens: int,
        temperature: float,
        **kwargs: Any,
    ) -> Generator[StreamChunk, None, None]:
        """
        Default streaming retry: calls ``_call_stream`` once.
        Override in subclasses that need manual key rotation (Gemini).
        """
        yield from self._call_stream(messages, model, max_tokens, temperature, **kwargs)

    async def _acomplete_impl(
        self,
        messages: list[Message],
        model: str,
        max_tokens: int,
        temperature: float,
        **kwargs: Any,
    ) -> CompletionResponse:
        return await self._acall(messages, model, max_tokens, temperature, **kwargs)

    async def _astream_impl(
        self,
        messages: list[Message],
        model: str,
        max_tokens: int,
        temperature: float,
        **kwargs: Any,
    ) -> AsyncGenerator[StreamChunk, None]:
        return self._async_stream(messages, model, max_tokens, temperature, **kwargs)

    # ------------------------------------------------------------------
    # Abstract hooks — subclasses must implement
    # ------------------------------------------------------------------

    @abc.abstractmethod
    def _call(
        self,
        messages: list[Message],
        model: str,
        max_tokens: int,
        temperature: float,
        **kwargs: Any,
    ) -> CompletionResponse:
        """Make a single blocking completion call."""
        ...  # pragma: no cover

    @abc.abstractmethod
    def _call_stream(
        self,
        messages: list[Message],
        model: str,
        max_tokens: int,
        temperature: float,
        **kwargs: Any,
    ) -> Generator[StreamChunk, None, None]:
        """Yield streaming chunks from a single blocking request."""
        ...  # pragma: no cover

    @abc.abstractmethod
    async def _acall(
        self,
        messages: list[Message],
        model: str,
        max_tokens: int,
        temperature: float,
        **kwargs: Any,
    ) -> CompletionResponse:
        """Make a single async completion call."""
        ...  # pragma: no cover

    @abc.abstractmethod
    async def _async_stream(
        self,
        messages: list[Message],
        model: str,
        max_tokens: int,
        temperature: float,
        **kwargs: Any,
    ) -> AsyncGenerator[StreamChunk, None]:
        """Yield streaming chunks from a single async request."""
        ...  # pragma: no cover

    # ------------------------------------------------------------------
    # Retry wiring (tenacity)
    # ------------------------------------------------------------------

    def _complete_with_retry(
        self,
        messages: list[Message],
        model: str,
        max_tokens: int,
        temperature: float,
        **kwargs: Any,
    ) -> CompletionResponse:
        from tenacity import (
            retry,
            retry_if_exception_type,
            stop_after_attempt,
            wait_exponential,
        )

        @retry(
            retry=retry_if_exception_type(LLMRateLimitError),
            wait=wait_exponential(multiplier=1, min=2, max=30),
            stop=stop_after_attempt(3),
            reraise=True,
        )
        def _call_once() -> CompletionResponse:
            return self._call(messages, model, max_tokens, temperature, **kwargs)

        return _call_once()

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _iter_chunks(
        chunks: Any,
        is_final_fn: Any,
    ) -> Generator[StreamChunk, None, None]:
        """Yield StreamChunks; the last chunk is always marked is_final=True."""
        materialized = list(chunks)
        for i, chunk in enumerate(materialized):
            delta = getattr(chunk, "text", "") or ""
            is_final = is_final_fn(chunk) is not None
            yield StreamChunk(delta=delta, is_final=is_final or (i == len(materialized) - 1))
