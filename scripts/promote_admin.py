"""Promote a user to admin role.

Usage:
    uv run python -m scripts.promote_admin <email>
"""
from __future__ import annotations

import asyncio
import sys

from sqlalchemy import select

from src.auth.db import session_scope
from src.auth.models import User
from src.auth.roles import Role


async def _main(email: str) -> int:
    email = email.strip().lower()
    async with session_scope() as db:
        user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
        if user is None:
            print(f"user not found: {email}")
            return 1
        if user.role == Role.ADMIN:
            print(f"already admin: {email}")
            return 0
        user.role = Role.ADMIN
        print(f"promoted: {email}")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("usage: python -m scripts.promote_admin <email>")
        sys.exit(2)
    sys.exit(asyncio.run(_main(sys.argv[1])))
