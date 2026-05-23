from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.models import OAuthAccount, User, UserDbConnection, UserSession
from src.auth.passwords import hash_password
from src.auth.roles import Role, is_valid as role_is_valid
from src.core.configs import config

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class UserListItem:
    id: str
    email: str
    name: str | None
    role: str
    is_active: bool
    has_password: bool
    deactivated_at: datetime | None
    created_at: datetime
    last_seen_at: datetime | None


@dataclass
class UserDetail(UserListItem):
    avatar_url: str | None
    updated_at: datetime
    oauth_providers: list[str]
    active_session_count: int
    connection_count: int


class AdminError(Exception):
    """Base class for admin-side guard violations."""


class CannotTargetSelf(AdminError):
    pass


class LastAdminError(AdminError):
    pass


class InvalidRole(AdminError):
    pass


class UserNotFound(AdminError):
    pass


async def _get_user_or_404(db: AsyncSession, user_id: str) -> User:
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if user is None:
        raise UserNotFound(user_id)
    return user


async def _count_active_admins(db: AsyncSession) -> int:
    stmt = select(func.count(User.id)).where(User.role == Role.ADMIN, User.is_active.is_(True))
    return int((await db.execute(stmt)).scalar_one())


async def list_users(
    db: AsyncSession,
    *,
    search: str | None = None,
    role: str | None = None,
    status: Literal["active", "inactive"] | None = None,
    page: int = 1,
    page_size: int | None = None,
) -> tuple[list[UserListItem], int]:
    page = max(page, 1)
    page_size = page_size or config.ADMIN_USERS_PAGE_SIZE_DEFAULT
    page_size = max(min(page_size, config.ADMIN_USERS_PAGE_SIZE_MAX), 1)

    filters = []
    if search:
        like = f"%{search.strip().lower()}%"
        filters.append(or_(func.lower(User.email).like(like), func.lower(User.name).like(like)))
    if role:
        if not role_is_valid(role):
            raise InvalidRole(role)
        filters.append(User.role == role)
    if status == "active":
        filters.append(User.is_active.is_(True))
    elif status == "inactive":
        filters.append(User.is_active.is_(False))

    where = and_(*filters) if filters else None
    total_stmt = select(func.count(User.id))
    if where is not None:
        total_stmt = total_stmt.where(where)
    total = int((await db.execute(total_stmt)).scalar_one())

    last_seen_subq = (
        select(UserSession.user_id, func.max(UserSession.last_seen_at).label("last_seen_at"))
        .group_by(UserSession.user_id)
        .subquery()
    )
    stmt = (
        select(User, last_seen_subq.c.last_seen_at)
        .outerjoin(last_seen_subq, last_seen_subq.c.user_id == User.id)
        .order_by(User.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    if where is not None:
        stmt = stmt.where(where)

    rows = (await db.execute(stmt)).all()
    items = [
        UserListItem(
            id=user.id,
            email=user.email,
            name=user.name,
            role=user.role,
            is_active=user.is_active,
            has_password=bool(user.password_hash),
            deactivated_at=user.deactivated_at,
            created_at=user.created_at,
            last_seen_at=last_seen,
        )
        for user, last_seen in rows
    ]
    return items, total


async def get_user_detail(db: AsyncSession, user_id: str) -> UserDetail:
    user = await _get_user_or_404(db, user_id)
    now = _utcnow()

    active_session_count = int(
        (
            await db.execute(
                select(func.count(UserSession.id)).where(
                    UserSession.user_id == user_id,
                    UserSession.expires_at > now,
                )
            )
        ).scalar_one()
    )
    last_seen_at = (
        await db.execute(select(func.max(UserSession.last_seen_at)).where(UserSession.user_id == user_id))
    ).scalar_one()
    connection_count = int(
        (
            await db.execute(
                select(func.count(UserDbConnection.id)).where(UserDbConnection.user_id == user_id)
            )
        ).scalar_one()
    )
    oauth_providers = (
        await db.execute(select(OAuthAccount.provider).where(OAuthAccount.user_id == user_id))
    ).scalars().all()

    return UserDetail(
        id=user.id,
        email=user.email,
        name=user.name,
        role=user.role,
        is_active=user.is_active,
        has_password=bool(user.password_hash),
        deactivated_at=user.deactivated_at,
        created_at=user.created_at,
        last_seen_at=last_seen_at,
        avatar_url=user.avatar_url,
        updated_at=user.updated_at,
        oauth_providers=list(oauth_providers),
        active_session_count=active_session_count,
        connection_count=connection_count,
    )


async def update_role(
    db: AsyncSession,
    *,
    actor: User,
    target_id: str,
    new_role: str,
) -> User:
    if not role_is_valid(new_role):
        raise InvalidRole(new_role)

    target = await _get_user_or_404(db, target_id)
    if target.id == actor.id and new_role != Role.ADMIN:
        raise CannotTargetSelf("cannot demote yourself")
    if target.role == Role.ADMIN and new_role != Role.ADMIN and target.is_active:
        if await _count_active_admins(db) <= 1:
            raise LastAdminError()

    target.role = new_role
    target.updated_at = _utcnow()
    logger.info("admin.role.update actor=%s target=%s new_role=%s", actor.id, target.id, new_role)
    return target


async def set_active(
    db: AsyncSession,
    *,
    actor: User,
    target_id: str,
    active: bool,
) -> User:
    target = await _get_user_or_404(db, target_id)
    if target.id == actor.id and not active:
        raise CannotTargetSelf("cannot deactivate yourself")
    if target.role == Role.ADMIN and target.is_active and not active:
        if await _count_active_admins(db) <= 1:
            raise LastAdminError()

    if target.is_active == active:
        return target

    target.is_active = active
    target.deactivated_at = None if active else _utcnow()
    target.updated_at = _utcnow()
    if not active:
        revoked = await _delete_sessions(db, target.id)
        logger.info(
            "admin.user.deactivate actor=%s target=%s revoked_sessions=%d",
            actor.id,
            target.id,
            revoked,
        )
    else:
        logger.info("admin.user.reactivate actor=%s target=%s", actor.id, target.id)
    return target


async def revoke_all_sessions(
    db: AsyncSession,
    *,
    actor: User,
    target_id: str,
) -> int:
    target = await _get_user_or_404(db, target_id)
    revoked = await _delete_sessions(db, target.id)
    logger.info(
        "admin.user.force_logout actor=%s target=%s revoked_sessions=%d",
        actor.id,
        target.id,
        revoked,
    )
    return revoked


async def delete_user(
    db: AsyncSession,
    *,
    actor: User,
    target_id: str,
) -> None:
    target = await _get_user_or_404(db, target_id)
    if target.id == actor.id:
        raise CannotTargetSelf("cannot delete yourself")
    if target.role == Role.ADMIN and target.is_active and await _count_active_admins(db) <= 1:
        raise LastAdminError()

    target_email = target.email
    await db.delete(target)
    logger.info("admin.user.delete actor=%s target=%s email=%s", actor.id, target_id, target_email)


async def admin_reset_password(
    db: AsyncSession,
    *,
    actor: User,
    target_id: str,
    new_password: str,
) -> None:
    target = await _get_user_or_404(db, target_id)
    now = _utcnow()
    target.password_hash = hash_password(new_password)
    target.password_updated_at = now
    target.updated_at = now
    await _delete_sessions(db, target.id)
    logger.info("admin.user.password_reset actor=%s target=%s", actor.id, target.id)


async def _delete_sessions(db: AsyncSession, user_id: str) -> int:
    sessions = (
        await db.execute(select(UserSession).where(UserSession.user_id == user_id))
    ).scalars().all()
    for session in sessions:
        await db.delete(session)
    return len(sessions)
