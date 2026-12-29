"""Environment-backed application configuration."""

from __future__ import annotations

import math
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv


DEFAULT_CORS_ORIGINS = (
    "http://localhost:3000",
    "http://localhost:4173",
    "http://localhost:5173",
)
DEFAULT_DATABASE_URL = "sqlite:///./aangan.db"
SARVAM_TRANSLATION_MODES = (
    "formal",
    "modern-colloquial",
    "classic-colloquial",
    "code-mixed",
)
DEFAULT_SARVAM_TRANSLATION_MODE = "classic-colloquial"


def normalize_database_url(value: str) -> str:
    """Normalize common PostgreSQL URLs to the synchronous psycopg driver."""

    if value.startswith("postgres://"):
        return "postgresql+psycopg://" + value.removeprefix("postgres://")
    if value.startswith("postgresql://"):
        return "postgresql+psycopg://" + value.removeprefix("postgresql://")
    return value


def get_database_url() -> str:
    """Load the application database URL using the same defaults as runtime settings."""

    load_dotenv(dotenv_path=Path(__file__).resolve().parents[2] / ".env")
    return normalize_database_url(os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL))


@dataclass(frozen=True)
class Settings:
    """Runtime settings loaded from environment variables."""

    application_name: str
    environment: str
    cors_origins: tuple[str, ...]
    sarvam_api_key: str | None
    sarvam_timeout_seconds: float
    sarvam_translation_mode: str
    max_audio_file_size_bytes: int
    database_url: str
    jwt_secret_key: str | None
    jwt_access_token_expire_minutes: int
    jwt_audience: str
    invitation_expiration_days: int
    frontend_base_url: str
    voice_message_storage_dir: Path


def _parse_cors_origins(value: str | None) -> tuple[str, ...]:
    """Parse a comma-separated CORS origin list, using local defaults when unset."""

    if not value:
        return DEFAULT_CORS_ORIGINS
    origins = tuple(origin.strip() for origin in value.split(",") if origin.strip())
    return origins or DEFAULT_CORS_ORIGINS


def _parse_positive_int(name: str, default: int) -> int:
    """Parse a required positive integer setting with a clear configuration error."""

    raw_value = os.getenv(name, str(default))
    try:
        value = int(raw_value)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer greater than zero") from exc
    if value <= 0:
        raise ValueError(f"{name} must be an integer greater than zero")
    return value


def _parse_positive_float(name: str, default: float) -> float:
    """Parse a finite positive floating-point setting."""

    raw_value = os.getenv(name, str(default))
    try:
        value = float(raw_value)
    except ValueError as exc:
        raise ValueError(f"{name} must be a finite number greater than zero") from exc
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be a finite number greater than zero")
    return value


def _parse_translation_mode(value: str | None) -> str:
    mode = (value or DEFAULT_SARVAM_TRANSLATION_MODE).strip()
    if mode not in SARVAM_TRANSLATION_MODES:
        supported = ", ".join(SARVAM_TRANSLATION_MODES)
        raise ValueError(f"SARVAM_TRANSLATION_MODE must be one of: {supported}")
    return mode


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Load and cache application settings from ``backend/.env`` and the process environment."""

    load_dotenv(dotenv_path=Path(__file__).resolve().parents[2] / ".env")
    backend_dir = Path(__file__).resolve().parents[2]
    storage_dir_value = os.getenv("VOICE_MESSAGE_STORAGE_DIR")
    if storage_dir_value is None:
        storage_dir_value = "private/voice_messages"
    elif not storage_dir_value.strip():
        raise ValueError("VOICE_MESSAGE_STORAGE_DIR must not be empty")
    storage_dir = Path(storage_dir_value).expanduser()
    if not storage_dir.is_absolute():
        storage_dir = backend_dir / storage_dir
    return Settings(
        application_name=os.getenv("APPLICATION_NAME", "Aangan"),
        environment=os.getenv("ENVIRONMENT", "development"),
        cors_origins=_parse_cors_origins(os.getenv("CORS_ORIGINS")),
        sarvam_api_key=os.getenv("SARVAM_API_KEY") or None,
        sarvam_timeout_seconds=_parse_positive_float("SARVAM_TIMEOUT_SECONDS", 60.0),
        sarvam_translation_mode=_parse_translation_mode(os.getenv("SARVAM_TRANSLATION_MODE")),
        max_audio_file_size_bytes=_parse_positive_int("MAX_AUDIO_FILE_SIZE_BYTES", 25_000_000),
        database_url=get_database_url(),
        jwt_secret_key=os.getenv("JWT_SECRET_KEY") or None,
        jwt_access_token_expire_minutes=int(os.getenv("JWT_ACCESS_TOKEN_EXPIRE_MINUTES", "15")),
        jwt_audience=os.getenv("JWT_AUDIENCE", "aangan-api"),
        invitation_expiration_days=_parse_positive_int("INVITATION_EXPIRATION_DAYS", 7),
        frontend_base_url=os.getenv("FRONTEND_BASE_URL", "http://localhost:5173").rstrip("/"),
        voice_message_storage_dir=storage_dir.resolve(),
    )
