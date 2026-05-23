from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet

from src.core.configs import config


def _derive_key(secret: str) -> bytes:
    digest = hashlib.sha256(secret.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


_fernet: Fernet | None = None


def _get_fernet() -> Fernet:
    global _fernet
    if _fernet is None:
        if not config.APP_SECRET_KEY:
            raise RuntimeError("APP_SECRET_KEY is required for encryption")
        _fernet = Fernet(_derive_key(config.APP_SECRET_KEY))
    return _fernet


def encrypt(plaintext: str) -> str:
    return _get_fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt(ciphertext: str) -> str:
    return _get_fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
