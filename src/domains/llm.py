"""
LLM Domain Layer
Pure data types, configuration dataclasses, and the unified LLM error
hierarchy.  These have zero infrastructure dependencies — they are safe to
import from anywhere (domain, application, or infrastructure).
"""

from dataclasses import dataclass
from enum import Enum
from typing import Any


# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Message:
    """A single conversation turn."""

    role: str   # "system" | "user" | "assistant"
    content: str


@dataclass(frozen=True)
class CompletionResponse:
    """Completed (non-streaming) response from the model."""

    model: str
    content: str
    input_tokens: int
    output_tokens: int


@dataclass
class ThinkingDelta:
    """
    One delta of internal reasoning/thinking text from the model.

    This is streamed *before* the final text response in models that support
    extended thinking (Claude Sonnet/Opus via LiteLLM).

    Gemini's thinking is opaque in the public API — this type is not used for Gemini.
    """

    thinking: str
    is_final: bool = False


@dataclass
class StreamChunk:
    """
    One delta chunk from a streaming response.

    For providers that support extended thinking (Claude via LiteLLM), the
    ``thinking_delta`` field carries the model's internal reasoning text.
    Callers can display this in a collapsible section before the final text.

    Attributes
    ----------
    delta:
        The text delta for the final response.
    thinking_delta:
        The thinking/reasoning delta (only set when the provider streams thinking).
    is_final:
        True for the last chunk of the stream.
    """

    delta: str = ""
    thinking_delta: str = ""
    is_final: bool = False


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class LLMError(Exception):
    """Base error for all LLM client failures."""


class LLMAuthError(LLMError):
    """Invalid or missing API key."""


class LLMRateLimitError(LLMError):
    """Rate limit exceeded — safe to retry with backoff."""


class LLMConnectionError(LLMError):
    """Network-level failure reaching the endpoint."""


class LLMModelError(LLMError):
    """The model returned an error response."""


# ---------------------------------------------------------------------------
# Error mapping helper
# ---------------------------------------------------------------------------


def map_llm_error(exc: Exception) -> LLMError:
    """
    Translate a provider-specific exception into the typed LLMError hierarchy.

    Compatible with both LiteLLM exceptions (LLMClient) and google.genai
    exceptions (GeminiClient).
    """
    cls_name = type(exc).__name__.lower()
    msg = str(exc).lower()

    if any(k in cls_name or k in msg for k in ("auth", "401", "api key")):
        return LLMAuthError(f"Authentication failed: {exc}")
    if any(k in cls_name or k in msg for k in ("rate", "ratelimit", "429", "overload", "exhaust", "resourcelimit")):
        return LLMRateLimitError(f"Rate limit exceeded: {exc}")
    if any(k in msg for k in ("connection", "timeout", "network", "unavailable")):
        return LLMConnectionError(f"Connection error: {exc}")
    return LLMModelError(f"Model error: {exc}")


# ---------------------------------------------------------------------------
# Thinking levels
# ---------------------------------------------------------------------------


class ThinkingLevel(Enum):
    """
    Controls how much intermediate reasoning the model performs before
    returning a final answer.

    Used by GeminiClient and passed to the Gemini GenerateContentConfig API.

    Values mirror the Gemini API ThinkingConfig levels.
    """

    OFF = "off"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class ClaudeThinkingEffort(Enum):
    """
    Controls how much extended thinking Claude uses before responding.

    Used by AnthropicClient via the ``thinking`` parameter in the request body.
    Requires Opus 4.6 or Sonnet 4.6.

    Values map to the ``thinking: {type: "adaptive", effort: "..."}`` body
    field accepted by the Anthropic-compatible OpenAI proxy endpoint.
    """

    MAX = "max"       # Opus only — unlimited thinking depth
    HIGH = "high"     # Default — always thinks deeply
    MEDIUM = "medium" # Moderate thinking, may skip for simple queries
    LOW = "low"       # Minimises thinking, skips for simple queries
