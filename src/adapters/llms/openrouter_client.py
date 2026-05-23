"""
OpenRouter API client — third-party provider independent of Anthropic/LiteLLM.

Usage::

    from src.llm import OpenRouterClient, OpenRouterConfig

    config = OpenRouterConfig(api_key="sk-or-...")
    client = OpenRouterClient(config)

    resp = await client.acall([Message(role="user", content="Hello")])
    print(resp.content)
"""
import json
import logging
from dataclasses import dataclass, field
from typing import Any, AsyncIterator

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
class OpenRouterConfig:
    """
    Configuration for the OpenRouter client.

    Parameters
    ----------
    api_key:
        OpenRouter API key (``OPENROUTER_API_KEY`` env var is checked as
        fallback when not set explicitly).
    base_url:
        OpenRouter endpoint. Defaults to the standard OpenRouter v1 URL.
    model:
        Model identifier. Defaults to ``"deepseek/deepseek-v3.2"``.
    max_tokens:
        Maximum tokens in the response. Defaults to 16000.
    temperature:
        Sampling temperature. Defaults to 0.7.
    """

    api_key: str = field(default_factory=lambda: os.environ.get("OPENROUTER_API_KEY", ""))
    base_url: str = "https://openrouter.ai/api/v1"
    model: str = "deepseek/deepseek-v3.2"
    max_tokens: int = 16000
    temperature: float = 0.7

    def __post_init__(self) -> None:
        if not self.api_key:
            raise LLMError("OpenRouter API key is required. Set OPENROUTER_API_KEY env var or pass api_key to OpenRouterConfig.")


# ---------------------------------------------------------------------------
# Client
# ---------------------------------------------------------------------------


