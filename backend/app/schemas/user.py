"""Public user schemas."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.languages import MAYURA_LANGUAGE_CODES


class UserResponse(BaseModel):
    """Safe user representation that excludes password material."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    display_name: str
    preferred_language: str
    interface_language: str
    is_active: bool
    email_verified_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ProfileUpdateRequest(BaseModel):
    """Fields an authenticated user may update."""

    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, min_length=1, max_length=100)
    preferred_language: str | None = None
    interface_language: str | None = None

    @field_validator("display_name")
    @classmethod
    def display_name_must_contain_content(cls, value: str | None) -> str | None:
        if value is None:
            raise ValueError("display_name must not be null")
        if not value.strip():
            raise ValueError("display_name must not be empty or whitespace-only")
        return value

    @field_validator("preferred_language")
    @classmethod
    def preferred_language_must_be_supported(cls, value: str | None) -> str | None:
        if value is None:
            raise ValueError("preferred_language must not be null")
        if value not in MAYURA_LANGUAGE_CODES:
            raise ValueError("preferred_language is not supported")
        return value

    @field_validator("interface_language")
    @classmethod
    def interface_language_must_be_supported(cls, value: str | None) -> str | None:
        if value is None:
            raise ValueError("interface_language must not be null")
        if value not in MAYURA_LANGUAGE_CODES:
            raise ValueError("interface_language is not supported")
        return value
