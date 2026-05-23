from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.models import User, UserSession
from src.core.configs import config


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _expiry() -> datetime:
    return _utcnow() + timedelta(days=config.SESSION_TTL_DAYS)


async def create_session(db: AsyncSession, *, user_id: str, request: Request) -> UserSession:
    session = UserSession(
        user_id=user_id,
        expires_at=_expiry(),
        user_agent=(request.headers.get("user-agent") or "")[:512],
        ip=request.client.host if request.client else None,
    )
    db.add(session)
    await db.flush()
    return session


def set_session_cookie(response: Response, session_id: str) -> None:
    response.set_cookie(
        key=config.SESSION_COOKIE_NAME,
        value=session_id,
        httponly=True,
        secure=config.SESSION_COOKIE_SECURE,
        samesite="lax",
        max_age=config.SESSION_TTL_DAYS * 86400,
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(config.SESSION_COOKIE_NAME, path="/")


async def get_session_user(db: AsyncSession, session_id: str) -> User | None:
    now = _utcnow()
    stmt = select(UserSession).where(UserSession.id == session_id, UserSession.expires_at > now)
    session = (await db.execute(stmt)).scalar_one_or_none()
    if session is None:
        return None

    user = (await db.execute(select(User).where(User.id == session.user_id))).scalar_one_or_none()
    if user is None or not user.is_active:
        return None

    session.last_seen_at = now
    return user


async def destroy_session(db: AsyncSession, session_id: str) -> None:
    session = (
        await db.execute(select(UserSession).where(UserSession.id == session_id))
    ).scalar_one_or_none()
    if session is not None:
        await db.delete(session)


async def destroy_all_sessions(db: AsyncSession, *, user_id: str) -> int:
    sessions = (
        await db.execute(select(UserSession).where(UserSession.user_id == user_id))
    ).scalars().all()
    for session in sessions:
        await db.delete(session)
    return len(sessions)
