"""Family API schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


FamilyRole = Literal["owner", "admin", "member"]


class MemberRoleUpdateRequest(BaseModel):
    """Allowed role changes for an active family member."""

    model_config = ConfigDict(extra="forbid")

    role: Literal["admin", "member"]


class FamilyMemberResponse(BaseModel):
    """Public membership information visible to active family members."""

    membership_id: UUID
    user_id: UUID
    display_name: str
    email: str
    preferred_language: str
    role: FamilyRole
    status: Literal["active"]
    joined_at: datetime


class FamilyCreateRequest(BaseModel):
    """Payload for creating a family owned by the authenticated user."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("name", mode="before")
    @classmethod
    def normalize_name(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("description", mode="before")
    @classmethod
    def normalize_description(cls, value: object) -> object:
        if isinstance(value, str):
            normalized = value.strip()
            return normalized or None
        return value


class FamilyUpdateRequest(BaseModel):
    """Fields accepted when an active family owner renames a family."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)

    @field_validator("name", mode="before")
    @classmethod
    def normalize_name(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value


class FamilyResponse(BaseModel):
    """Family representation scoped to the authenticated user's membership."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str | None
    created_by: UUID
    is_active: bool
    created_at: datetime
    updated_at: datetime
    current_user_role: FamilyRole
