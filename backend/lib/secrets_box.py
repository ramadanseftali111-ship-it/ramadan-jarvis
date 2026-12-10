"""Encryption for API keys entered in the Settings Center.

Keys are encrypted with Fernet (AES-128-CBC + HMAC) using SETTINGS_ENCRYPTION_KEY from backend/.env.
Only the ciphertext and a short mask are stored; plaintext is never returned by the API or written to logs.
"""

import os

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException


def encryption_ready() -> bool:
    return bool(os.environ.get("SETTINGS_ENCRYPTION_KEY", "").strip())


def _box() -> Fernet:
    key = os.environ.get("SETTINGS_ENCRYPTION_KEY", "").strip()
    if not key:
        raise HTTPException(status_code=503, detail="Şifreleme anahtarı yapılandırılmamış; API anahtarı kaydedilemez")
    return Fernet(key.encode())


def encrypt(plain: str) -> str:
    return _box().encrypt(plain.encode()).decode()


def decrypt(token: str | None) -> str | None:
    if not token:
        return None
    try:
        return _box().decrypt(token.encode()).decode()
    except InvalidToken:
        return None


def mask(plain: str) -> str:
    plain = plain.strip()
    return f"{plain[:3]}••••{plain[-4:]}" if len(plain) >= 12 else "••••••"


def scrub(text: str, *secrets: str | None) -> str:
    """Removes any secret that a remote error message might echo back."""
    for s in secrets:
        if s:
            text = text.replace(s, "••••")
    return text
