"""Claim and persist transcription state for stored family voice messages."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.base import utc_now
from app.models.voice_message import VoiceMessage
from app.schemas.voice import VoiceMessageTranscriptionResponse
from app.services.audio_upload import UPLOAD_COPY_CHUNK_BYTES, effective_max_upload_bytes
from app.services.conversations import (
    ConversationNotFoundError,
    get_accessible_voice_message_conversation,
)
from app.services.families import FamilyNotFoundError, get_active_family_membership
from app.services.private_audio_storage import (
    StorageError,
    VoiceMessageStorage,
)


logger = logging.getLogger(__name__)
MAX_PROCESSING_ERROR_LENGTH = 256


class VoiceMessageNotFoundError(LookupError):
    """The requested message does not exist in the authorized family."""


class TranscriptionAlreadyRunningError(RuntimeError):
    """Another request already owns this message's transcription claim."""


class InvalidTranscriptionStateError(RuntimeError):
    """A message's stored transcription state is inconsistent or not retryable."""


class TranscriptionPersistenceError(RuntimeError):
    """A transcription state change could not be persisted."""


class InvalidStoredAudioError(ValueError):
    """Stored audio does not match the message's bounded metadata."""


@dataclass(frozen=True)
class TranscriptionClaim:
    message_id: UUID
    family_id: UUID
    requester_id: UUID
    conversation_id: UUID | None
    original_language: str
    storage_key: str
    mime_type: str
    size: int
    duration: float | None


@dataclass(frozen=True)
class TranscriptionClaimResult:
    claim: TranscriptionClaim | None
    completed_response: VoiceMessageTranscriptionResponse | None


def claim_voice_message_transcription(
    db: Session,
    *,
    family_id: UUID,
    sender_id: UUID,
    message_id: UUID,
) -> TranscriptionClaimResult:
    """Atomically transition pending/failed messages to processing."""

    try:
        _begin_write_transaction(db)
        get_active_family_membership(db, sender_id, family_id, lock=True)
        message = db.execute(
            select(VoiceMessage)
            .where(VoiceMessage.id == message_id, VoiceMessage.family_id == family_id)
            .with_for_update()
        ).scalar_one_or_none()
        if message is None:
            raise VoiceMessageNotFoundError
        try:
            conversation = get_accessible_voice_message_conversation(
                db,
                sender_id,
                family_id,
                message,
            )
        except ConversationNotFoundError as exc:
            raise VoiceMessageNotFoundError from exc
        if message.processing_status == "completed":
            response = _completed_response(message)
            db.rollback()
            return TranscriptionClaimResult(claim=None, completed_response=response)
        if message.processing_status == "processing":
            raise TranscriptionAlreadyRunningError
        if message.processing_status not in {"pending", "failed"}:
            raise InvalidTranscriptionStateError

        message.processing_status = "processing"
        message.processing_error = None
        message.processed_at = None
        message.transcript = None
        db.flush()
        claim = TranscriptionClaim(
            message_id=message.id,
            family_id=message.family_id,
            requester_id=sender_id,
            conversation_id=conversation.id if conversation is not None else None,
            original_language=message.original_language,
            storage_key=message.original_audio_path,
            mime_type=message.original_audio_mime_type,
            size=message.original_audio_size,
            duration=message.original_audio_duration,
        )
        db.commit()
        return TranscriptionClaimResult(claim=claim, completed_response=None)
    except (FamilyNotFoundError, VoiceMessageNotFoundError, TranscriptionAlreadyRunningError,
            InvalidTranscriptionStateError):
        db.rollback()
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        raise TranscriptionPersistenceError from exc
    except Exception:
        db.rollback()
        raise


