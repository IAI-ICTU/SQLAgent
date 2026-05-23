from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.db import get_session
from src.auth.deps import current_user
from src.auth.models import User
from src.services.model_providers import (
    ModelProviderError,
    delete_provider_key,
    save_provider_key,
    set_enabled_models,
    set_provider_mode,
    settings_payload,
    test_provider_key,
)

router = APIRouter(prefix="/api/model-providers", tags=["model-providers"])

ProviderMode = Literal["direct", "openrouter"]
Provider = Literal["openai", "anthropic", "google_genai", "openrouter"]


class ModeIn(BaseModel):
    provider_mode: ProviderMode = Field(alias="providerMode")

    model_config = {"populate_by_name": True}


class ProviderKeyIn(BaseModel):
    api_key: str = Field(alias="apiKey", min_length=1, max_length=4096)

    model_config = {"populate_by_name": True}


class PreferencesIn(BaseModel):
    enabled_model_values: list[str] = Field(alias="enabledModelValues", default_factory=list)

    model_config = {"populate_by_name": True}


def _bad_request(exc: Exception) -> HTTPException:
    return HTTPException(status_code=400, detail=str(exc))


@router.get("")
async def get_model_provider_settings(
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    return await settings_payload(db, user)


@router.put("/mode")
async def update_provider_mode(
    payload: ModeIn,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    try:
        await set_provider_mode(db, user, payload.provider_mode)
        await db.commit()
        return await settings_payload(db, user)
    except ModelProviderError as exc:
        await db.rollback()
        raise _bad_request(exc) from exc


@router.put("/preferences")
async def update_model_preferences(
    payload: PreferencesIn,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    try:
        await set_enabled_models(db, user, payload.enabled_model_values)
        await db.commit()
        return await settings_payload(db, user)
    except ModelProviderError as exc:
        await db.rollback()
        raise _bad_request(exc) from exc


@router.put("/{provider}/key")
async def update_provider_key(
    provider: Provider,
    payload: ProviderKeyIn,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    try:
        await save_provider_key(db, user, provider, payload.api_key)
        await db.commit()
        return await settings_payload(db, user)
    except ModelProviderError as exc:
        await db.rollback()
        raise _bad_request(exc) from exc


@router.delete("/{provider}/key")
async def remove_provider_key(
    provider: Provider,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    try:
        await delete_provider_key(db, user, provider)
        await db.commit()
        return await settings_payload(db, user)
    except ModelProviderError as exc:
        await db.rollback()
        raise _bad_request(exc) from exc


@router.post("/{provider}/test")
async def test_model_provider_key(
    provider: Provider,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
):
    try:
        result = await test_provider_key(db, user, provider)
        await db.commit()
        return result
    except ModelProviderError as exc:
        await db.rollback()
        raise _bad_request(exc) from exc
