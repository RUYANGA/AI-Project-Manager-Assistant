"""Password hashing, JWT tokens and one-time codes."""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any, Literal

import jwt
from pwdlib import PasswordHash

from src.common.exceptions import AuthenticationError
from src.core.config import get_settings

logger = logging.getLogger(__name__)

TokenType = Literal["access", "refresh", "reset"]

_password_hash = PasswordHash.recommended()  # Argon2id

# Used to keep login time constant when the email is unknown (no user enumeration by timing).
DUMMY_PASSWORD_HASH = _password_hash.hash("dummy-password-for-timing")


def utcnow() -> datetime:
    return datetime.now(UTC)


def as_utc(value: datetime) -> datetime:
    """Treat a datetime without a timezone as UTC (defensive: the app stores aware datetimes)."""
    return value if value.tzinfo else value.replace(tzinfo=UTC)


# ---------------------------------------------------------------- passwords


def hash_password(password: str) -> str:
    return _password_hash.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    return _password_hash.verify(password, hashed)


# ---------------------------------------------------------------- secret key


@lru_cache
def _secret_key() -> str:
    settings = get_settings()
    if settings.jwt_secret_key and settings.jwt_secret_key.get_secret_value():
        return settings.jwt_secret_key.get_secret_value()
    if not settings.is_development:
        raise RuntimeError("JWT_SECRET_KEY must be set outside development.")
    logger.warning("JWT_SECRET_KEY is not set: using a random key. Tokens will stop working on restart.")
    return secrets.token_hex(32)


# ---------------------------------------------------------------- JWT


def create_token(subject: int, token_type: TokenType, version: int, expires_in: timedelta) -> str:
    now = utcnow()
    payload = {
        "sub": str(subject),
        "type": token_type,
        "ver": version,
        "iat": now,
        "exp": now + expires_in,
        "jti": uuid.uuid4().hex,
    }
    return jwt.encode(payload, _secret_key(), algorithm=get_settings().jwt_algorithm)


def decode_token(token: str, expected_type: TokenType) -> dict[str, Any]:
    try:
        payload = jwt.decode(
            token,
            _secret_key(),
            algorithms=[get_settings().jwt_algorithm],
            options={"require": ["sub", "type", "ver", "exp"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError("Token has expired.") from exc
    except jwt.PyJWTError as exc:
        raise AuthenticationError("Invalid token.") from exc
    if payload.get("type") != expected_type:
        raise AuthenticationError("Invalid token type.")
    return payload


# ---------------------------------------------------------------- one-time codes


def generate_otp(length: int) -> str:
    return "".join(secrets.choice("0123456789") for _ in range(length))


def hash_otp(code: str) -> str:
    """Codes are stored as keyed hashes, never in plain text."""
    return hmac.new(_secret_key().encode(), code.encode(), hashlib.sha256).hexdigest()


def otp_matches(code: str, code_hash: str) -> bool:
    return hmac.compare_digest(hash_otp(code), code_hash)
