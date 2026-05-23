from __future__ import annotations

import logging
from datetime import datetime, timezone
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.accounts import (
    AccountDeactivated,
    EmailAlreadyRegistered,
    InvalidCredentials,
    PasswordNotSet,
    authenticate,
    register_user,
    set_password,
)
from src.auth.crypto import encrypt
from src.auth.db import get_session
from src.auth.deps import current_user, optional_user
from src.auth.models import OAuthAccount, User
from src.auth.oauth import oauth
from src.auth.passwords import PasswordPolicyError
from src.auth.rate_limit import login_limiter, register_limiter
from src.auth.roles import Role
from src.auth.sessions import (
    clear_session_cookie,
    create_session,
    destroy_all_sessions,
    destroy_session,
    set_session_cookie,
)
from src.core.configs import config
from src.services.workspaces import WorkspaceService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth", tags=["auth"])


class RegisterPayload(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=config.PASSWORD_MAX_LENGTH)
    name: str | None = Field(default=None, max_length=255)


class LoginPayload(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=config.PASSWORD_MAX_LENGTH)


class ChangePasswordPayload(BaseModel):
    current_password: str | None = Field(default=None, max_length=config.PASSWORD_MAX_LENGTH)
    new_password: str = Field(min_length=1, max_length=config.PASSWORD_MAX_LENGTH)


def _client_key(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.get("/me")
async def me(
    user: User | None = Depends(optional_user),
    db: AsyncSession = Depends(get_session),
) -> JSONResponse:
    if user is None:
        return JSONResponse({"authenticated": False}, status_code=200)

    accounts = (
        await db.execute(
            select(OAuthAccount).where(OAuthAccount.user_id == user.id)
        )
    ).scalars().all()

    return JSONResponse(
        {
            "authenticated": True,
            "user": {
                "id": user.id,
                "email": user.email,
                "name": user.name,
                "avatar_url": user.avatar_url,
                "role": user.role,
                "is_active": user.is_active,
                "active_workspace_id": user.active_workspace_id,
                "has_password": bool(user.password_hash),
                "created_at": user.created_at.isoformat() if user.created_at else None,
                "oauth_accounts": [
                    {
                        "provider": account.provider,
                        "linked_at": account.created_at.isoformat() if account.created_at else None,
                    }
                    for account in accounts
                ],
            },
        }
    )


@router.post("/register")
async def register(
    payload: RegisterPayload,
    request: Request,
    db: AsyncSession = Depends(get_session),
) -> JSONResponse:
    if not register_limiter.hit(_client_key(request)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, detail="too many registrations")

    try:
        user = await register_user(
            db,
            email=str(payload.email),
            password=payload.password,
            name=payload.name,
        )
    except EmailAlreadyRegistered:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail={
                "code": "email_already_registered",
                "message": "email already registered",
            },
        ) from None
    except PasswordPolicyError as exc:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "password_policy_failed",
                "message": str(exc),
            },
        ) from exc

    session = await create_session(db, user_id=user.id, request=request)
    await db.commit()

    response = JSONResponse(
        {
            "ok": True,
            "user": {
                "id": user.id,
                "email": user.email,
                "name": user.name,
                "role": user.role,
                "is_active": user.is_active,
                "active_workspace_id": user.active_workspace_id,
            },
        },
        status_code=201,
    )
    set_session_cookie(response, session.id)
    return response


@router.post("/login")
async def login(
    payload: LoginPayload,
    request: Request,
    db: AsyncSession = Depends(get_session),
) -> JSONResponse:
    if not login_limiter.hit(_client_key(request)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, detail="too many attempts")

    try:
        user = await authenticate(db, email=str(payload.email), password=payload.password)
    except AccountDeactivated:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            detail="account deactivated",
        ) from None
    except (InvalidCredentials, PasswordNotSet):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            detail="invalid email or password",
        ) from None

    session = await create_session(db, user_id=user.id, request=request)
    await db.commit()

    response = JSONResponse(
        {
            "ok": True,
            "user": {
                "id": user.id,
                "email": user.email,
                "name": user.name,
                "role": user.role,
                "is_active": user.is_active,
                "active_workspace_id": user.active_workspace_id,
            },
        }
    )
    set_session_cookie(response, session.id)
    return response


@router.post("/password/change")
async def change_password(
    payload: ChangePasswordPayload,
    request: Request,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
) -> JSONResponse:
    try:
        await set_password(
            db,
            user=user,
            new_password=payload.new_password,
            current_password=payload.current_password,
        )
    except InvalidCredentials:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            detail="current password is incorrect",
        ) from None
    except PasswordPolicyError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    revoked = await destroy_all_sessions(db, user_id=user.id)
    new_session = await create_session(db, user_id=user.id, request=request)
    await db.commit()

    response = JSONResponse({"ok": True, "revoked_sessions": revoked})
    set_session_cookie(response, new_session.id)
    return response


@router.post("/logout")
async def logout(
    request: Request,
    db: AsyncSession = Depends(get_session),
) -> JSONResponse:
    session_id = request.cookies.get(config.SESSION_COOKIE_NAME)
    if session_id:
        await destroy_session(db, session_id)
        await db.commit()
    response = JSONResponse({"ok": True})
    clear_session_cookie(response)
    return response


