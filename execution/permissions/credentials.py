"""Fernet-backed credential encryption for external MCP and provider secret references.

Key handling:
- ``ENCRYPTION_KEY`` encrypts new credentials. Any strong string is accepted; if it is
  not a raw Fernet key, a SHA-256 derived Fernet key is used (same deterministic rule).
- ``ENCRYPTION_KEY_PREVIOUS`` allows rotation without losing stored ciphertext:
  decrypt tries the current key first, then the previous key. Re-register or re-save
  credentials after rotation so they are rewritten under the current key.
- Development fallback derives a key from JWT_SECRET. Production startup refuses to
  start without an explicit ENCRYPTION_KEY (see Settings.production_config_errors).
"""

from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from core.config import get_settings
from core.errors import SecurityViolationError


def _fernet_from_raw(raw_key: str) -> Fernet:
    try:
        return Fernet(raw_key.encode("utf-8"))
    except Exception:
        digest = hashlib.sha256(raw_key.encode("utf-8")).digest()
        return Fernet(base64.urlsafe_b64encode(digest))


def _is_configured_key(value: str) -> bool:
    return bool(value) and "CHANGE_ME" not in value


def _derive_fernet() -> Fernet:
    """Return the Fernet used for new encryption (current key or dev fallback)."""
    settings = get_settings()
    if _is_configured_key(settings.encryption_key):
        return _fernet_from_raw(settings.encryption_key)
    digest = hashlib.sha256(f"nexus-cred:{settings.jwt_secret}".encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def _decrypt_candidates() -> list[Fernet]:
    settings = get_settings()
    candidates: list[Fernet] = []
    if _is_configured_key(settings.encryption_key):
        candidates.append(_fernet_from_raw(settings.encryption_key))
    else:
        candidates.append(_derive_fernet())
    if _is_configured_key(settings.encryption_key_previous):
        previous = _fernet_from_raw(settings.encryption_key_previous)
        if previous != candidates[0]:
            candidates.append(previous)
    return candidates


def encrypt_secret(plaintext: str) -> str:
    if not plaintext:
        return ""
    return _derive_fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str) -> str:
    if not ciphertext:
        return ""
    for fernet in _decrypt_candidates():
        try:
            return fernet.decrypt(ciphertext.encode("utf-8")).decode("utf-8")
        except InvalidToken:
            continue
        except Exception as exc:  # malformed token / wrong key material
            raise SecurityViolationError("Unable to decrypt stored credential reference.") from exc
    raise SecurityViolationError("Unable to decrypt stored credential reference.")
