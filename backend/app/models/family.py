"""Family account model."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, String, Uuid, true
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from app.db.base import Base, UTCDateTime, utc_now

if TYPE_CHECKING:
    from app.models.conversation import Conversation
    from app.models.invitation import FamilyInvitation
    from app.models.membership import FamilyMembership
    from app.models.user import User
    from app.models.voice_message import VoiceMessage


class Family(Base):
    """A family group whose original creator is retained for auditability."""

    __tablename__ = "families"
    __table_args__ = (
        CheckConstraint("length(trim(name)) > 0", name="ck_families_name_not_empty"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now)

    creator: Mapped["User"] = relationship(
        "User",
        back_populates="created_families",
        foreign_keys=[created_by],
        passive_deletes=True,
    )
    memberships: Mapped[list["FamilyMembership"]] = relationship(
        "FamilyMembership",
        back_populates="family",
        passive_deletes=True,
    )
    invitations: Mapped[list["FamilyInvitation"]] = relationship(
        "FamilyInvitation",
        back_populates="family",
        passive_deletes=True,
    )
    voice_messages: Mapped[list["VoiceMessage"]] = relationship(
        "VoiceMessage",
        back_populates="family",
        passive_deletes=True,
    )
    conversations: Mapped[list["Conversation"]] = relationship(
        "Conversation",
        back_populates="family",
        passive_deletes=True,
    )

    @validates("name")
    def validate_name(self, _key: str, value: str) -> str:
        """Reject blank names and normalize surrounding whitespace."""

        normalized = value.strip()
        if not normalized:
            raise ValueError("family name must not be empty or whitespace-only")
        return normalized
