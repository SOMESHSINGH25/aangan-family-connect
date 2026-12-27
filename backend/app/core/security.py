"""Password hashing and JWT access-token helpers."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

import jwt
from pwdlib import PasswordHash

from app.core.config import get_settings


password_hasher = PasswordHash.recommended()


class SecurityConfigurationError(RuntimeError):
    """Raised when required authentication configuration is missing or invalid."""


def hash_password(password: str) -> str:
    """Hash a password with the recommended Argon2id configuration."""

    return password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against an Argon2id hash."""

    return password_hasher.verify(password, password_hash)


def _jwt_settings() -> tuple[str, int, str]:
    settings = get_settings()
    if not settings.jwt_secret_key or len(settings.jwt_secret_key) < 32:
        raise SecurityConfigurationError("JWT_SECRET_KEY must be configured with at least 32 characters.")
    if settings.jwt_access_token_expire_minutes <= 0:
        raise SecurityConfigurationError("JWT_ACCESS_TOKEN_EXPIRE_MINUTES must be positive.")
    return settings.jwt_secret_key, settings.jwt_access_token_expire_minutes, settings.jwt_audience


def validate_auth_configuration() -> None:
    """Validate JWT configuration before mutating authentication state."""

    _jwt_settings()


def create_access_token(user_id: UUID) -> str:
    """Create a short-lived bearer access token with explicit claims."""

    secret_key, expires_minutes, audience = _jwt_settings()
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "iat": now,
        "exp": now + timedelta(minutes=expires_minutes),
        "jti": str(uuid4()),
        "typ": "access",
        "aud": audience,
    }
    return jwt.encode(payload, secret_key, algorithm="HS256")


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and validate an access token's signature, claims and audience."""

    secret_key, _, audience = _jwt_settings()
    payload = jwt.decode(
        token,
        secret_key,
        algorithms=["HS256"],
        audience=audience,
        options={"require": ["sub", "iat", "exp", "jti", "typ", "aud"]},
    )
    if payload.get("typ") != "access":
        raise jwt.InvalidTokenError("invalid token type")
    UUID(str(payload["sub"]))
    return payload
