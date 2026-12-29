"""Voice-message upload persistence and storage compensation."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.conversation import Conversation, ConversationMessage
from app.models.voice_message import VoiceMessage
from app.schemas.conversation import ConversationMessageKind
from app.schemas.voice import VoiceMessageUploadResponse
from app.services.audio_upload import ValidatedAudio
from app.services.conversations import (
    ConversationNotFoundError,
    get_accessible_conversation,
)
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
    conversation_id: UUID | None = None,
) -> VoiceMessageUploadResponse:
    """Store validated audio and atomically persist its message envelope and metadata."""

    storage_key = await asyncio.to_thread(storage.save, staged_audio_path)
    try:
        if db.get_bind().dialect.name == "sqlite":
            db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        family, _membership = get_active_family_membership(db, sender_id, family_id, lock=True)
        if conversation_id is None:
            conversation = db.scalar(
                select(Conversation).where(
                    Conversation.family_id == family.id,
                    Conversation.kind == "family",
                )
            )
            if conversation is None:
                conversation = Conversation(
                    family_id=family.id,
                    kind="family",
                    created_by=family.created_by,
                )
                db.add(conversation)
                db.flush()
        else:
            try:
                conversation = get_accessible_conversation(db, sender_id, conversation_id)
            except ConversationNotFoundError:
                raise
            if conversation.family_id != family.id:
                raise ConversationNotFoundError

        envelope = ConversationMessage(
            conversation_id=conversation.id,
            sender_id=sender_id,
            kind="voice",
        )
        db.add(envelope)
        db.flush()
        message = VoiceMessage(
            family_id=family.id,
            sender_id=sender_id,
            original_language=original_language,
            original_audio_path=storage_key,
            original_audio_mime_type=audio.mime_type,
            original_audio_size=audio.size,
            original_audio_duration=audio.duration,
            processing_status="pending",
            conversation_message_id=envelope.id,
        )
        db.add(message)
        db.flush()
        conversation.updated_at = envelope.created_at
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
    except ConversationNotFoundError:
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
        if commit_state is False:
            _delete_after_failure(storage, storage_key)
        logger.error(
            "Could not confirm commit outcome for voice message %s (verification_found_row=%s, rollback_succeeded=%s).",
            message.id,
            commit_state,
            rollback_succeeded,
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
            return (
                message is not None
                and message.original_audio_path == storage_key
                and message.conversation_message_id is not None
            )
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
