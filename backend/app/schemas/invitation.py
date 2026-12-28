"""Family invitation API schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.schemas.family import FamilyMemberResponse


InvitationRole = Literal["admin", "member"]
InvitationStatus = Literal["pending", "accepted", "declined", "expired", "revoked"]


class InvitationCreateRequest(BaseModel):
    """Payload for creating an admin or member invitation."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    role: InvitationRole

    @field_validator("email")
    @classmethod
    def email_must_fit_storage_limit(cls, value: EmailStr) -> EmailStr:
        if len(str(value)) > 320:
            raise ValueError("email must not exceed 320 characters")
        return value


class InvitationResponse(BaseModel):
    """Invitation metadata that never includes token material."""

    id: UUID
    family_id: UUID
    email: str
    role: InvitationRole
    status: InvitationStatus
    expires_at: datetime
    accepted_at: datetime | None
    created_at: datetime


class InvitationInboxResponse(InvitationResponse):
    """Recipient-visible invitation details without token material."""

    family_name: str
    invited_by_name: str
    invited_by_email: str


class InvitationCreateResponse(InvitationResponse):
    """Creation response containing the raw token exactly once."""

    token: str
    invitation_link: str


class InvitationAcceptRequest(BaseModel):
    """Raw invitation token submitted by an authenticated recipient."""

    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=1, max_length=512)

    @field_validator("token")
    @classmethod
    def token_must_contain_content(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("token must not be empty")
        return normalized


class InvitationAcceptResponse(BaseModel):
    """Family and membership information after successful acceptance."""

    family_id: UUID
    family_name: str
    membership: FamilyMemberResponse
