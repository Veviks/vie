"""Encrypts Google refresh tokens at rest.

TOKEN_ENCRYPTION_KEY may hold several comma-separated keys while a key is being replaced:
the first one encrypts, and every one of them can decrypt. `rotate-token-key` in the admin
CLI re-encrypts stored tokens with the first key, after which the old ones can be removed.
"""

from cryptography.fernet import Fernet, MultiFernet

from app.config import get_settings


def _fernet() -> MultiFernet:
    keys = [k.strip() for k in get_settings().token_encryption_key.split(",") if k.strip()]
    return MultiFernet([Fernet(k.encode()) for k in keys])


def encrypt(plaintext: str) -> str:
    return _fernet().encrypt(plaintext.encode()).decode()


def decrypt(ciphertext: str) -> str:
    return _fernet().decrypt(ciphertext.encode()).decode()


def rotate(ciphertext: str) -> str:
    """Re-encrypt with the first (newest) key."""
    return _fernet().rotate(ciphertext.encode()).decode()
