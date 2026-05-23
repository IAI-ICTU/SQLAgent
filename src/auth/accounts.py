from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.models import User
from src.auth.passwords import hash_password, verify_password
from src.auth.roles import Role
from src.core.configs import config
from src.services.workspaces import WorkspaceService

_DUMMY_BCRYPT_HASH = "$2b$12$Cus2W6aegn/JIVWqz5PDfevreFULbvtmVpiylc.qbnjS7Mt4wP0Ki"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class EmailAlreadyRegistered(Exception):
    pass


class InvalidCredentials(Exception):
    pass


class PasswordNotSet(Exception):
    """The account exists through OAuth but does not have password auth enabled."""


class AccountDeactivated(Exception):
    pass


async def register_user(
    db: AsyncSession,
    *,
    email: str,
    password: str,
    name: str | None,
) -> User:
    email = email.strip().lower()
    existing = (
        await db.execute(select(User).where(User.email == email))
    ).scalar_one_or_none()

    if existing is not None:
        raise EmailAlreadyRegistered()

    user = User(
        email=email,
        name=(name.strip() if name else None) or None,
        password_hash=hash_password(password),
        password_updated_at=_utcnow(),
    )
    if user.email.lower() in config.initial_admin_emails:
        user.role = Role.ADMIN
    db.add(user)
    await db.flush()
    await WorkspaceService(db).ensure_personal_workspace(user)
    return user


async def authenticate(
    db: AsyncSession,
    *,
    email: str,
    password: str,
) -> User:
    email = email.strip().lower()
    user = (
        await db.execute(select(User).where(User.email == email))
    ).scalar_one_or_none()

    if user is None:
        verify_password(password, _DUMMY_BCRYPT_HASH)
        raise InvalidCredentials()

    if not user.password_hash:
        verify_password(password, _DUMMY_BCRYPT_HASH)
        raise PasswordNotSet()

    if not verify_password(password, user.password_hash):
        raise InvalidCredentials()

    if not user.is_active:
        raise AccountDeactivated()

    if user.email.lower() in config.initial_admin_emails and user.role != Role.ADMIN:
        user.role = Role.ADMIN

    return user


async def set_password(
    db: AsyncSession,
    *,
    user: User,
    new_password: str,
    current_password: str | None = None,
) -> None:
    if user.password_hash:
        if current_password is None or not verify_password(current_password, user.password_hash):
            raise InvalidCredentials()

    now = _utcnow()
    user.password_hash = hash_password(new_password)
    user.password_updated_at = now
    user.updated_at = now
