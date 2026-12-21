"""Application-level encryption for personal data (section 10.4).

Data key and hash key come from the environment through ``KeyProvider``; swap that class
for a managed key service (KMS) without touching callers. Ciphertext layout:
``b"v1" + nonce(12) + AES-256-GCM ciphertext``.
"""
import base64
import hashlib
import hmac
import os
from functools import lru_cache

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.config import get_settings

_VERSION = b"v1"


class KeyProvider:
    def __init__(self, data_key_b64: str, hash_key_b64: str):
        if not data_key_b64 or not hash_key_b64:
            raise RuntimeError("DATA_KEY and HASH_KEY must be set (32 bytes, base64).")
        self.data_key = base64.b64decode(data_key_b64)
        self.hash_key = base64.b64decode(hash_key_b64)
        if len(self.data_key) != 32 or len(self.hash_key) != 32:
            raise RuntimeError("DATA_KEY and HASH_KEY must each decode to 32 bytes.")


@lru_cache
def keys() -> KeyProvider:
    s = get_settings()
    return KeyProvider(s.data_key, s.hash_key)


def encrypt_bytes(data: bytes, key: bytes | None = None, aad: bytes = b"") -> bytes:
    nonce = os.urandom(12)
    return _VERSION + nonce + AESGCM(key or keys().data_key).encrypt(nonce, data, aad or None)


def decrypt_bytes(blob: bytes, key: bytes | None = None, aad: bytes = b"") -> bytes:
    blob = bytes(blob)
    if blob[:2] != _VERSION:
        raise ValueError("unknown ciphertext version")
    return AESGCM(key or keys().data_key).decrypt(blob[2:14], blob[14:], aad or None)


def encrypt_str(v: str | None) -> bytes | None:
    return None if v is None else encrypt_bytes(v.encode())


def decrypt_str(v: bytes | memoryview | None) -> str | None:
    return None if v is None else decrypt_bytes(bytes(v)).decode()


def phone_hash(e164: str) -> bytes:
    return hmac.new(keys().hash_key, e164.encode(), hashlib.sha256).digest()
