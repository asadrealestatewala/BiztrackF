"""Encrypt and decrypt small secrets (such as a workspace's API keys) at rest.

Uses Fernet (AES-128-CBC + HMAC-SHA256). The key comes from
``INTEGRATIONS_ENCRYPTION_KEY`` (a Fernet key, see ``generate_key``). If that
is not set, a key is derived from ``JWT_SECRET_KEY`` so the feature still
works; set a dedicated key in production so rotating the JWT secret does not
make stored secrets unreadable.
"""

import base64
import hashlib
import logging
import os
from typing import Optional

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

logger = logging.getLogger(__name__)

_warned_fallback = False


def _derived_key() -> Optional[bytes]:
    seed = (os.getenv("JWT_SECRET_KEY") or "").strip()
    if not seed:
        return None
    digest = hashlib.sha256(b"biztrack-integrations:" + seed.encode()).digest()
    return base64.urlsafe_b64encode(digest)


def _fernet() -> MultiFernet:
    """Encrypts with the dedicated key when set; decrypts with either key.

    Keeping the derived key for decryption means secrets saved before
    INTEGRATIONS_ENCRYPTION_KEY was added stay readable.
    """
    global _warned_fallback
    keys = []
    dedicated = (os.getenv("INTEGRATIONS_ENCRYPTION_KEY") or "").strip()
    if dedicated:
        keys.append(Fernet(dedicated.encode()))
    derived = _derived_key()
    if derived:
        keys.append(Fernet(derived))
    if not keys:
        raise RuntimeError(
            "No encryption key available: set INTEGRATIONS_ENCRYPTION_KEY (or JWT_SECRET_KEY)"
        )
    if not dedicated and not _warned_fallback:
        logger.warning(
            "INTEGRATIONS_ENCRYPTION_KEY is not set; deriving the integrations key from JWT_SECRET_KEY"
        )
        _warned_fallback = True
    return MultiFernet(keys)


def encrypt_secret(value: Optional[str]) -> Optional[str]:
    if value is None or value == "":
        return None
    return _fernet().encrypt(value.encode()).decode()


def decrypt_secret(token: Optional[str]) -> Optional[str]:
    if not token:
        return None
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken:
        logger.error("Could not decrypt a stored integration secret (wrong or rotated key)")
        return None


def mask_secret(value: Optional[str]) -> Optional[str]:
    """Show only the last 4 characters, e.g. '••••••3f9a'."""
    if not value:
        return None
    tail = value[-4:] if len(value) > 4 else ""
    return "••••••" + tail


def generate_key() -> str:
    return Fernet.generate_key().decode()
