from __future__ import annotations

import logging
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterator, Mapping, Sequence

import langsmith as ls
from langchain_core.tracers.langchain import wait_for_all_tracers
from langsmith import Client

from src.core.configs import config

logger = logging.getLogger(__name__)


def langsmith_is_enabled() -> bool:
    return config.LANGSMITH_TRACING and bool(config.LANGSMITH_API_KEY)


def get_langsmith_project(kind: str = "app") -> str | None:
    if kind == "benchmark" and config.LANGSMITH_BENCHMARK_PROJECT:
        return config.LANGSMITH_BENCHMARK_PROJECT
    return config.LANGSMITH_PROJECT or None


def merge_tags(*groups: Sequence[str] | None) -> list[str]:
    merged: list[str] = []
    seen: set[str] = set()
    for group in groups:
        for tag in group or []:
            value = str(tag).strip()
            if not value or value in seen:
                continue
            merged.append(value)
            seen.add(value)
    return merged


def merge_metadata(*parts: Mapping[str, Any] | None) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    for part in parts:
        if not part:
            continue
        for key, value in part.items():
            if value is None:
                continue
            merged[str(key)] = _normalize_metadata_value(value)
    return merged


def build_runnable_config(
    *,
    run_name: str,
    tags: Sequence[str] | None = None,
    metadata: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    config_dict: dict[str, Any] = {"run_name": run_name}
    clean_tags = merge_tags(tags)
    clean_metadata = merge_metadata(metadata)
    if clean_tags:
        config_dict["tags"] = clean_tags
    if clean_metadata:
        config_dict["metadata"] = clean_metadata
    return config_dict


@contextmanager
def langsmith_trace(
    *,
    project_name: str | None = None,
    enabled: bool | None = None,
) -> Iterator[None]:
    active = langsmith_is_enabled() if enabled is None else enabled
    if not active:
        yield
        return

    kwargs: dict[str, Any] = {"enabled": True}
    if project_name:
        kwargs["project_name"] = project_name

    with ls.tracing_context(**kwargs):
        yield


def flush_observability() -> None:
    if not langsmith_is_enabled():
        return

    try:
        wait_for_all_tracers()
    except Exception as exc:
        logger.warning("wait_for_all_tracers failed: %s", exc)

    client = _get_langsmith_client()
    if client is None:
        return

    try:
        client.flush()
    except Exception as exc:
        logger.warning("LangSmith flush failed: %s", exc)


@lru_cache(maxsize=1)
def _get_langsmith_client() -> Client | None:
    if not langsmith_is_enabled():
        return None

    kwargs: dict[str, Any] = {}
    if config.LANGSMITH_API_KEY:
        kwargs["api_key"] = config.LANGSMITH_API_KEY
    if config.LANGSMITH_ENDPOINT:
        kwargs["api_url"] = config.LANGSMITH_ENDPOINT
    if config.LANGSMITH_WORKSPACE_ID:
        kwargs["workspace_id"] = config.LANGSMITH_WORKSPACE_ID

    try:
        return Client(**kwargs)
    except Exception as exc:
        logger.warning("Failed to initialize LangSmith client: %s", exc)
        return None


def _normalize_metadata_value(value: Any) -> Any:
    if isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, Mapping):
        return {str(key): _normalize_metadata_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_normalize_metadata_value(item) for item in value]
    return str(value)

