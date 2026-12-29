"""User account model."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, String, Uuid, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.languages import DEFAULT_LANGUAGE_CODE
from app.db.base import Base, UTCDateTime, utc_now

if TYPE_CHECKING:
    from app.models.conversation import (
        Conversation,
        ConversationMessage,
        ConversationParticipant,
    )
    from app.models.family import Family
    from app.models.membership import FamilyMembership
    from app.models.voice_message import VoiceMessage, VoiceMessageTranslation


class User(Base):
    """An individual Aangan account."""

    __tablename__ = "users"
    __table_args__ = (CheckConstraint("length(trim(email)) > 0", name="ck_users_email_not_empty"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(100), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    preferred_language: Mapped[str] = mapped_column(String(10), nullable=False, default=DEFAULT_LANGUAGE_CODE)
    interface_language: Mapped[str] = mapped_column(String(10), nullable=False, default=DEFAULT_LANGUAGE_CODE)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())
    email_verified_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now)

    created_families: Mapped[list["Family"]] = relationship(
        "Family",
        back_populates="creator",
        foreign_keys="Family.created_by",
        passive_deletes=True,
    )
    family_memberships: Mapped[list["FamilyMembership"]] = relationship(
        "FamilyMembership",
        back_populates="user",
        passive_deletes=True,
    )
    sent_voice_messages: Mapped[list["VoiceMessage"]] = relationship(
        "VoiceMessage",
        back_populates="sender",
        passive_deletes=True,
    )
    received_voice_message_translations: Mapped[list["VoiceMessageTranslation"]] = relationship(
        "VoiceMessageTranslation",
        back_populates="recipient",
        passive_deletes=True,
    )
    created_conversations: Mapped[list["Conversation"]] = relationship(
        "Conversation",
        back_populates="creator",
        foreign_keys="Conversation.created_by",
        passive_deletes=True,
    )
    conversation_participations: Mapped[list["ConversationParticipant"]] = relationship(
        "ConversationParticipant",
        back_populates="user",
        passive_deletes=True,
    )
    sent_conversation_messages: Mapped[list["ConversationMessage"]] = relationship(
        "ConversationMessage",
        back_populates="sender",
        passive_deletes=True,
    )
