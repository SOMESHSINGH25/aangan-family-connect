"""Bulbul synthesis and private-audio state for recipient translations."""

from __future__ import annotations

import base64
import binascii
import logging
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.voice_message import VoiceMessage, VoiceMessageTranslation
from app.schemas.tts import BULBUL_LANGUAGE_CODES
from app.schemas.voice import TranslatedAudioStatus, VoiceMessageAudioResponse
from app.services.conversations import (
    ConversationNotFoundError,
    get_accessible_voice_message_conversation,
)
from app.services.audio_upload import (
    AudioUploadError,
    effective_max_upload_bytes,
    validate_wav_file,
)
from app.services.families import (
    FamilyNotFoundError,
    get_active_family_membership,
)
from app.services.private_audio_storage import (
    StorageError,
    StoredAudioNotFoundError,
    VoiceMessageStorage,
)


logger = logging.getLogger(__name__)
MAX_AUDIO_ERROR_LENGTH = 256
TRANSLATED_AUDIO_MIME_TYPE = "audio/wav"


class VoiceMessageAudioNotFoundError(LookupError):
    """The requested private translation audio is inaccessible or unavailable."""


class VoiceMessageTranslationNotReadyError(RuntimeError):
    """The translation does not have completed, non-empty text."""


class AudioGenerationAlreadyRunningError(RuntimeError):
    """Another request is currently generating this translation's audio."""


class InvalidTranslatedAudioStateError(RuntimeError):
    """The audio generation state is invalid or inconsistent."""


class TranslatedAudioPersistenceError(RuntimeError):
    """A translated-audio state change could not be persisted."""


class InvalidGeneratedAudioError(ValueError):
    """The TTS provider returned invalid or oversized WAV audio."""


@dataclass(frozen=True)
class TranslatedAudioClaim:
    translation_id: UUID
    message_id: UUID
    family_id: UUID
    recipient_id: UUID
    target_language: str
    text: str


@dataclass(frozen=True)
class AudioClaimResult:
    claim: TranslatedAudioClaim | None
    response: VoiceMessageAudioResponse


def claim_translated_audio(
    db: Session,
    *,
    family_id: UUID,
    message_id: UUID,
    translation_id: UUID,
    requester_id: UUID,
) -> AudioClaimResult:
    """Authorize the recipient and claim audio generation in a short transaction."""

    try:
        _begin_write_transaction(db)
        get_active_family_membership(db, requester_id, family_id, lock=True)
        row = db.execute(
            select(VoiceMessageTranslation, VoiceMessage)
            .join(VoiceMessage, VoiceMessage.id == VoiceMessageTranslation.voice_message_id)
            .where(
                VoiceMessageTranslation.id == translation_id,
                VoiceMessageTranslation.voice_message_id == message_id,
                VoiceMessage.family_id == family_id,
            )
            .with_for_update()
        ).one_or_none()
        if row is None:
            raise VoiceMessageAudioNotFoundError
        translation, voice_message = row
        if translation.recipient_id != requester_id:
            raise VoiceMessageAudioNotFoundError
        try:
            get_accessible_voice_message_conversation(
                db,
                requester_id,
                family_id,
                voice_message,
            )
        except ConversationNotFoundError as exc:
            raise VoiceMessageAudioNotFoundError from exc
        if translation.processing_status != "completed" or not (translation.translated_text or "").strip():
            raise VoiceMessageTranslationNotReadyError

        if translation.translated_audio_status == "completed":
            if not translation.translated_audio_path or translation.translated_audio_mime_type != TRANSLATED_AUDIO_MIME_TYPE:
                raise InvalidTranslatedAudioStateError
            response = _audio_response(translation)
            db.rollback()
            return AudioClaimResult(claim=None, response=response)
        if translation.translated_audio_status == "processing":
            raise AudioGenerationAlreadyRunningError
        if translation.translated_audio_status not in {"pending", "failed"}:
            raise InvalidTranslatedAudioStateError

        translation.translated_audio_status = "processing"
        translation.translated_audio_error = None
        db.flush()
        claim = TranslatedAudioClaim(
            translation_id=translation.id,
            message_id=message_id,
            family_id=family_id,
            recipient_id=requester_id,
            target_language=translation.target_language,
            text=translation.translated_text.strip(),
        )
        response = _audio_response(translation)
        db.commit()
        return AudioClaimResult(claim=claim, response=response)
    except (
        FamilyNotFoundError,
        VoiceMessageAudioNotFoundError,
        VoiceMessageTranslationNotReadyError,
        AudioGenerationAlreadyRunningError,
        InvalidTranslatedAudioStateError,
    ):
        db.rollback()
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        raise TranslatedAudioPersistenceError from exc
    except Exception:
        db.rollback()
        raise


