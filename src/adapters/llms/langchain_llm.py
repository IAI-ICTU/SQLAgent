from __future__ import annotations

import os
from typing import Any

from langchain_openai import ChatOpenAI

from src.core.configs import llm_config

# Rate-limit / transient-error retry budget for upstream provider SDKs.
# Default 5 retries (vs SDK default 2) gives ~30s headroom on 429 episodes
# at exponential backoff, which covers most Tier 1 OpenAI rate-limit windows.
# Override via env if benchmark gets too slow waiting on 429s.
LLM_MAX_RETRIES = int(os.environ.get("LLM_MAX_RETRIES", "5"))


class LLMProviderRuntimeError(RuntimeError):
    pass


def build_langchain_chat_model(
    *,
    provider: str,
    model: str,
    api_key: str,
    temperature: float = 0.1,
    max_tokens: int | None = None,
) -> Any:
    """Build a LangChain chat model for the selected provider.

    Imports for optional provider packages are intentionally lazy so unit tests
    and OpenAI-only deployments do not fail at import time before dependencies
    are installed.

    All providers that support ``max_retries`` get ``LLM_MAX_RETRIES`` so we
    gracefully survive transient 429 / 5xx without crashing a benchmark mid-run.
    """
    provider = (provider or "openai").strip().lower()
    model = (model or "").strip()
    if not model:
        raise LLMProviderRuntimeError("model is required")
    if not api_key:
        raise LLMProviderRuntimeError(f"missing API key for provider {provider}")

    if provider == "openai":
        kwargs: dict[str, Any] = {
            "model": model,
            "api_key": api_key,
            "base_url": llm_config.openai_base_url,
            "temperature": temperature,
            "max_retries": LLM_MAX_RETRIES,
        }
        if max_tokens is not None:
            kwargs["max_tokens"] = max_tokens
        return ChatOpenAI(**kwargs)

    if provider == "anthropic":
        try:
            from langchain_anthropic import ChatAnthropic
        except ImportError as exc:
            raise LLMProviderRuntimeError(
                "Anthropic models require the langchain-anthropic package."
            ) from exc
        kwargs = {
            "model": model,
            "api_key": api_key,
            "temperature": temperature,
            "max_retries": LLM_MAX_RETRIES,
        }
        if max_tokens is not None:
            kwargs["max_tokens"] = max_tokens
        return ChatAnthropic(**kwargs)

    if provider == "google_genai":
        try:
            from langchain_google_genai import ChatGoogleGenerativeAI
        except ImportError as exc:
            raise LLMProviderRuntimeError(
                "Gemini models require the langchain-google-genai package."
            ) from exc
        # langchain-google-genai uses its own internal retry mechanism and does
        # NOT accept max_retries as a constructor kwarg — leave default behavior.
        kwargs = {
            "model": model,
            "api_key": api_key,
            "temperature": temperature,
        }
        if max_tokens is not None:
            kwargs["max_tokens"] = max_tokens
        return ChatGoogleGenerativeAI(**kwargs)

    if provider == "openrouter":
        try:
            from langchain_openrouter import ChatOpenRouter
        except ImportError as exc:
            raise LLMProviderRuntimeError(
                "OpenRouter models require the langchain-openrouter package."
            ) from exc
        kwargs = {
            "model": model,
            "api_key": api_key,
            "temperature": temperature,
            "max_retries": LLM_MAX_RETRIES,
        }
        if llm_config.openrouter_base_url:
            kwargs["base_url"] = llm_config.openrouter_base_url
        if max_tokens is not None:
            kwargs["max_tokens"] = max_tokens
        return ChatOpenRouter(**kwargs)

    raise LLMProviderRuntimeError(f"unsupported LLM provider: {provider}")
