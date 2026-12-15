"""Password hashing and JWT access/refresh-token helpers (§10.4, §10.6).

Argon2id for passwords; refresh tokens are random 256-bit values, stored only
as a SHA-256 hash (§10.4: "Tokens: random 256-bit, stored hashed").
"""

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from app.core.config import get_settings

_settings = get_settings()
_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False


def generate_refresh_token() -> str:
    """Raw refresh token, returned to the client exactly once."""
    return secrets.token_urlsafe(32)


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_access_token(*, user_id: uuid.UUID, device_id: uuid.UUID | None = None) -> tuple[str, int]:
    """Short-lived OAuth2-style access token (§10.6: 15 min default)."""
    ttl_seconds = _settings.access_token_ttl_minutes * 60
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        # Sub-second, so a sign-out cut-off (ADR 0038) does not spare a token
        # issued earlier in the same second, nor refuse one issued just after.
        "iat": now.timestamp(),
        "exp": now + timedelta(seconds=ttl_seconds),
        "type": "access",
    }
    if device_id is not None:
        payload["device_id"] = str(device_id)
    token = jwt.encode(payload, _settings.jwt_secret, algorithm=_settings.jwt_algorithm)
    return token, ttl_seconds


def decode_access_token(token: str) -> dict[str, Any]:
    """Raises jwt.PyJWTError on invalid/expired tokens — callers translate to 401."""
    return jwt.decode(token, _settings.jwt_secret, algorithms=[_settings.jwt_algorithm])
