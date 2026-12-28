"""Voice-message upload persistence and storage compensation."""

from __future__ import annotations

import logging
from pathlib import Path
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.voice_message import VoiceMessage
from app.schemas.voice import VoiceMessageUploadResponse
from app.services.audio_upload import ValidatedAudio
from app.services.families import FamilyNotFoundError, get_active_family_membership
from app.services.private_audio_storage import StorageError, VoiceMessageStorage


logger = logging.getLogger(__name__)


class VoiceMessagePersistenceError(RuntimeError):
    """A validated upload could not be committed to the database."""


async def create_voice_message(
    db: Session,
    *,
    family_id: UUID,
    sender_id: UUID,
    original_language: str,
    staged_audio_path: Path,
    audio: ValidatedAudio,
    storage: VoiceMessageStorage,
) -> VoiceMessageUploadResponse:
    """Store validated audio, persist its metadata, and compensate on DB failure."""

    storage_key = storage.save(staged_audio_path)
    try:
        if db.get_bind().dialect.name == "sqlite":
            db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        family, _membership = get_active_family_membership(db, sender_id, family_id, lock=True)
        message = VoiceMessage(
            family_id=family.id,
            sender_id=sender_id,
            original_language=original_language,
            original_audio_path=storage_key,
            original_audio_mime_type=audio.mime_type,
            original_audio_size=audio.size,
            original_audio_duration=audio.duration,
            processing_status="pending",
        )
        db.add(message)
        db.flush()
        response = VoiceMessageUploadResponse(
            message_id=message.id,
            family_id=message.family_id,
            sender_id=message.sender_id,
            original_language=message.original_language,
            original_audio_mime_type=message.original_audio_mime_type,
            original_audio_size=message.original_audio_size,
            original_audio_duration=message.original_audio_duration,
            processing_status="pending",
            created_at=message.created_at,
        )
    except FamilyNotFoundError:
        _rollback(db)
        _delete_after_failure(storage, storage_key)
        raise
    except SQLAlchemyError as exc:
        _rollback(db)
        _delete_after_failure(storage, storage_key)
        raise VoiceMessagePersistenceError from exc
    except Exception:
        _rollback(db)
        _delete_after_failure(storage, storage_key)
        raise

    try:
        db.commit()
    except Exception as exc:
        rollback_succeeded = _rollback(db)
        commit_state = _is_message_committed(db, message.id, storage_key)
        if commit_state is True:
            logger.warning("Database commit raised after voice message %s became visible.", message.id)
            return response
        logger.error(
            "Could not confirm commit outcome for voice message %s (verification_found_row=%s, rollback_succeeded=%s); "
            "preserving audio key %s for reconciliation.",
            message.id,
            commit_state,
            rollback_succeeded,
            storage_key,
        )
        raise VoiceMessagePersistenceError from exc
    return response


def _rollback(db: Session) -> bool:
    try:
        db.rollback()
        return True
    except Exception:
        logger.exception("Could not roll back the voice-message database transaction.")
        return False


def _is_message_committed(db: Session, message_id: UUID, storage_key: str) -> bool | None:
    """Reconcile an ambiguous commit using a fresh read-only database session."""

    try:
        with Session(bind=db.get_bind()) as verification_db:
            message = verification_db.get(VoiceMessage, message_id)
            return message is not None and message.original_audio_path == storage_key
    except Exception:
        logger.exception("Could not verify the outcome of a voice-message database commit.")
        return None


def _delete_after_failure(storage: VoiceMessageStorage, storage_key: str) -> None:
    try:
        storage.delete(storage_key)
    except StorageError:
        logger.exception(
            "Failed to clean up private audio key %s after message persistence failed.",
            storage_key,
        )
