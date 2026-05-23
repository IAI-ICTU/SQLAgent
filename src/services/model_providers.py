from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from src.adapters.llms.langchain_llm import build_langchain_chat_model
from src.auth.crypto import decrypt, encrypt
from src.auth.models import User, UserModelProviderKey
from src.core.configs import llm_config
from src.services.model_registry import (
    AGENT_KEYS,
    DIRECT_MODE,
    OPENROUTER_MODE,
    ModelRegistryError,
    ProviderMode,
    default_enabled_model_values,
    model_registry_payload,
    normalize_provider_mode,
    providers_for_mode,
    recommendations_for_mode,
    registry_for_mode,
    resolve_model_ref,
    validate_enabled_model_values,
)

PROVIDER_LABELS: dict[str, str] = {
    "openai": "OpenAI",
    "anthropic": "Anthropic Claude",
    "google_genai": "Google Gemini",
    "openrouter": "OpenRouter",
}
ALL_PROVIDERS: tuple[str, ...] = ("openai", "anthropic", "google_genai", "openrouter")


class ModelProviderError(ValueError):
    pass


@dataclass(frozen=True)
class RuntimeModelConfig:
    model_ref: str
    provider_mode: ProviderMode
    provider: str
    provider_model_id: str
    api_key: str
    key_source: str


def env_key_for_provider(provider: str) -> str:
    if provider == "openai":
        return llm_config.openai_api_key
    if provider == "anthropic":
        return llm_config.anthropic_api_key
    if provider == "google_genai":
        return llm_config.google_api_key
    if provider == "openrouter":
        return llm_config.openrouter_api_key
    return ""


def normalize_provider(provider: str) -> str:
    value = (provider or "").strip().lower()
    if value not in ALL_PROVIDERS:
        raise ModelProviderError(f"unsupported provider: {provider}")
    return value


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _mode_from_user(user: User) -> ProviderMode:
    try:
        return normalize_provider_mode(getattr(user, "model_provider_mode", None))
    except ModelRegistryError as exc:
        raise ModelProviderError(str(exc)) from exc


def _preferences_map(user: User) -> dict[str, list[str]]:
    raw = getattr(user, "model_preferences_json", None)
    if not isinstance(raw, dict):
        return {}
    out: dict[str, list[str]] = {}
    for mode in (DIRECT_MODE, OPENROUTER_MODE):
        values = raw.get(mode)
        if isinstance(values, list):
            out[mode] = [str(value) for value in values if str(value).strip()]
    return out


def enabled_models_for_user(user: User, mode: str | None = None) -> list[str]:
    normalized_mode = normalize_provider_mode(mode or getattr(user, "model_provider_mode", None))
    prefs = _preferences_map(user)
    values = prefs.get(normalized_mode)
    if values is None:
        return default_enabled_model_values(normalized_mode)
    try:
        return validate_enabled_model_values(values, provider_mode=normalized_mode)
    except ModelRegistryError:
        return default_enabled_model_values(normalized_mode)


async def _get_user_key_row(db: AsyncSession, user_id: str, provider: str) -> UserModelProviderKey | None:
    try:
        return (
            await db.execute(
                select(UserModelProviderKey).where(
                    UserModelProviderKey.user_id == user_id,
                    UserModelProviderKey.provider == provider,
                )
            )
        ).scalar_one_or_none()
    except SQLAlchemyError as exc:
        if _is_missing_provider_table(exc):
            await db.rollback()
            return None
        raise


async def _list_user_key_rows(db: AsyncSession, user_id: str) -> list[UserModelProviderKey]:
    try:
        return list(
            (
                await db.execute(select(UserModelProviderKey).where(UserModelProviderKey.user_id == user_id))
            ).scalars()
        )
    except SQLAlchemyError as exc:
        if _is_missing_provider_table(exc):
            await db.rollback()
            return []
        raise


def _is_missing_provider_table(exc: Exception) -> bool:
    text = str(exc).lower()
    return "user_model_provider_keys" in text and (
        "does not exist" in text or "undefinedtable" in text or "undefined table" in text
    )


async def _user_key_for_provider(db: AsyncSession, user_id: str, provider: str) -> tuple[str, str]:
    row = await _get_user_key_row(db, user_id, provider)
    if row is not None and row.api_key_enc:
        return decrypt(row.api_key_enc), "user"
    env_key = env_key_for_provider(provider)
    if env_key:
        return env_key, "env"
    return "", "none"


