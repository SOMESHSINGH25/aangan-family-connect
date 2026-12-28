"""Authentication request and response schemas."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr, field_validator

from app.core.languages import DEFAULT_LANGUAGE_CODE, MAYURA_LANGUAGE_CODES
from app.schemas.user import UserResponse


class RegisterRequest(BaseModel):
    """New account registration payload."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: SecretStr = Field(min_length=12, max_length=128)
    display_name: str = Field(min_length=1, max_length=100)
    preferred_language: str = DEFAULT_LANGUAGE_CODE
    interface_language: str = DEFAULT_LANGUAGE_CODE

    @field_validator("display_name")
    @classmethod
    def display_name_must_contain_content(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("display_name must not be empty or whitespace-only")
        return value.strip()

    @field_validator("preferred_language")
    @classmethod
    def preferred_language_must_be_supported(cls, value: str) -> str:
        if value not in MAYURA_LANGUAGE_CODES:
            raise ValueError("preferred_language is not supported")
        return value

    @field_validator("interface_language")
    @classmethod
    def interface_language_must_be_supported(cls, value: str) -> str:
        if value not in MAYURA_LANGUAGE_CODES:
            raise ValueError("interface_language is not supported")
        return value


class LoginRequest(BaseModel):
    """Login payload."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: SecretStr = Field(min_length=1, max_length=128)


class AuthResponse(BaseModel):
    """Successful bearer-token response."""

    user: UserResponse
    access_token: str
    token_type: Literal["bearer"] = "bearer"
