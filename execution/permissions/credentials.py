"""Fernet-backed credential encryption for external MCP and provider secret references."""

from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from core.config import get_settings
from core.errors import SecurityViolationError


def _derive_fernet() -> Fernet:
    settings = get_settings()
    raw_key = settings.encryption_key
    if raw_key and "CHANGE_ME" not in raw_key:
        try:
            return Fernet(raw_key.encode("utf-8"))
        except Exception:
            digest = hashlib.sha256(raw_key.encode("utf-8")).digest()
            return Fernet(base64.urlsafe_b64encode(digest))
    # Derive deterministic dev fallback from jwt_secret so credentials remain encrypted at rest.
    digest = hashlib.sha256(f"nexus-cred:{settings.jwt_secret}".encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(plaintext: str) -> str:
    if not plaintext:
        return ""
    return _derive_fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str) -> str:
    if not ciphertext:
        return ""
    try:
        return _derive_fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise SecurityViolationError("Unable to decrypt stored credential reference.") from exc