async def settings_payload(db: AsyncSession, user: User) -> dict[str, Any]:
    mode = _mode_from_user(user)
    allowed = providers_for_mode(mode)
    key_rows = {row.provider: row for row in await _list_user_key_rows(db, user.id)}
    providers = []
    for provider in ALL_PROVIDERS:
        row = key_rows.get(provider)
        env_configured = bool(env_key_for_provider(provider))
        providers.append({
            "provider": provider,
            "label": PROVIDER_LABELS.get(provider, provider),
            "allowedInMode": provider in allowed,
            "configured": bool(row) or env_configured,
            "source": "user" if row else ("env" if env_configured else "none"),
            "status": row.status if row else ("env" if env_configured else "missing"),
            "lastTestedAt": row.last_tested_at.isoformat() if row and row.last_tested_at else None,
        })
    return {
        "providerMode": mode,
        "providers": providers,
        "modelRegistry": model_registry_payload(mode),
        "enabledModelValues": enabled_models_for_user(user, mode),
        "recommendations": recommendations_for_mode(mode),
    }


async def set_provider_mode(db: AsyncSession, user: User, mode: str) -> None:
    normalized = normalize_provider_mode(mode)
    user.model_provider_mode = normalized
    user.updated_at = _utcnow()
    prefs = _preferences_map(user)
    current_values = prefs.get(normalized)
    if current_values is not None:
        prefs[normalized] = validate_enabled_model_values(current_values, provider_mode=normalized)
    user.model_preferences_json = prefs or None
    await db.flush()


def _assert_provider_allowed(provider: str, mode: str) -> None:
    allowed = providers_for_mode(mode)
    if provider not in allowed:
        if mode == OPENROUTER_MODE:
            raise ModelProviderError("OpenRouter mode only allows OpenRouter provider keys.")
        raise ModelProviderError("Direct provider mode does not allow OpenRouter keys.")


async def save_provider_key(db: AsyncSession, user: User, provider: str, api_key: str) -> UserModelProviderKey:
    normalized_provider = normalize_provider(provider)
    mode = _mode_from_user(user)
    _assert_provider_allowed(normalized_provider, mode)
    cleaned = (api_key or "").strip()
    if not cleaned:
        raise ModelProviderError("api key is required")

    row = await _get_user_key_row(db, user.id, normalized_provider)
    now = _utcnow()
    if row is None:
        row = UserModelProviderKey(
            user_id=user.id,
            provider=normalized_provider,
            api_key_enc=encrypt(cleaned),
            status="saved",
            created_at=now,
            updated_at=now,
        )
        db.add(row)
    else:
        row.api_key_enc = encrypt(cleaned)
        row.status = "saved"
        row.updated_at = now
    await db.flush()
    return row


async def delete_provider_key(db: AsyncSession, user: User, provider: str) -> None:
    normalized_provider = normalize_provider(provider)
    row = await _get_user_key_row(db, user.id, normalized_provider)
    if row is not None:
        await db.delete(row)
        await db.flush()


async def set_enabled_models(db: AsyncSession, user: User, values: list[str]) -> list[str]:
    mode = _mode_from_user(user)
    try:
        cleaned = validate_enabled_model_values(values, provider_mode=mode)
    except ModelRegistryError as exc:
        raise ModelProviderError(str(exc)) from exc
    prefs = _preferences_map(user)
    prefs[mode] = cleaned
    user.model_preferences_json = prefs
    user.updated_at = _utcnow()
    await db.flush()
    return cleaned


async def resolve_runtime_model(
    db: AsyncSession,
    user: User | str,
    *,
    model_ref: str | None = None,
    task: str | None = None,
    allow_unregistered_openai: bool = False,
) -> RuntimeModelConfig:
    user_obj: User | None
    if isinstance(user, User):
        user_obj = user
    else:
        user_obj = await db.get(User, user)
    if user_obj is None:
        raise ModelProviderError("user not found")

    mode = _mode_from_user(user_obj)
    task_key = task if task in AGENT_KEYS else "orchestrator"
    selected_ref = model_ref or recommendations_for_mode(mode)[task_key]  # type: ignore[index]
    try:
        resolved = resolve_model_ref(selected_ref, provider_mode=mode)
    except ModelRegistryError as exc:
        raise ModelProviderError(str(exc)) from exc

    is_allowed_legacy_openai = (
        allow_unregistered_openai
        and mode == DIRECT_MODE
        and resolved.provider == "openai"
    )
    if not is_allowed_legacy_openai and resolved.value not in {record.value for record in registry_for_mode(mode)}:
        raise ModelProviderError(f"unsupported model: {selected_ref}")

    api_key, source = await _user_key_for_provider(db, user_obj.id, resolved.provider)
    if not api_key:
        raise ModelProviderError(
            f"Missing API key for provider {resolved.provider}. Add it in Settings."
        )

    return RuntimeModelConfig(
        model_ref=resolved.value,
        provider_mode=mode,
        provider=resolved.provider,
        provider_model_id=resolved.provider_model_id,
        api_key=api_key,
        key_source=source,
    )