@router.post("/logout/all")
async def logout_all(
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_session),
) -> JSONResponse:
    revoked = await destroy_all_sessions(db, user_id=user.id)
    await db.commit()
    response = JSONResponse({"ok": True, "revoked": revoked})
    clear_session_cookie(response)
    return response


@router.get("/google/login")
async def google_login(request: Request):
    redirect_uri = f"{config.APP_BASE_URL}/api/auth/google/callback"
    return await oauth.google.authorize_redirect(request, redirect_uri)


@router.get("/google/callback")
async def google_callback(
    request: Request,
    db: AsyncSession = Depends(get_session),
):
    try:
        token = await oauth.google.authorize_access_token(request)
    except Exception as exc:
        logger.exception("google oauth failed")
        return _error_redirect(f"google_oauth_failed: {exc}")

    userinfo = token.get("userinfo") or await oauth.google.userinfo(token=token)
    if not userinfo or not userinfo.get("email"):
        return _error_redirect("google: missing email")

    user = await _upsert_user_from_oauth(
        db,
        provider="google",
        provider_account_id=str(userinfo["sub"]),
        email=str(userinfo["email"]),
        name=userinfo.get("name"),
        avatar_url=userinfo.get("picture"),
        token=token,
    )
    return await _login_and_redirect(request, db, user)


@router.get("/github/login")
async def github_login(request: Request):
    redirect_uri = f"{config.APP_BASE_URL}/api/auth/github/callback"
    return await oauth.github.authorize_redirect(request, redirect_uri)


@router.get("/github/callback")
async def github_callback(
    request: Request,
    db: AsyncSession = Depends(get_session),
):
    try:
        token = await oauth.github.authorize_access_token(request)
    except Exception as exc:
        logger.exception("github oauth failed")
        return _error_redirect(f"github_oauth_failed: {exc}")

    profile = (await oauth.github.get("user", token=token)).json()
    email = profile.get("email")
    if not email:
        emails = (await oauth.github.get("user/emails", token=token)).json()
        primary = next((e for e in emails if e.get("primary")), emails[0] if emails else None)
        email = primary["email"] if primary else None
    if not email:
        return _error_redirect("github: no public email")

    user = await _upsert_user_from_oauth(
        db,
        provider="github",
        provider_account_id=str(profile["id"]),
        email=str(email),
        name=profile.get("name") or profile.get("login"),
        avatar_url=profile.get("avatar_url"),
        token=token,
    )
    return await _login_and_redirect(request, db, user)


async def _upsert_user_from_oauth(
    db: AsyncSession,
    *,
    provider: str,
    provider_account_id: str,
    email: str,
    name: str | None,
    avatar_url: str | None,
    token: dict | None = None,
) -> User:
    email = email.strip().lower()
    account = (
        await db.execute(
            select(OAuthAccount).where(
                OAuthAccount.provider == provider,
                OAuthAccount.provider_account_id == provider_account_id,
            )
        )
    ).scalar_one_or_none()

    token_payload = _token_payload(token)

    if account is not None:
        user = (await db.execute(select(User).where(User.id == account.user_id))).scalar_one()
        if name and user.name != name:
            user.name = name
        if avatar_url and user.avatar_url != avatar_url:
            user.avatar_url = avatar_url
        user.updated_at = datetime.now(timezone.utc)
        account.access_token_enc = token_payload["access_token_enc"]
        account.refresh_token_enc = token_payload["refresh_token_enc"]
        account.expires_at = token_payload["expires_at"]
        _promote_initial_admin(user)
        return user

    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if user is None:
        user = User(email=email, name=name, avatar_url=avatar_url)
        db.add(user)
        await db.flush()
    _promote_initial_admin(user)
    await WorkspaceService(db).ensure_personal_workspace(user)

    db.add(
        OAuthAccount(
            user_id=user.id,
            provider=provider,
            provider_account_id=provider_account_id,
            access_token_enc=token_payload["access_token_enc"],
            refresh_token_enc=token_payload["refresh_token_enc"],
            expires_at=token_payload["expires_at"],
        )
    )
    return user


async def _login_and_redirect(
    request: Request,
    db: AsyncSession,
    user: User,
) -> RedirectResponse:
    if not user.is_active:
        return _error_redirect("account deactivated")
    session = await create_session(db, user_id=user.id, request=request)
    await db.commit()
    target = f"{config.FRONTEND_BASE_URL}/auth/callback?status=ok"
    response = RedirectResponse(target, status_code=302)
    set_session_cookie(response, session.id)
    return response


def _error_redirect(reason: str) -> RedirectResponse:
    target = f"{config.FRONTEND_BASE_URL}/auth/callback?{urlencode({'status': 'error', 'reason': reason})}"
    return RedirectResponse(target, status_code=302)


def _token_payload(token: dict | None) -> dict:
    token = token or {}
    expires_at = token.get("expires_at")
    if isinstance(expires_at, (int, float)):
        expires_at = datetime.fromtimestamp(expires_at, tz=timezone.utc)
    elif not isinstance(expires_at, datetime):
        expires_at = None

    access_token = token.get("access_token")
    refresh_token = token.get("refresh_token")
    return {
        "access_token_enc": encrypt(str(access_token)) if access_token else None,
        "refresh_token_enc": encrypt(str(refresh_token)) if refresh_token else None,
        "expires_at": expires_at,
    }


def _promote_initial_admin(user: User) -> None:
    if user.email.lower() in config.initial_admin_emails and user.role != Role.ADMIN:
        user.role = Role.ADMIN
