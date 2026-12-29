"""Conversation and persistent text-message API schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


ConversationKind = Literal["family", "direct"]
ConversationMessageKind = Literal["text", "voice"]
VoiceProcessingStatus = Literal["pending", "processing", "completed", "failed"]
TranslatedAudioProcessingStatus = Literal["pending", "processing", "completed", "failed"]
MAX_TEXT_MESSAGE_LENGTH = 5000


class DirectConversationCreateRequest(BaseModel):
    """Request to get or create a direct conversation with a family member."""

    model_config = ConfigDict(extra="forbid")

    participant_id: UUID


class ConversationParticipantResponse(BaseModel):
    """A visible member of a family or direct conversation."""

    user_id: UUID
    display_name: str


class ConversationResponse(BaseModel):
    """Conversation metadata visible to one of its authorized members."""

    id: UUID
    family_id: UUID
    family_name: str
    kind: ConversationKind
    created_by: UUID
    created_at: datetime
    updated_at: datetime
    participants: list[ConversationParticipantResponse]


class TextMessageCreateRequest(BaseModel):
    """A text message; the sender is always taken from the authenticated user."""

    model_config = ConfigDict(extra="forbid")

    body: str = Field(max_length=MAX_TEXT_MESSAGE_LENGTH)

    @field_validator("body", mode="before")
    @classmethod
    def normalize_body(cls, value: object) -> object:
        if not isinstance(value, str):
            return value
        normalized = value.strip()
        if not normalized:
            raise ValueError("message body must not be empty")
        if len(normalized) > MAX_TEXT_MESSAGE_LENGTH:
            raise ValueError(
                f"message body must not exceed {MAX_TEXT_MESSAGE_LENGTH} characters"
            )
        return normalized


class ConversationMessageResponse(BaseModel):
    """Persisted message metadata without private audio storage details."""

    id: UUID
    conversation_id: UUID
    sender_id: UUID
    sender_display_name: str
    kind: ConversationMessageKind
    body: str | None
    voice_message_id: UUID | None
    created_at: datetime
    voice_message: VoiceMessageHistoryResponse | None = None


class VoiceMessageTranslationHistoryResponse(BaseModel):
    """Translation state visible only to its intended recipient."""

    target_language: str
    translated_text: str | None
    processing_status: VoiceProcessingStatus
    translated_audio_status: TranslatedAudioProcessingStatus
    translated_audio_available: bool


class VoiceMessageHistoryResponse(BaseModel):
    """Safe voice metadata for a message visible in a conversation timeline."""

    id: UUID
    original_language: str
    original_audio_mime_type: str
    original_audio_size: int
    original_audio_duration: float | None
    original_audio_available: bool
    processing_status: VoiceProcessingStatus
    transcript: str | None
    transcription_available: bool
    translations: list[VoiceMessageTranslationHistoryResponse]


class ConversationMessagePageResponse(BaseModel):
    """Chronologically ordered page of messages and an optional older-page cursor."""

    items: list[ConversationMessageResponse]
    next_cursor: UUID | None
