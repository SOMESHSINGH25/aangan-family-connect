"""Voice API response schemas."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


TranslationProcessingStatus = Literal["pending", "processing", "completed", "failed"]
TranslatedAudioStatus = Literal["pending", "processing", "completed", "failed"]


class TranscriptionResponse(BaseModel):
    """Successful speech-to-text response."""

    model_config = ConfigDict(extra="forbid")

    request_id: str
    transcript: str
    language_code: str | None
    language_probability: float | None = None
    status: Literal["completed"]


class VoiceMessageUploadResponse(BaseModel):
    """Public metadata returned after a private voice-message upload."""

    model_config = ConfigDict(extra="forbid")

    message_id: UUID
    family_id: UUID
    sender_id: UUID
    original_language: str
    original_audio_mime_type: str
    original_audio_size: int
    original_audio_duration: float
    processing_status: Literal["pending"]
    created_at: datetime


class VoiceMessageTranscriptionResponse(BaseModel):
    """Completed transcript metadata for a stored family voice message."""

    model_config = ConfigDict(extra="forbid")

    message_id: UUID
    transcript: str
    original_language: str
    processing_status: Literal["completed"]
    created_at: datetime
    updated_at: datetime
    processed_at: datetime


class VoiceMessageTranslationItemResponse(BaseModel):
    """Translation state for one active family recipient."""

    model_config = ConfigDict(extra="forbid")

    translation_id: UUID
    recipient_id: UUID
    target_language: str
    translated_text: str | None
    processing_status: TranslationProcessingStatus
    processing_error: str | None
    created_at: datetime
    updated_at: datetime
    processed_at: datetime | None


class VoiceMessageTranslationsResponse(BaseModel):
    """Per-recipient translation results for one family voice message."""

    model_config = ConfigDict(extra="forbid")

    message_id: UUID
    translations: list[VoiceMessageTranslationItemResponse]


class VoiceMessageAudioResponse(BaseModel):
    """Private translated-audio synthesis state for its intended recipient."""

    model_config = ConfigDict(extra="forbid")

    message_id: UUID
    translation_id: UUID
    recipient_id: UUID
    target_language: str
    translated_audio_status: TranslatedAudioStatus
    translated_audio_mime_type: str | None
    translated_audio_error: str | None
    updated_at: datetime