class OpenRouterClient(LLMClient):
    """
    OpenAI-API-compatible client for OpenRouter.

    Key behaviours
    --------------
    * **Reasoning always enabled** — ``extra_body={"reasoning": {"enabled": True}}``
      is injected on every call so the model returns structured thinking tokens.
    * **Supported call parameters** — only ``max_tokens`` and ``temperature`` are
      forwarded to the API; all other LLMClient fields are silently ignored.
    * **Thinking extracted** — if the model emits a ``<reasoning>`` block in its
      output text it is stripped and placed in the response metadata so callers
      can surface it independently.
    """

    def __init__(self, config: OpenRouterConfig) -> None:
        super().__init__()
        self._config = config
        self._sync = openai.OpenAI(api_key=config.api_key, base_url=config.base_url)
        self._async = openai.AsyncOpenAI(api_key=config.api_key, base_url=config.base_url)
        self._enc = tiktoken.encoding_for_model("gpt-4o")

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @property
    def _default_model(self) -> str:
        return "deepseek/deepseek-v3.2"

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
            "extra_body": {"reasoning": {"enabled": True}},
        }

    def _parse_response(self, raw: Any, model: str) -> CompletionResponse:
        """
        Normalize response:
        - OpenRouter DeepSeek: reasoning nằm ở field riêng
        - Claude-style: reasoning nằm trong <reasoning> tag (fallback)
        """

        msg = raw.choices[0].message
        content = msg.content or ""

        # -------------------------
        # 1. Extract reasoning
        # -------------------------
        reasoning_parts: list[str] = []

        # reasoning_details (structured)
        if getattr(msg, "reasoning_details", None):
            reasoning_parts = [
                r.get("text", "")
                for r in msg.reasoning_details
                if r.get("text")
            ]

        # fallback: reasoning (string)
        elif getattr(msg, "reasoning", None):
            reasoning_parts = [msg.reasoning]

        # fallback nữa: parse <reasoning> tag (Claude-style)
        else:
            import re
            matches = re.findall(r"<reasoning>(.*?)</reasoning>", content, re.DOTALL)
            reasoning_parts = matches
            content = re.sub(r"<reasoning>.*?</reasoning>", "", content, flags=re.DOTALL)

        thinking_str = "\n".join(reasoning_parts).strip()
        text_str = content.strip()

        # -------------------------
        # 2. Build final content
        # -------------------------
        if thinking_str:
            final_content = f"<think>\n{thinking_str}\n</think>\n\n{text_str}"
        else:
            final_content = text_str

        # -------------------------
        # 3. Usage (fix reasoning tokens)
        # -------------------------
        usage = raw.usage

        prompt_tokens = getattr(usage, "prompt_tokens", 0) or 0
        completion_tokens = getattr(usage, "completion_tokens", 0) or 0

        # 👇 DeepSeek reasoning nằm trong completion_tokens_details
        reasoning_tokens = 0
        if hasattr(usage, "completion_tokens_details") and usage.completion_tokens_details:
            reasoning_tokens = getattr(
                usage.completion_tokens_details, "reasoning_tokens", 0
            ) or 0

        return CompletionResponse(
            model=model,
            content=final_content,
            input_tokens=prompt_tokens,
            output_tokens=completion_tokens + reasoning_tokens,
        )

    def _map_error(self, exc: Exception) -> LLMError:
        msg = str(exc).lower()
        if any(k in type(exc).__name__.lower() or k in msg for k in ("auth", "401", "api key", "invalid")):
            return LLMAuthError(f"OpenRouter auth error: {exc}")
        if any(k in msg for k in ("rate", "429", "overload", "exhaust")):
            return LLMRateLimitError(f"OpenRouter rate limit: {exc}")
        if any(k in msg for k in ("connection", "timeout", "network", "unavailable")):
            return LLMConnectionError(f"OpenRouter connection error: {exc}")
        return LLMModelError(f"OpenRouter model error: {exc}")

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
        raw = None
        for attempt in range(2):
            try:
                raw = self._sync.chat.completions.create(**params)
            except json.JSONDecodeError as exc:
                raw_text = raw.text if raw is not None and hasattr(raw, "text") else None
                logger.warning(
                    "[OpenRouter] JSONDecodeError attempt %d: %s | raw[:]=%r",
                    attempt + 1, exc, (raw_text or "")[:],
                )
                if attempt == 0:
                    continue  # retry once on JSONDecodeError
                raise self._map_error(exc) from exc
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
    ) -> AsyncIterator[StreamChunk]:
        params = {**self._build_params(messages, model, max_tokens, temperature), "stream": True}
        thinking_buf: list[str] = []
        in_thinking = False
        tag_buf = ""

        try:
            stream = self._sync.chat.completions.create(**params)
        except Exception as exc:
            raise self._map_error(exc) from exc

        for chunk in stream:
            delta = chunk.choices[0].delta.content or ""
            if not delta:
                continue

            # Track thinking tags character by character
            tag_buf += delta
            output = ""
            i = 0

            while i < len(tag_buf):
                if tag_buf[i:i+10] == "<reasoning>" and not in_thinking:
                    in_thinking = True
                    tag_buf = tag_buf[i+10:]
                    i = 0
                elif tag_buf[i:i+11] == "</reasoning>" and in_thinking:
                    in_thinking = False
                    thinking_buf.append(tag_buf[:i])
                    tag_buf = tag_buf[i+11:]
                    i = 0
                else:
                    i += 1

            if not in_thinking and tag_buf:
                # No unclosed tag — safe to emit as text
                if "<reasoning>" in tag_buf or "</reasoning>" in tag_buf:
                    # Partial tag — hold buffer
                    pass
                else:
                    output = tag_buf
                    tag_buf = ""

            yield StreamChunk(
                delta=output,
                thinking_delta="".join(thinking_buf),
            )

        # Flush any remaining buffer
        if tag_buf.strip():
            yield StreamChunk(delta=tag_buf.strip(), thinking_delta="".join(thinking_buf))
        yield StreamChunk(delta="", thinking_delta="".join(thinking_buf), is_final=True)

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
        params = {**self._build_params(messages, model, max_tokens, temperature), "stream": True}
        thinking_buf: list[str] = []
        tag_buf = ""
        in_thinking = False

        try:
            stream = await self._async.chat.completions.create(**params)
        except Exception as exc:
            raise self._map_error(exc) from exc

        async for chunk in stream:
            delta = chunk.choices[0].delta.content or ""
            if not delta:
                continue

            tag_buf += delta
            output = ""
            i = 0

            while i < len(tag_buf):
                if tag_buf[i:i+10] == "<reasoning>" and not in_thinking:
                    in_thinking = True
                    tag_buf = tag_buf[i+10:]
                    i = 0
                elif tag_buf[i:i+11] == "</reasoning>" and in_thinking:
                    in_thinking = False
                    thinking_buf.append(tag_buf[:i])
                    tag_buf = tag_buf[i+11:]
                    i = 0
                else:
                    i += 1

            if not in_thinking and tag_buf:
                if "<reasoning>" in tag_buf or "</reasoning>" in tag_buf:
                    pass
                else:
                    output = tag_buf
                    tag_buf = ""

            yield StreamChunk(delta=output, thinking_delta="".join(thinking_buf))

        if tag_buf.strip():
            yield StreamChunk(delta=tag_buf.strip(), thinking_delta="".join(thinking_buf))
        yield StreamChunk(delta="", thinking_delta="".join(thinking_buf), is_final=True)

    # ------------------------------------------------------------------
    # Token counting (sync only)
    # ------------------------------------------------------------------

    def count_tokens(self, messages: list[Message]) -> int:
        return sum(len(self._enc.encode(m.content)) for m in messages)

    def count_response_tokens(self, text: str) -> int:
        return len(self._enc.encode(text))
