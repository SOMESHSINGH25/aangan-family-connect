"""Authenticated private family voice-message uploads."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterator
from pathlib import Path
from typing import BinaryIO, cast
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sarvamai.core.api_error import ApiError
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.datastructures import FormData, UploadFile
from starlette.responses import StreamingResponse

from app.core.config import get_settings
from app.core.dependencies import get_current_user
from app.core.languages import MAYURA_LANGUAGE_CODES
from app.db.session import get_db
from app.models.user import User
from app.models.voice_message import VoiceMessage
from app.schemas.conversation import ConversationMessageResponse
from app.schemas.translation import MAX_TRANSLATION_INPUT_LENGTH
from app.schemas.tts import BULBUL_LANGUAGE_CODES
from app.schemas.voice import (
    VoiceMessageAudioResponse,
    VoiceMessageTranscriptionResponse,
    VoiceMessageTranslationItemResponse,
    VoiceMessageTranslationsResponse,
    VoiceMessageUploadResponse,
)
from app.services.audio_upload import (
    MAX_DURATION_SECONDS,
    AudioDurationError,
    AudioTooLargeError,
    EmptyAudioError,
    InvalidAudioError,
    UnsupportedAudioError,
    copy_upload_to_temporary_file,
    effective_max_upload_bytes,
    validate_client_audio_metadata,
    validate_wav_file,
)
from app.services.families import FamilyNotFoundError, get_active_family_membership
from app.services.conversations import (
    ConversationNotFoundError,
    get_accessible_conversation,
    get_accessible_voice_message_conversation,
    get_conversation_message_response,
)
from app.services.private_audio_storage import (
    FilebasePrivateAudioStorage,
    LocalPrivateAudioStorage,
    StorageError,
    StoredAudioNotFoundError,
    VoiceMessageStorage,
)
from app.services.sarvam.client import SarvamConfigurationError
from app.services.sarvam.transcription import transcribe_audio
from app.services.sarvam.translation import translate_text
from app.services.sarvam.tts import synthesize_speech
from app.services.voice_message_speech import (
    AudioGenerationAlreadyRunningError,
    InvalidGeneratedAudioError,
    InvalidTranslatedAudioStateError,
    TranslatedAudioPersistenceError,
    TranslatedAudioClaim,
    VoiceMessageAudioNotFoundError,
    VoiceMessageTranslationNotReadyError,
    claim_translated_audio,
    complete_translated_audio,
    fail_translated_audio,
    get_translated_audio_key,
    stage_generated_wav,
)
from app.services.voice_message_transcription import (
    InvalidStoredAudioError,
    InvalidTranscriptionStateError,
    TranscriptionAlreadyRunningError,
    TranscriptionClaim,
    TranscriptionPersistenceError,
    VoiceMessageNotFoundError,
    claim_voice_message_transcription,
    complete_voice_message_transcription,
    fail_voice_message_transcription,
    read_stored_audio,
)
from app.services.voice_messages import VoiceMessagePersistenceError, create_voice_message
from app.services.voice_message_translations import (
    InvalidTranslationStateError,
    TranslationClaim,
    TranslationPersistenceError,
    TranslationRecipientUnavailableError,
    VoiceMessageNotFoundError as TranslationVoiceMessageNotFoundError,
    VoiceMessageNotTranslatableError,
    claim_recipient_translation,
    complete_recipient_translation,
    fail_recipient_translation,
    get_voice_message_translation_context,
)


router = APIRouter(prefix="/families", tags=["voice messages"])
conversation_router = APIRouter(prefix="/conversations", tags=["voice messages"])
logger = logging.getLogger(__name__)
AUTO_DETECT_LANGUAGE_CODE = "auto"
SOURCE_LANGUAGE_CODES = (*MAYURA_LANGUAGE_CODES, AUTO_DETECT_LANGUAGE_CODE)


def get_voice_message_storage() -> VoiceMessageStorage:
    """Provide private storage configured for the current environment."""

    settings = get_settings()
    if settings.voice_storage_backend == "filebase":
        return FilebasePrivateAudioStorage(
            access_key_id=settings.filebase_access_key_id or "",
            secret_access_key=settings.filebase_secret_access_key or "",
            bucket_name=settings.filebase_bucket_name or "",
            endpoint_url=settings.filebase_endpoint_url,
            region=settings.filebase_region,
        )
    return LocalPrivateAudioStorage(settings.voice_message_storage_dir)


def _record_audio_generation_failure(
    db: Session,
    claim: TranslatedAudioClaim,
    safe_error: str,
) -> None:
    try:
        fail_translated_audio(db, claim, safe_error)
    except VoiceMessageAudioNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Voice message translation not found.") from exc
    except Exception as exc:
        logger.exception("Could not persist audio failure state for translation %s.", claim.translation_id)
        raise HTTPException(
            status_code=500,
            detail="Translated audio processing state could not be updated.",
        ) from exc


def _stream_private_audio(audio_file: BinaryIO) -> Iterator[bytes]:
    try:
        while chunk := audio_file.read(64 * 1024):
            yield chunk
    finally:
        audio_file.close()


def _invalid_request() -> HTTPException:
    return HTTPException(status_code=400, detail="Invalid voice-message upload.")


VOICE_UPLOAD_OPENAPI_EXTRA = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "properties": {
                        "file": {"type": "string", "format": "binary"},
                        "original_language": {"type": "string", "default": "auto"},
                    },
                    "required": ["file"],
                }
            }
        },
    }
}


async def _receive_voice_upload(
    request: Request,
    *,
    family_id: UUID,
    conversation_id: UUID | None,
    sender_id: UUID,
    db: Session,
    storage: VoiceMessageStorage,
) -> VoiceMessageUploadResponse:
    request_content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if request_content_type != "multipart/form-data":
        raise HTTPException(status_code=415, detail="Upload must use multipart form data.")

    form: FormData | None = None
    staged_audio_path: Path | None = None
    try:
        form = await request.form(max_files=1, max_fields=1)
        if set(form.keys()) - {"file", "original_language"}:
            raise _invalid_request()

        files = form.getlist("file")
        languages = form.getlist("original_language")
        if (
            len(files) != 1
            or not isinstance(files[0], UploadFile)
            or len(languages) > 1
            or (languages and not isinstance(languages[0], str))
        ):
            raise _invalid_request()

        uploaded_file = cast(UploadFile, files[0])
        original_language = languages[0].strip() if languages else AUTO_DETECT_LANGUAGE_CODE
        if original_language not in SOURCE_LANGUAGE_CODES:
            raise HTTPException(status_code=422, detail="Unsupported original language.")

        try:
            validate_client_audio_metadata(uploaded_file.filename, uploaded_file.content_type)
        except UnsupportedAudioError as exc:
            raise HTTPException(
                status_code=415,
                detail="Unsupported audio format. Upload a WAV file with a matching filename and MIME type.",
            ) from exc

        try:
            staged_audio_path, size = await asyncio.to_thread(
                copy_upload_to_temporary_file,
                uploaded_file.file,
            )
            audio = await asyncio.to_thread(validate_wav_file, staged_audio_path, size)
        except EmptyAudioError as exc:
            raise HTTPException(status_code=400, detail="The audio file is empty.") from exc
        except AudioTooLargeError as exc:
            raise HTTPException(status_code=413, detail="The audio file exceeds the allowed size limit.") from exc
        except AudioDurationError as exc:
            raise HTTPException(
                status_code=400,
                detail="Voice messages can be up to 30 seconds long.",
            ) from exc
        except InvalidAudioError as exc:
            raise HTTPException(status_code=400, detail="The WAV file is invalid or incomplete.") from exc

        try:
            return await create_voice_message(
                db,
                family_id=family_id,
                sender_id=sender_id,
                original_language=original_language,
                staged_audio_path=staged_audio_path,
                audio=audio,
                storage=storage,
                conversation_id=conversation_id,
            )
        except FamilyNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Family not found.") from exc
        except ConversationNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Conversation not found.") from exc
        except StorageError as exc:
            raise HTTPException(status_code=503, detail="Private audio storage is unavailable.") from exc
        except VoiceMessagePersistenceError as exc:
            raise HTTPException(status_code=500, detail="The voice message could not be saved.") from exc
    finally:
        if staged_audio_path is not None:
            try:
                staged_audio_path.unlink(missing_ok=True)
            except OSError:
                logger.exception("Could not remove temporary voice-message upload.")
        if form is not None:
            await form.close()


@router.post(
    "/{family_id}/messages",
    response_model=VoiceMessageUploadResponse,
    status_code=status.HTTP_201_CREATED,
    openapi_extra=VOICE_UPLOAD_OPENAPI_EXTRA,
)
async def upload_family_voice_message(
    family_id: UUID,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: VoiceMessageStorage = Depends(get_voice_message_storage),
) -> VoiceMessageUploadResponse:
    """Upload a private PCM WAV message for an active family member."""

    try:
        get_active_family_membership(db, user.id, family_id)
    except FamilyNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Family not found.") from exc
    db.rollback()

    return await _receive_voice_upload(
        request,
        family_id=family_id,
        conversation_id=None,
        sender_id=user.id,
        db=db,
        storage=storage,
    )


@conversation_router.post(
    "/{conversation_id}/voice-messages",
    response_model=ConversationMessageResponse,
    response_model_exclude_unset=True,
    status_code=status.HTTP_201_CREATED,
    openapi_extra=VOICE_UPLOAD_OPENAPI_EXTRA,
)
async def upload_conversation_voice_message(
    conversation_id: UUID,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: VoiceMessageStorage = Depends(get_voice_message_storage),
) -> ConversationMessageResponse:
    """Upload audio to an authorized family or direct conversation."""

    try:
        conversation = get_accessible_conversation(db, user.id, conversation_id)
    except ConversationNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Conversation not found.") from exc
    db.rollback()

    uploaded = await _receive_voice_upload(
        request,
        family_id=conversation.family_id,
        conversation_id=conversation.id,
        sender_id=user.id,
        db=db,
        storage=storage,
    )
    envelope_id = db.scalar(
        select(VoiceMessage.conversation_message_id).where(
            VoiceMessage.id == uploaded.message_id,
            VoiceMessage.family_id == conversation.family_id,
        )
    )
    if envelope_id is None:
        logger.error(
            "Voice upload %s committed without its conversation envelope.",
            uploaded.message_id,
        )
        raise HTTPException(status_code=500, detail="The voice message could not be loaded.")

    try:
        return get_conversation_message_response(
            db,
            user.id,
            conversation.id,
            envelope_id,
        )
    except ConversationNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Conversation message not found.") from exc


def _record_transcription_failure(
    db: Session,
    claim: TranscriptionClaim,
    safe_error: str,
) -> None:
    try:
        fail_voice_message_transcription(db, claim, safe_error)
    except VoiceMessageNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Voice message not found.") from exc
    except Exception as exc:
        logger.exception("Could not persist failed transcription state for message %s.", claim.message_id)
        raise HTTPException(
            status_code=500,
            detail="The voice message processing state could not be updated.",
        ) from exc


@router.post(
    "/{family_id}/messages/{message_id}/transcribe",
    response_model=VoiceMessageTranscriptionResponse,
)
async def transcribe_family_voice_message(
    family_id: UUID,
    message_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: VoiceMessageStorage = Depends(get_voice_message_storage),
) -> VoiceMessageTranscriptionResponse:
    """Transcribe an existing private family voice message using Saaras v4."""

    try:
        claim_result = claim_voice_message_transcription(
            db,
            family_id=family_id,
            sender_id=user.id,
            message_id=message_id,
        )
    except (FamilyNotFoundError, VoiceMessageNotFoundError) as exc:
        raise HTTPException(status_code=404, detail="Voice message not found.") from exc
    except TranscriptionAlreadyRunningError as exc:
        raise HTTPException(status_code=409, detail="Voice message transcription is already in progress.") from exc
    except InvalidTranscriptionStateError as exc:
        raise HTTPException(status_code=409, detail="Voice message cannot be transcribed in its current state.") from exc
    except TranscriptionPersistenceError as exc:
        logger.exception("Could not claim transcription for message %s.", message_id)
        raise HTTPException(status_code=500, detail="Voice message transcription could not be started.") from exc

    if claim_result.completed_response is not None:
        return claim_result.completed_response
    claim = claim_result.claim
    if claim is None:
        raise HTTPException(status_code=500, detail="Voice message transcription could not be started.")

    if claim.duration is not None and claim.duration > MAX_DURATION_SECONDS:
        _record_transcription_failure(db, claim, "Voice messages can be up to 30 seconds long.")
        raise HTTPException(status_code=400, detail="Voice messages can be up to 30 seconds long.")

    try:
        audio = await asyncio.to_thread(
            read_stored_audio,
            storage,
            claim,
            maximum_size=effective_max_upload_bytes(),
        )
    except (StoredAudioNotFoundError, StorageError, InvalidStoredAudioError) as exc:
        _record_transcription_failure(db, claim, "Stored audio is unavailable or invalid.")
        raise HTTPException(status_code=503, detail="Stored audio is unavailable for transcription.") from exc

    language_code = (
        claim.original_language
        if claim.original_language in MAYURA_LANGUAGE_CODES
        else None
    )
    try:
        provider_response = await asyncio.to_thread(
            transcribe_audio,
            audio,
            filename=f"{claim.message_id}.wav",
            content_type=claim.mime_type,
            language_code=language_code,
            timeout_seconds=get_settings().sarvam_timeout_seconds,
        )
    except SarvamConfigurationError as exc:
        _record_transcription_failure(db, claim, "Speech transcription service is not configured.")
        raise HTTPException(status_code=503, detail="Speech transcription service is not configured.") from exc
    except ApiError as exc:
        if exc.status_code == 400:
            safe_error = "Speech transcription service rejected the audio."
            response_status = 400
            response_detail = "Speech transcription service rejected the audio."
        elif exc.status_code in {403, 429}:
            safe_error = "Speech transcription service is temporarily unavailable."
            response_status = 503
            response_detail = "Speech transcription service is temporarily unavailable."
        else:
            safe_error = "Speech transcription service is unavailable."
            response_status = 502
            response_detail = "Speech transcription service is unavailable."
        _record_transcription_failure(db, claim, safe_error)
        raise HTTPException(status_code=response_status, detail=response_detail) from exc
    except Exception as exc:
        logger.warning(
            "Speech transcription failed for message %s (%s).",
            message_id,
            type(exc).__name__,
        )
        _record_transcription_failure(db, claim, "Speech transcription service is unavailable.")
        raise HTTPException(status_code=502, detail="Speech transcription service is unavailable.") from exc

    transcript = getattr(provider_response, "transcript", None)
    if not isinstance(transcript, str) or not transcript.strip():
        _record_transcription_failure(db, claim, "Speech transcription service returned an invalid transcript.")
        raise HTTPException(
            status_code=502,
            detail="Speech transcription service returned an invalid response.",
        )

    try:
        return complete_voice_message_transcription(db, claim, transcript.strip())
    except VoiceMessageNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Voice message not found.") from exc
    except (InvalidTranscriptionStateError, TranscriptionPersistenceError) as exc:
        logger.exception("Could not persist transcript for message %s.", message_id)
        raise HTTPException(status_code=500, detail="The voice message transcript could not be saved.") from exc


def _record_translation_failure(
    db: Session,
    claim: TranslationClaim,
    safe_error: str,
) -> VoiceMessageTranslationItemResponse:
    try:
        return fail_recipient_translation(db, claim, safe_error)
    except TranslationVoiceMessageNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Voice message not found.") from exc
    except Exception as exc:
        logger.exception(
            "Could not persist failed translation %s for message %s.",
            claim.translation_id,
            claim.message_id,
        )
        raise HTTPException(
            status_code=500,
            detail="A recipient translation state could not be updated.",
        ) from exc


def _persist_translation(
    db: Session,
    claim: TranslationClaim,
    translated_text: str,
) -> VoiceMessageTranslationItemResponse:
    try:
        return complete_recipient_translation(db, claim, translated_text)
    except TranslationVoiceMessageNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Voice message not found.") from exc
    except Exception as exc:
        logger.exception(
            "Could not persist translation %s for message %s.",
            claim.translation_id,
            claim.message_id,
        )
        raise HTTPException(
            status_code=500,
            detail="A recipient translation could not be saved.",
        ) from exc


@router.post(
    "/{family_id}/messages/{message_id}/translate",
    response_model=VoiceMessageTranslationsResponse,
)
async def translate_family_voice_message(
    family_id: UUID,
    message_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> VoiceMessageTranslationsResponse:
    """Translate a completed family message for each active non-sender recipient."""

    try:
        context, recipients = get_voice_message_translation_context(
            db,
            family_id=family_id,
            requester_id=user.id,
            message_id=message_id,
        )
    except (FamilyNotFoundError, TranslationVoiceMessageNotFoundError) as exc:
        raise HTTPException(status_code=404, detail="Voice message not found.") from exc
    except VoiceMessageNotTranslatableError as exc:
        raise HTTPException(
            status_code=409,
            detail="Voice message transcription must be completed before translation.",
        ) from exc
    except TranslationPersistenceError as exc:
        logger.exception("Could not load translation recipients for message %s.", message_id)
        raise HTTPException(status_code=500, detail="Voice message translations could not be started.") from exc

    results: list[VoiceMessageTranslationItemResponse] = []
    for recipient in recipients:
        try:
            claim_result = claim_recipient_translation(db, context, recipient)
        except TranslationRecipientUnavailableError:
            continue
        except (FamilyNotFoundError, TranslationVoiceMessageNotFoundError) as exc:
            raise HTTPException(status_code=404, detail="Voice message not found.") from exc
        except VoiceMessageNotTranslatableError as exc:
            raise HTTPException(
                status_code=409,
                detail="Voice message transcription must be completed before translation.",
            ) from exc
        except (InvalidTranslationStateError, TranslationPersistenceError) as exc:
            logger.exception(
                "Could not claim recipient translation for message %s and recipient %s.",
                message_id,
                recipient.recipient_id,
            )
            raise HTTPException(status_code=500, detail="A recipient translation could not be started.") from exc

        if claim_result.claim is None:
            results.append(claim_result.item)
            continue

        claim = claim_result.claim
        if len(claim.source_text) > MAX_TRANSLATION_INPUT_LENGTH:
            results.append(
                _record_translation_failure(
                    db,
                    claim,
                    "Transcript exceeds the supported translation length.",
                )
            )
            continue
        if claim.source_language == claim.target_language:
            # Mayura rejects same-language requests. This is a valid identity
            # translation, and must not be treated as a provider failure.
            results.append(_persist_translation(db, claim, claim.source_text))
            continue
        try:
            provider_response = await asyncio.to_thread(
                translate_text,
                claim.source_text,
                source_language_code=claim.source_language,
                target_language_code=claim.target_language,
                timeout_seconds=get_settings().sarvam_timeout_seconds,
            )
        except SarvamConfigurationError:
            results.append(
                _record_translation_failure(db, claim, "Translation service is not configured.")
            )
            continue
        except ApiError as exc:
            provider_body = exc.body if isinstance(exc.body, dict) else {}
            provider_error = provider_body.get("error")
            provider_error = provider_error if isinstance(provider_error, dict) else {}
            logger.warning(
                "Mayura translation rejected message %s for recipient %s: status=%s code=%s request_id=%s",
                message_id,
                claim.recipient_id,
                exc.status_code,
                provider_error.get("code"),
                provider_error.get("request_id"),
            )
            if exc.status_code == 400:
                safe_error = "Translation provider rejected the request."
            elif exc.status_code == 429:
                safe_error = "Translation service is temporarily rate-limited."
            elif exc.status_code == 403:
                safe_error = "Translation service is not configured correctly."
            else:
                safe_error = "Translation service is unavailable."
            results.append(_record_translation_failure(db, claim, safe_error))
            continue
        except Exception as exc:
            logger.warning(
                "Mayura translation failed for message %s, recipient %s (%s).",
                message_id,
                claim.recipient_id,
                type(exc).__name__,
            )
            results.append(
                _record_translation_failure(db, claim, "Translation service is unavailable.")
            )
            continue

        translated_text = getattr(provider_response, "translated_text", None)
        if not isinstance(translated_text, str) or not translated_text.strip():
            results.append(
                _record_translation_failure(db, claim, "Translation service returned an invalid response.")
            )
            continue

        results.append(_persist_translation(db, claim, translated_text.strip()))

    if context.conversation_kind == "direct":
        results = [
            item for item in results if item.recipient_id == user.id
        ]
    return VoiceMessageTranslationsResponse(message_id=message_id, translations=results)


@router.post(
    "/{family_id}/messages/{message_id}/translations/{translation_id}/audio",
    response_model=VoiceMessageAudioResponse,
)
async def generate_family_translation_audio(
    family_id: UUID,
    message_id: UUID,
    translation_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: VoiceMessageStorage = Depends(get_voice_message_storage),
) -> VoiceMessageAudioResponse:
    """Generate private Bulbul WAV audio for the translation's recipient."""

    try:
        claim_result = claim_translated_audio(
            db,
            family_id=family_id,
            message_id=message_id,
            translation_id=translation_id,
            requester_id=user.id,
        )
    except (FamilyNotFoundError, VoiceMessageAudioNotFoundError) as exc:
        raise HTTPException(status_code=404, detail="Voice message translation not found.") from exc
    except VoiceMessageTranslationNotReadyError as exc:
        raise HTTPException(
            status_code=409,
            detail="The voice message translation is not ready for speech generation.",
        ) from exc
    except AudioGenerationAlreadyRunningError as exc:
        raise HTTPException(status_code=409, detail="Translated audio generation is already in progress.") from exc
    except InvalidTranslatedAudioStateError as exc:
        raise HTTPException(status_code=409, detail="Translated audio is in an invalid state.") from exc
    except TranslatedAudioPersistenceError as exc:
        logger.exception("Could not claim audio generation for translation %s.", translation_id)
        raise HTTPException(status_code=500, detail="Translated audio generation could not be started.") from exc

    if claim_result.claim is None:
        return claim_result.response
    claim = claim_result.claim

    if claim.target_language not in BULBUL_LANGUAGE_CODES:
        _record_audio_generation_failure(db, claim, "Recipient language is not supported for speech generation.")
        raise HTTPException(status_code=422, detail="The target language is not supported for speech generation.")

    try:
        provider_response = await asyncio.to_thread(
            synthesize_speech,
            claim.text,
            target_language_code=claim.target_language,
            timeout_seconds=get_settings().sarvam_timeout_seconds,
        )
    except SarvamConfigurationError as exc:
        _record_audio_generation_failure(db, claim, "Speech generation service is not configured.")
        raise HTTPException(status_code=503, detail="Speech generation service is not configured.") from exc
    except ApiError as exc:
        if exc.status_code in {403, 429}:
            safe_error = "Speech generation service is temporarily unavailable."
            response_status = 503
        else:
            safe_error = "Speech generation service rejected the request."
            response_status = 502
        _record_audio_generation_failure(db, claim, safe_error)
        raise HTTPException(
            status_code=response_status,
            detail="Speech generation service is unavailable.",
        ) from exc
    except Exception as exc:
        logger.warning(
            "Bulbul speech generation failed for translation %s (%s).",
            translation_id,
            type(exc).__name__,
        )
        _record_audio_generation_failure(db, claim, "Speech generation service is unavailable.")
        raise HTTPException(status_code=502, detail="Speech generation service is unavailable.") from exc

    staged_audio_path: Path | None = None
    try:
        try:
            staged_audio_path, _audio_size = await asyncio.to_thread(
                stage_generated_wav,
                provider_response,
                maximum_size=effective_max_upload_bytes(),
            )
        except InvalidGeneratedAudioError as exc:
            _record_audio_generation_failure(db, claim, "Speech generation service returned invalid audio.")
            raise HTTPException(status_code=502, detail="Speech generation service returned invalid audio.") from exc

        try:
            storage_key = await asyncio.to_thread(storage.save, staged_audio_path)
        except StorageError as exc:
            _record_audio_generation_failure(db, claim, "Private audio storage is unavailable.")
            raise HTTPException(status_code=503, detail="Private audio storage is unavailable.") from exc

        try:
            return complete_translated_audio(
                db,
                claim,
                storage_key=storage_key,
                storage=storage,
            )
        except (FamilyNotFoundError, VoiceMessageAudioNotFoundError) as exc:
            raise HTTPException(status_code=404, detail="Voice message translation not found.") from exc
        except (InvalidTranslatedAudioStateError, TranslatedAudioPersistenceError) as exc:
            logger.exception("Could not persist generated audio for translation %s.", translation_id)
            raise HTTPException(status_code=500, detail="Generated audio could not be saved.") from exc
    finally:
        if staged_audio_path is not None:
            try:
                staged_audio_path.unlink(missing_ok=True)
            except OSError:
                logger.exception("Could not remove temporary generated audio for translation %s.", translation_id)


