"""Encryption at rest for broker and AI-provider credentials (BRK-01, SEC-01, SEC-02)."""

import base64
import hashlib
import json

from cryptography.fernet import Fernet, InvalidToken

from backend.core.config import settings


def _fernet(secret: str | None = None) -> Fernet:
    raw = (secret or settings.klynt_secret_key.get_secret_value()).encode()
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(raw).digest()))


def encrypt_json(data: dict, secret: str | None = None) -> bytes:
    return _fernet(secret).encrypt(json.dumps(data).encode())


def decrypt_json(token: bytes, secret: str | None = None) -> dict:
    try:
        return json.loads(_fernet(secret).decrypt(token))
    except InvalidToken as exc:
        raise ValueError("Credentials cannot be decrypted with the configured secret key") from exc
