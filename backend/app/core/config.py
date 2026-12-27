"""Environment-backed application configuration."""

from __future__ import annotations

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


@dataclass(frozen=True)
class Settings:
    """Runtime settings loaded from environment variables."""

    application_name: str
    environment: str
    cors_origins: tuple[str, ...]
    sarvam_api_key: str | None
    max_audio_file_size_bytes: int
    database_url: str
    jwt_secret_key: str | None
    jwt_access_token_expire_minutes: int
    jwt_audience: str


def _parse_cors_origins(value: str | None) -> tuple[str, ...]:
    """Parse a comma-separated CORS origin list, using local defaults when unset."""

    if not value:
        return DEFAULT_CORS_ORIGINS
    origins = tuple(origin.strip() for origin in value.split(",") if origin.strip())
    return origins or DEFAULT_CORS_ORIGINS


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Load and cache application settings from ``backend/.env`` and the process environment."""

    load_dotenv(dotenv_path=Path(__file__).resolve().parents[2] / ".env")
    return Settings(
        application_name=os.getenv("APPLICATION_NAME", "Aangan"),
        environment=os.getenv("ENVIRONMENT", "development"),
        cors_origins=_parse_cors_origins(os.getenv("CORS_ORIGINS")),
        sarvam_api_key=os.getenv("SARVAM_API_KEY") or None,
        max_audio_file_size_bytes=int(os.getenv("MAX_AUDIO_FILE_SIZE_BYTES", "25000000")),
        database_url=os.getenv("DATABASE_URL", "sqlite:///./aangan.db"),
        jwt_secret_key=os.getenv("JWT_SECRET_KEY") or None,
        jwt_access_token_expire_minutes=int(os.getenv("JWT_ACCESS_TOKEN_EXPIRE_MINUTES", "15")),
        jwt_audience=os.getenv("JWT_AUDIENCE", "aangan-api"),
    )
