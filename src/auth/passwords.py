from __future__ import annotations

import bcrypt

from src.core.configs import config

BCRYPT_MAX_PASSWORD_BYTES = 72


class PasswordPolicyError(ValueError):
    """Raised when a password does not satisfy the configured policy."""


def _validate_policy(password: str) -> None:
    if not isinstance(password, str):
        raise PasswordPolicyError("password must be a string")
    if len(password) < config.PASSWORD_MIN_LENGTH:
        raise PasswordPolicyError(
            f"password must be at least {config.PASSWORD_MIN_LENGTH} characters"
        )

    password_bytes = password.encode("utf-8")
    max_bytes = min(config.PASSWORD_MAX_LENGTH, BCRYPT_MAX_PASSWORD_BYTES)
    if len(password_bytes) > max_bytes:
        raise PasswordPolicyError(f"password must be at most {max_bytes} bytes")


def hash_password(password: str) -> str:
    _validate_policy(password)
    salt = bcrypt.gensalt(rounds=config.BCRYPT_ROUNDS)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    if not password or not password_hash:
        return False
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except (ValueError, TypeError):
        return False