def resolve_env_runtime_model(
    *,
    model_ref: str | None = None,
    provider_mode: str | None = None,
    task: str | None = None,
) -> RuntimeModelConfig:
    mode = normalize_provider_mode(provider_mode or (OPENROUTER_MODE if str(model_ref or "").startswith("openrouter:") else DIRECT_MODE))
    task_key = task if task in AGENT_KEYS else "orchestrator"
    selected_ref = model_ref or recommendations_for_mode(mode)[task_key]  # type: ignore[index]
    try:
        resolved = resolve_model_ref(selected_ref, provider_mode=mode)
    except ModelRegistryError as exc:
        raise ModelProviderError(str(exc)) from exc
    api_key = env_key_for_provider(resolved.provider)
    if not api_key:
        raise ModelProviderError(f"Missing API key for provider {resolved.provider}.")
    return RuntimeModelConfig(
        model_ref=resolved.value,
        provider_mode=mode,
        provider=resolved.provider,
        provider_model_id=resolved.provider_model_id,
        api_key=api_key,
        key_source="env",
    )


async def build_user_chat_model(
    db: AsyncSession,
    user: User | str,
    *,
    model_ref: str | None = None,
    task: str | None = None,
    temperature: float = 0.1,
    max_tokens: int | None = None,
    allow_unregistered_openai: bool = False,
) -> Any:
    runtime = await resolve_runtime_model(
        db,
        user,
        model_ref=model_ref,
        task=task,
        allow_unregistered_openai=allow_unregistered_openai,
    )
    return build_langchain_chat_model(
        provider=runtime.provider,
        model=runtime.provider_model_id,
        api_key=runtime.api_key,
        temperature=temperature,
        max_tokens=max_tokens,
    )


def build_env_chat_model(
    *,
    model_ref: str | None = None,
    provider_mode: str | None = None,
    task: str | None = None,
    temperature: float = 0.1,
    max_tokens: int | None = None,
) -> Any:
    runtime = resolve_env_runtime_model(model_ref=model_ref, provider_mode=provider_mode, task=task)
    return build_langchain_chat_model(
        provider=runtime.provider,
        model=runtime.provider_model_id,
        api_key=runtime.api_key,
        temperature=temperature,
        max_tokens=max_tokens,
    )


async def test_provider_key(db: AsyncSession, user: User, provider: str) -> dict[str, Any]:
    normalized_provider = normalize_provider(provider)
    mode = _mode_from_user(user)
    _assert_provider_allowed(normalized_provider, mode)
    api_key, source = await _user_key_for_provider(db, user.id, normalized_provider)
    if not api_key:
        raise ModelProviderError(f"Missing API key for provider {normalized_provider}.")

    test_model_by_provider = {
        "openai": "gpt-4o-mini",
        "anthropic": "claude-haiku-4-5-20251001",
        "google_genai": "gemini-2.5-flash-lite",
        "openrouter": "openai/gpt-4o-mini",
    }
    try:
        llm = build_langchain_chat_model(
            provider=normalized_provider,
            model=test_model_by_provider[normalized_provider],
            api_key=api_key,
            temperature=0.0,
            max_tokens=20,
        )
        response = await llm.ainvoke("Reply with ok.")
        ok = bool(getattr(response, "content", ""))
    except Exception as exc:
        row = await _get_user_key_row(db, user.id, normalized_provider)
        if row is not None:
            row.status = "error"
            row.last_tested_at = _utcnow()
            row.updated_at = row.last_tested_at
            await db.flush()
        return {"ok": False, "source": source, "error": f"{type(exc).__name__}: {exc}"}

    row = await _get_user_key_row(db, user.id, normalized_provider)
    if row is not None:
        row.status = "ready" if ok else "error"
        row.last_tested_at = _utcnow()
        row.updated_at = row.last_tested_at
        await db.flush()
    return {"ok": ok, "source": source}
