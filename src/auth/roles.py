from __future__ import annotations

from typing import Final


class Role:
    USER: Final[str] = "user"
    ADMIN: Final[str] = "admin"

    ALL: Final[frozenset[str]] = frozenset({USER, ADMIN})


def is_valid(role: str) -> bool:
    return role in Role.ALL