@router.get(
    "/{family_id}/messages/{message_id}/translations/{translation_id}/audio",
    response_class=StreamingResponse,
)
async def play_family_translation_audio(
    family_id: UUID,
    message_id: UUID,
    translation_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: VoiceMessageStorage = Depends(get_voice_message_storage),
) -> StreamingResponse:
    """Stream a translation's private WAV only to its active intended recipient."""

    try:
        storage_key = get_translated_audio_key(
            db,
            family_id=family_id,
            message_id=message_id,
            translation_id=translation_id,
            requester_id=user.id,
        )
    except (FamilyNotFoundError, VoiceMessageAudioNotFoundError) as exc:
        raise HTTPException(status_code=404, detail="Translated audio not found.") from exc
    except TranslatedAudioPersistenceError as exc:
        logger.exception("Could not load generated audio metadata for translation %s.", translation_id)
        raise HTTPException(status_code=500, detail="Translated audio could not be loaded.") from exc

    try:
        audio_file = await asyncio.to_thread(storage.open, storage_key)
    except StoredAudioNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Translated audio not found.") from exc
    except StorageError as exc:
        raise HTTPException(status_code=503, detail="Translated audio is unavailable.") from exc

    return StreamingResponse(
        _stream_private_audio(audio_file),
        media_type="audio/wav",
        headers={
            "Content-Disposition": 'inline; filename="translated-voice.wav"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get(
    "/{family_id}/messages/{message_id}/audio",
    response_class=StreamingResponse,
)
async def play_original_voice_audio(
    family_id: UUID,
    message_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: VoiceMessageStorage = Depends(get_voice_message_storage),
) -> StreamingResponse:
    """Stream the original recording only to an authorized conversation participant."""

    voice_message = db.get(VoiceMessage, message_id)
    if voice_message is None:
        raise HTTPException(status_code=404, detail="Voice message not found.")

    try:
        get_accessible_voice_message_conversation(db, user.id, family_id, voice_message)
    except ConversationNotFoundError as exc:
        # Keep message existence and conversation membership indistinguishable.
        raise HTTPException(status_code=404, detail="Voice message not found.") from exc

    storage_key = voice_message.original_audio_path.strip()
    if not storage_key:
        raise HTTPException(status_code=404, detail="Original audio not found.")

    try:
        audio_file = await asyncio.to_thread(storage.open, storage_key)
    except StoredAudioNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Original audio not found.") from exc
    except StorageError as exc:
        raise HTTPException(status_code=503, detail="Original audio is unavailable.") from exc

    return StreamingResponse(
        _stream_private_audio(audio_file),
        media_type=voice_message.original_audio_mime_type,
        headers={
            "Content-Disposition": 'inline; filename="original-voice.wav"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
