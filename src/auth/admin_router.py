from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.admin_deps import require_admin
from src.auth.admin_service import (
    AdminError,
    CannotTargetSelf,
    InvalidRole,
    LastAdminError,
    UserNotFound,
    admin_reset_password,
    delete_user,
    get_user_detail,
    list_users,
    revoke_all_sessions,
    set_active,
    update_role,
)
from src.auth.db import get_session
from src.auth.models import User
from src.auth.passwords import PasswordPolicyError
from src.core.configs import config

router = APIRouter(prefix="/api/admin/users", tags=["admin"])


class UpdateRolePayload(BaseModel):
    role: str = Field(min_length=1, max_length=16)


class SetActivePayload(BaseModel):
    is_active: bool


class ResetPasswordPayload(BaseModel):
    password: str = Field(min_length=1, max_length=config.PASSWORD_MAX_LENGTH)


def _admin_error_to_http(exc: AdminError) -> HTTPException:
    if isinstance(exc, UserNotFound):
        return HTTPException(status.HTTP_404_NOT_FOUND, detail="user not found")
    if isinstance(exc, InvalidRole):
        return HTTPException(status.HTTP_400_BAD_REQUEST, detail=f"invalid role: {exc}")
    if isinstance(exc, CannotTargetSelf):
        return HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(exc))
    if isinstance(exc, LastAdminError):
        return HTTPException(status.HTTP_400_BAD_REQUEST, detail="must keep at least one active admin")
    return HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, detail="admin error")


def _iso(value) -> str | None:
    return value.isoformat() if value else None


def _serialize_list_item(user) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "role": user.role,
        "is_active": user.is_active,
        "has_password": user.has_password,
        "deactivated_at": _iso(user.deactivated_at),
        "created_at": _iso(user.created_at),
        "last_seen_at": _iso(user.last_seen_at),
    }


def _serialize_detail(user) -> dict:
    payload = _serialize_list_item(user)
    payload.update(
        avatar_url=user.avatar_url,
        updated_at=_iso(user.updated_at),
        oauth_providers=user.oauth_providers,
        active_session_count=user.active_session_count,
        connection_count=user.connection_count,
    )
    return payload


@router.get("")
async def list_endpoint(
    _: User = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
    search: str | None = Query(default=None, max_length=255),
    role: str | None = Query(default=None, pattern="^(admin|user)$"),
    status_filter: str | None = Query(default=None, alias="status", pattern="^(active|inactive)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(
        default=config.ADMIN_USERS_PAGE_SIZE_DEFAULT,
        ge=1,
        le=config.ADMIN_USERS_PAGE_SIZE_MAX,
    ),
) -> JSONResponse:
    try:
        items, total = await list_users(
            db,
            search=search,
            role=role,
            status=status_filter,  # type: ignore[arg-type]
            page=page,
            page_size=page_size,
        )
    except AdminError as exc:
        raise _admin_error_to_http(exc) from exc
    return JSONResponse(
        {
            "items": [_serialize_list_item(item) for item in items],
            "total": total,
            "page": page,
            "page_size": page_size,
        }
    )


@router.get("/{user_id}")
async def detail_endpoint(
    user_id: str,
    _: User = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> JSONResponse:
    try:
        detail = await get_user_detail(db, user_id)
    except AdminError as exc:
        raise _admin_error_to_http(exc) from exc
    return JSONResponse(_serialize_detail(detail))


@router.patch("/{user_id}/role")
async def update_role_endpoint(
    user_id: str,
    payload: UpdateRolePayload,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> JSONResponse:
    try:
        await update_role(db, actor=actor, target_id=user_id, new_role=payload.role)
    except AdminError as exc:
        raise _admin_error_to_http(exc) from exc
    await db.commit()
    return JSONResponse({"ok": True})


@router.patch("/{user_id}/status")
async def set_active_endpoint(
    user_id: str,
    payload: SetActivePayload,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> JSONResponse:
    try:
        await set_active(db, actor=actor, target_id=user_id, active=payload.is_active)
    except AdminError as exc:
        raise _admin_error_to_http(exc) from exc
    await db.commit()
    return JSONResponse({"ok": True})


@router.post("/{user_id}/sessions/revoke-all")
async def force_logout_endpoint(
    user_id: str,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> JSONResponse:
    try:
        revoked = await revoke_all_sessions(db, actor=actor, target_id=user_id)
    except AdminError as exc:
        raise _admin_error_to_http(exc) from exc
    await db.commit()
    return JSONResponse({"ok": True, "revoked_sessions": revoked})


@router.post("/{user_id}/password/reset")
async def reset_password_endpoint(
    user_id: str,
    payload: ResetPasswordPayload,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> JSONResponse:
    try:
        await admin_reset_password(db, actor=actor, target_id=user_id, new_password=payload.password)
    except PasswordPolicyError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except AdminError as exc:
        raise _admin_error_to_http(exc) from exc
    await db.commit()
    return JSONResponse({"ok": True})


@router.delete("/{user_id}")
async def delete_endpoint(
    user_id: str,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_session),
) -> JSONResponse:
    try:
        await delete_user(db, actor=actor, target_id=user_id)
    except AdminError as exc:
        raise _admin_error_to_http(exc) from exc
    await db.commit()
    return JSONResponse({"ok": True})
