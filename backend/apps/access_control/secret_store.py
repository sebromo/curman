"""Encryption of secrets kept in the database (ADR 0005).

Values are encrypted with Fernet (AES-128-CBC with HMAC-SHA256, from `cryptography`) under keys
derived from `settings.SECRETS_KEYS` (CURMAN_SECRETS_KEY). The first key encrypts; every key
decrypts, so a new key can be put first, `manage.py rotate_secrets_key` re-encrypts the stored
values, and the old key is then removed. Secrets are decrypted only where they are used (the
token request to a provider) and never returned by the API, logged or audited.
"""

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings


class SecretsKeyError(Exception):
    """No usable key: CURMAN_SECRETS_KEY is missing, or none of its keys opens the value."""


def _fernet(material: str) -> Fernet:
    # Operators give any long random text (install.sh generates one); the Fernet key is derived
    # from it so the variable needs no special format. Domain-separated from other uses.
    digest = hashlib.sha256(b"curman-secret-store:" + material.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def _keys() -> MultiFernet:
    keys: list[str] = list(settings.SECRETS_KEYS)
    if not keys:
        raise SecretsKeyError("CURMAN_SECRETS_KEY is not set.")
    return MultiFernet([_fernet(k) for k in keys])


def is_configured() -> bool:
    return bool(settings.SECRETS_KEYS)


def encrypt(value: str) -> str:
    return _keys().encrypt(value.encode()).decode()


def decrypt(token: str) -> str:
    try:
        return _keys().decrypt(token.encode()).decode()
    except InvalidToken:
        raise SecretsKeyError("No configured key opens this secret.") from None


def rotate(token: str) -> str:
    """The same secret encrypted under the current first key."""
    try:
        return _keys().rotate(token.encode()).decode()
    except InvalidToken:
        raise SecretsKeyError("No configured key opens this secret.") from None
