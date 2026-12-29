"""Persistent family and personal conversations."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UTCDateTime, utc_now

if TYPE_CHECKING:
    from app.models.family import Family
    from app.models.user import User
    from app.models.voice_message import VoiceMessage


CONVERSATION_KINDS = ("family", "direct")
CONVERSATION_MESSAGE_KINDS = ("text", "voice")


class Conversation(Base):
    """A family group conversation or a private two-member conversation."""

    __tablename__ = "conversations"
    __table_args__ = (
        CheckConstraint("kind IN ('family', 'direct')", name="ck_conversations_kind"),
        CheckConstraint(
            "(kind = 'family' AND direct_key IS NULL) OR "
            "(kind = 'direct' AND direct_key IS NOT NULL AND length(trim(direct_key)) > 0)",
            name="ck_conversations_direct_key",
        ),
        UniqueConstraint("family_id", "direct_key", name="uq_conversations_family_direct_key"),
        Index(
            "uq_conversations_family_chat",
            "family_id",
            unique=True,
            sqlite_where=text("kind = 'family'"),
            postgresql_where=text("kind = 'family'"),
        ),
        Index("ix_conversations_family_kind", "family_id", "kind"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    family_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("families.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now
    )
    direct_key: Mapped[str | None] = mapped_column(String(73), nullable=True)

    family: Mapped["Family"] = relationship("Family", back_populates="conversations")
    creator: Mapped["User"] = relationship(
        "User", back_populates="created_conversations", foreign_keys=[created_by]
    )
    participants: Mapped[list[ConversationParticipant]] = relationship(
        "ConversationParticipant", back_populates="conversation", passive_deletes=True
    )
    messages: Mapped[list[ConversationMessage]] = relationship(
        "ConversationMessage", back_populates="conversation", passive_deletes=True
    )


class ConversationParticipant(Base):
    """A participant in a direct conversation; family chats use live membership."""

    __tablename__ = "conversation_participants"
    __table_args__ = (
        UniqueConstraint(
            "conversation_id", "user_id", name="uq_conversation_participants_conversation_user"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    joined_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)

    conversation: Mapped[Conversation] = relationship(
        "Conversation", back_populates="participants"
    )
    user: Mapped["User"] = relationship("User", back_populates="conversation_participations")


class ConversationMessage(Base):
    """A persistent text or voice message in a conversation timeline."""

    __tablename__ = "conversation_messages"
    __table_args__ = (
        CheckConstraint("kind IN ('text', 'voice')", name="ck_conversation_messages_kind"),
        CheckConstraint(
            "kind = 'voice' OR (body IS NOT NULL AND length(trim(body)) > 0)",
            name="ck_conversation_messages_text_body",
        ),
        Index("ix_conversation_messages_conversation_created_at", "conversation_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    sender_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    body: Mapped[str | None] = mapped_column(Text(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)

    conversation: Mapped[Conversation] = relationship(
        "Conversation", back_populates="messages"
    )
    sender: Mapped["User"] = relationship("User", back_populates="sent_conversation_messages")
    voice_message: Mapped["VoiceMessage | None"] = relationship(
        "VoiceMessage",
        back_populates="conversation_message",
        foreign_keys="VoiceMessage.conversation_message_id",
        uselist=False,
    )