def read_stored_audio(
    storage: VoiceMessageStorage,
    claim: TranscriptionClaim,
    *,
    maximum_size: int | None = None,
) -> bytes:
    """Read and close the stored WAV with a strict size bound."""

    limit = effective_max_upload_bytes() if maximum_size is None else maximum_size
    if claim.size <= 0 or claim.size > limit:
        raise InvalidStoredAudioError

    audio_chunks: list[bytes] = []
    total_size = 0
    try:
        with storage.open(claim.storage_key) as audio_file:
            while True:
                chunk = audio_file.read(min(UPLOAD_COPY_CHUNK_BYTES, limit - total_size + 1))
                if not chunk:
                    break
                total_size += len(chunk)
                if total_size > limit:
                    raise InvalidStoredAudioError
                audio_chunks.append(chunk)
    except StorageError:
        raise
    except OSError as exc:
        raise StorageError from exc

    if total_size == 0 or total_size != claim.size:
        raise InvalidStoredAudioError
    return b"".join(audio_chunks)


def complete_voice_message_transcription(
    db: Session,
    claim: TranscriptionClaim,
    transcript: str,
) -> VoiceMessageTranscriptionResponse:
    """Persist a successful transcript in a short transaction."""

    message = _processing_message_for_update(db, claim)
    message.transcript = transcript
    message.processing_status = "completed"
    message.processing_error = None
    message.processed_at = utc_now()
    try:
        db.flush()
        response = _completed_response(message)
        db.commit()
        return response
    except SQLAlchemyError as exc:
        db.rollback()
        raise TranscriptionPersistenceError from exc
    except Exception:
        db.rollback()
        raise


def fail_voice_message_transcription(
    db: Session,
    claim: TranscriptionClaim,
    safe_error: str,
) -> None:
    """Mark a claimed message failed without persisting provider details."""

    message = _processing_message_for_update(db, claim)
    message.processing_status = "failed"
    message.processing_error = safe_error[:MAX_PROCESSING_ERROR_LENGTH]
    message.processed_at = utc_now()
    try:
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        raise TranscriptionPersistenceError from exc
    except Exception:
        db.rollback()
        raise


def _begin_write_transaction(db: Session) -> None:
    """Release dependency reads before reserving a SQLite write transaction."""

    db.rollback()
    if db.get_bind().dialect.name == "sqlite":
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")


def _processing_message_for_update(db: Session, claim: TranscriptionClaim) -> VoiceMessage:
    try:
        _begin_write_transaction(db)
        message = db.execute(
            select(VoiceMessage)
            .where(
                VoiceMessage.id == claim.message_id,
                VoiceMessage.family_id == claim.family_id,
                VoiceMessage.processing_status == "processing",
            )
            .with_for_update()
        ).scalar_one_or_none()
        if message is None:
            db.rollback()
            raise InvalidTranscriptionStateError
        try:
            get_active_family_membership(
                db,
                claim.requester_id,
                claim.family_id,
                lock=True,
            )
        except FamilyNotFoundError as exc:
            db.rollback()
            raise VoiceMessageNotFoundError from exc
        try:
            conversation = get_accessible_voice_message_conversation(
                db,
                claim.requester_id,
                claim.family_id,
                message,
            )
        except ConversationNotFoundError as exc:
            db.rollback()
            raise VoiceMessageNotFoundError from exc
        if (conversation.id if conversation is not None else None) != claim.conversation_id:
            db.rollback()
            raise VoiceMessageNotFoundError
        return message
    except SQLAlchemyError as exc:
        db.rollback()
        raise TranscriptionPersistenceError from exc
    except Exception:
        db.rollback()
        raise


def _completed_response(message: VoiceMessage) -> VoiceMessageTranscriptionResponse:
    if message.transcript is None or message.processed_at is None:
        raise InvalidTranscriptionStateError
    return VoiceMessageTranscriptionResponse(
        message_id=message.id,
        transcript=message.transcript,
        original_language=message.original_language,
        processing_status="completed",
        created_at=message.created_at,
        updated_at=message.updated_at,
        processed_at=message.processed_at,
    )
