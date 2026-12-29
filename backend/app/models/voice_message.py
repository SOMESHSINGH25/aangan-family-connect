"""Persistent family voice messages and recipient-specific translations."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UTCDateTime, utc_now

if TYPE_CHECKING:
    from app.models.conversation import ConversationMessage
    from app.models.family import Family
    from app.models.user import User


VOICE_MESSAGE_PROCESSING_STATUSES = ("pending", "processing", "completed", "failed")
TRANSLATED_AUDIO_PROCESSING_STATUSES = ("pending", "processing", "completed", "failed")


class VoiceMessage(Base):
    """An original audio message shared in a family."""

    __tablename__ = "voice_messages"
    __table_args__ = (
        CheckConstraint("length(trim(original_language)) > 0", name="ck_voice_messages_language"),
        CheckConstraint("length(trim(original_audio_path)) > 0", name="ck_voice_messages_audio_path"),
        CheckConstraint("length(trim(original_audio_mime_type)) > 0", name="ck_voice_messages_audio_mime"),
        CheckConstraint("original_audio_size > 0", name="ck_voice_messages_audio_size"),
        CheckConstraint(
            "original_audio_duration IS NULL OR original_audio_duration > 0",
            name="ck_voice_messages_audio_duration",
        ),
        CheckConstraint(
            "processing_status IN ('pending', 'processing', 'completed', 'failed')",
            name="ck_voice_messages_processing_status",
        ),
        Index("ix_voice_messages_family_created_at", "family_id", "created_at"),
        Index(
            "uq_voice_messages_conversation_message",
            "conversation_message_id",
            unique=True,
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    family_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("families.id", ondelete="RESTRICT"), nullable=False
    )
    sender_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    original_language: Mapped[str] = mapped_column(String(10), nullable=False)
    original_audio_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    original_audio_mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    original_audio_size: Mapped[int] = mapped_column(Integer, nullable=False)
    original_audio_duration: Mapped[float | None] = mapped_column(Float, nullable=True)
    transcript: Mapped[str | None] = mapped_column(Text(), nullable=True)
    processing_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default="pending"
    )
    processing_error: Mapped[str | None] = mapped_column(Text(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now)
    processed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    conversation_message_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(
            "conversation_messages.id",
            ondelete="RESTRICT",
            name="fk_voice_messages_conversation_message",
        ),
        nullable=True,
    )

    family: Mapped["Family"] = relationship("Family", back_populates="voice_messages")
    sender: Mapped["User"] = relationship("User", back_populates="sent_voice_messages")
    conversation_message: Mapped["ConversationMessage | None"] = relationship(
        "ConversationMessage",
        back_populates="voice_message",
        foreign_keys=[conversation_message_id],
    )
    translations: Mapped[list[VoiceMessageTranslation]] = relationship(
        "VoiceMessageTranslation",
        back_populates="voice_message",
        passive_deletes=True,
    )


class VoiceMessageTranslation(Base):
    """A language-specific translation delivered to one family member."""

    __tablename__ = "voice_message_translations"
    __table_args__ = (
        UniqueConstraint(
            "voice_message_id",
            "recipient_id",
            "target_language",
            name="uq_voice_message_translations_message_recipient_language",
        ),
        CheckConstraint("length(trim(target_language)) > 0", name="ck_voice_message_translations_language"),
        CheckConstraint(
            "processing_status IN ('pending', 'processing', 'completed', 'failed')",
            name="ck_voice_message_translations_processing_status",
        ),
        CheckConstraint(
            "(translated_audio_path IS NULL AND translated_audio_mime_type IS NULL) OR "
            "(translated_audio_path IS NOT NULL AND translated_audio_mime_type IS NOT NULL)",
            name="ck_voice_message_translations_audio_metadata_pair",
        ),
        CheckConstraint(
            "translated_audio_status IN ('pending', 'processing', 'completed', 'failed')",
            name="ck_voice_message_translations_audio_status",
        ),
        CheckConstraint(
            "translated_audio_status != 'completed' OR "
            "(translated_audio_path IS NOT NULL AND translated_audio_mime_type = 'audio/wav')",
            name="ck_voice_message_translations_audio_completed_metadata",
        ),
        CheckConstraint(
            "translated_audio_path IS NULL OR length(trim(translated_audio_path)) > 0",
            name="ck_voice_message_translations_audio_path",
        ),
        CheckConstraint(
            "translated_audio_mime_type IS NULL OR length(trim(translated_audio_mime_type)) > 0",
            name="ck_voice_message_translations_audio_mime",
        ),
        Index("ix_voice_message_translations_recipient_message", "recipient_id", "voice_message_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    voice_message_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("voice_messages.id", ondelete="RESTRICT"), nullable=False
    )
    recipient_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    target_language: Mapped[str] = mapped_column(String(10), nullable=False)
    translated_text: Mapped[str | None] = mapped_column(Text(), nullable=True)
    translated_audio_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    translated_audio_mime_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    translated_audio_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default="pending"
    )
    translated_audio_error: Mapped[str | None] = mapped_column(Text(), nullable=True)
    processing_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default="pending"
    )
    processing_error: Mapped[str | None] = mapped_column(Text(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now)
    processed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    voice_message: Mapped[VoiceMessage] = relationship("VoiceMessage", back_populates="translations")
    recipient: Mapped["User"] = relationship("User", back_populates="received_voice_message_translations")
