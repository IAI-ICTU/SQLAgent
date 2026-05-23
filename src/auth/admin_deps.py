from __future__ import annotations

from fastapi import Depends, HTTPException, status

from src.auth.deps import current_user
from src.auth.models import User
from src.auth.roles import Role


async def require_admin(user: User = Depends(current_user)) -> User:
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="account deactivated")
    if user.role != Role.ADMIN:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="admin role required")
    return user