def stage_generated_wav(response: object, *, maximum_size: int | None = None) -> tuple[Path, int]:
    """Decode bounded Bulbul WAV output to a validated, temporary file."""

    limit = effective_max_upload_bytes() if maximum_size is None else maximum_size
    audios = getattr(response, "audios", None)
    request_id = getattr(response, "request_id", None)
    if not request_id or not isinstance(audios, list) or not audios or not isinstance(audios[0], str):
        raise InvalidGeneratedAudioError
    encoded_audio = audios[0]
    if len(encoded_audio) > ((limit + 2) // 3) * 4:
        raise InvalidGeneratedAudioError

    try:
        audio_bytes = base64.b64decode(encoded_audio, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise InvalidGeneratedAudioError from exc
    if not audio_bytes or len(audio_bytes) > limit:
        raise InvalidGeneratedAudioError

    descriptor, temporary_name = tempfile.mkstemp(prefix="aangan-speech-", suffix=".wav")
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as target:
            target.write(audio_bytes)
            target.flush()
        validate_wav_file(temporary_path, len(audio_bytes))
    except (OSError, AudioUploadError) as exc:
        _remove_temporary_audio(temporary_path)
        raise InvalidGeneratedAudioError from exc
    except BaseException:
        _remove_temporary_audio(temporary_path)
        raise
    return temporary_path, len(audio_bytes)


def complete_translated_audio(
    db: Session,
    claim: TranslatedAudioClaim,
    *,
    storage_key: str,
    storage: VoiceMessageStorage,
) -> VoiceMessageAudioResponse:
    """Persist a generated storage key and reconcile ambiguous commit outcomes."""

    try:
        _begin_write_transaction(db)
        get_active_family_membership(db, claim.recipient_id, claim.family_id, lock=True)
        translation = _processing_translation(db, claim)
        voice_message = db.get(VoiceMessage, claim.message_id)
        if voice_message is None:
            raise VoiceMessageAudioNotFoundError
        try:
            get_accessible_voice_message_conversation(
                db,
                claim.recipient_id,
                claim.family_id,
                voice_message,
            )
        except ConversationNotFoundError as exc:
            raise VoiceMessageAudioNotFoundError from exc
        translation.translated_audio_path = storage_key
        translation.translated_audio_mime_type = TRANSLATED_AUDIO_MIME_TYPE
        translation.translated_audio_status = "completed"
        translation.translated_audio_error = None
        db.flush()
        response = _audio_response(translation)
    except (
        FamilyNotFoundError,
        VoiceMessageAudioNotFoundError,
        InvalidTranslatedAudioStateError,
    ):
        db.rollback()
        _delete_after_failure(storage, storage_key)
        _best_effort_mark_failed(db, claim)
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        _delete_after_failure(storage, storage_key)
        _best_effort_mark_failed(db, claim)
        raise TranslatedAudioPersistenceError from exc
    except Exception:
        db.rollback()
        _delete_after_failure(storage, storage_key)
        _best_effort_mark_failed(db, claim)
        raise

    try:
        db.commit()
    except Exception as exc:
        _rollback(db)
        commit_state = _verify_audio_commit(db, claim, storage_key)
        if commit_state is True:
            logger.warning(
                "Database commit raised after translated audio for translation %s became visible.",
                claim.translation_id,
            )
            return response
        if commit_state is False:
            _delete_after_failure(storage, storage_key)
            _best_effort_mark_failed(db, claim)
        else:
            logger.error(
                "Could not confirm translated-audio commit for translation %s; preserving key %s for reconciliation.",
                claim.translation_id,
                storage_key,
            )
        raise TranslatedAudioPersistenceError from exc
    return response


def fail_translated_audio(
    db: Session,
    claim: TranslatedAudioClaim,
    safe_error: str,
) -> None:
    """Persist a bounded error without changing the completed text translation."""

    try:
        _begin_write_transaction(db)
        translation = _processing_translation(db, claim)
        translation.translated_audio_status = "failed"
        translation.translated_audio_error = safe_error[:MAX_AUDIO_ERROR_LENGTH]
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        raise TranslatedAudioPersistenceError from exc
    except Exception:
        db.rollback()
        raise


def get_translated_audio_key(
    db: Session,
    *,
    family_id: UUID,
    message_id: UUID,
    translation_id: UUID,
    requester_id: UUID,
) -> str:
    """Return the opaque key only to the active family member who owns it."""

    try:
        db.rollback()
        get_active_family_membership(db, requester_id, family_id)
        row = db.execute(
            select(VoiceMessageTranslation, VoiceMessage)
            .join(VoiceMessage, VoiceMessage.id == VoiceMessageTranslation.voice_message_id)
            .where(
                VoiceMessageTranslation.id == translation_id,
                VoiceMessageTranslation.voice_message_id == message_id,
                VoiceMessage.family_id == family_id,
            )
        ).one_or_none()
        if row is None:
            raise VoiceMessageAudioNotFoundError
        translation, voice_message = row
        if (
            translation.recipient_id != requester_id
            or translation.translated_audio_status != "completed"
            or not translation.translated_audio_path
            or translation.translated_audio_mime_type != TRANSLATED_AUDIO_MIME_TYPE
        ):
            raise VoiceMessageAudioNotFoundError
        try:
            get_accessible_voice_message_conversation(
                db,
                requester_id,
                family_id,
                voice_message,
            )
        except ConversationNotFoundError as exc:
            raise VoiceMessageAudioNotFoundError from exc
        storage_key = translation.translated_audio_path
        db.rollback()
        return storage_key
    except (FamilyNotFoundError, VoiceMessageAudioNotFoundError):
        db.rollback()
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        raise TranslatedAudioPersistenceError from exc


def _processing_translation(db: Session, claim: TranslatedAudioClaim) -> VoiceMessageTranslation:
    translation = db.execute(
        select(VoiceMessageTranslation)
        .where(
            VoiceMessageTranslation.id == claim.translation_id,
            VoiceMessageTranslation.voice_message_id == claim.message_id,
            VoiceMessageTranslation.recipient_id == claim.recipient_id,
            VoiceMessageTranslation.target_language == claim.target_language,
            VoiceMessageTranslation.translated_audio_status == "processing",
        )
        .with_for_update()
    ).scalar_one_or_none()
    if translation is None:
        raise InvalidTranslatedAudioStateError
    try:
        get_active_family_membership(
            db,
            claim.recipient_id,
            claim.family_id,
            lock=True,
        )
        voice_message = db.get(VoiceMessage, claim.message_id)
        if voice_message is None:
            raise VoiceMessageAudioNotFoundError
        get_accessible_voice_message_conversation(
            db,
            claim.recipient_id,
            claim.family_id,
            voice_message,
        )
    except (FamilyNotFoundError, ConversationNotFoundError) as exc:
        raise VoiceMessageAudioNotFoundError from exc
    return translation


def _audio_response(translation: VoiceMessageTranslation) -> VoiceMessageAudioResponse:
    return VoiceMessageAudioResponse(
        message_id=translation.voice_message_id,
        translation_id=translation.id,
        recipient_id=translation.recipient_id,
        target_language=translation.target_language,
        translated_audio_status=_audio_status(translation.translated_audio_status),
        translated_audio_mime_type=translation.translated_audio_mime_type,
        translated_audio_error=translation.translated_audio_error,
        updated_at=translation.updated_at,
    )


def _audio_status(value: str) -> TranslatedAudioStatus:
    match value:
        case "pending":
            return "pending"
        case "processing":
            return "processing"
        case "completed":
            return "completed"
        case "failed":
            return "failed"
        case _:
            raise InvalidTranslatedAudioStateError


def _verify_audio_commit(db: Session, claim: TranslatedAudioClaim, storage_key: str) -> bool | None:
    try:
        with Session(bind=db.get_bind()) as verification_db:
            translation = verification_db.get(VoiceMessageTranslation, claim.translation_id)
            return (
                translation is not None
                and translation.voice_message_id == claim.message_id
                and translation.recipient_id == claim.recipient_id
                and translation.translated_audio_path == storage_key
                and translation.translated_audio_mime_type == TRANSLATED_AUDIO_MIME_TYPE
                and translation.translated_audio_status == "completed"
            )
    except Exception:
        logger.exception("Could not verify translated-audio database commit for translation %s.", claim.translation_id)
        return None


def _begin_write_transaction(db: Session) -> None:
    db.rollback()
    if db.get_bind().dialect.name == "sqlite":
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")


def _rollback(db: Session) -> bool:
    try:
        db.rollback()
        return True
    except Exception:
        logger.exception("Could not roll back translated-audio database transaction.")
        return False


def _delete_after_failure(storage: VoiceMessageStorage, storage_key: str) -> None:
    try:
        storage.delete(storage_key)
    except (StorageError, StoredAudioNotFoundError):
        logger.exception("Could not clean up generated private-audio key %s.", storage_key)


def _best_effort_mark_failed(db: Session, claim: TranslatedAudioClaim) -> None:
    try:
        fail_translated_audio(db, claim, "Generated audio could not be saved.")
    except Exception:
        logger.exception("Could not release audio generation claim for translation %s.", claim.translation_id)


def _remove_temporary_audio(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        logger.exception("Could not remove temporary generated-audio file.")
