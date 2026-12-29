"""Recipient-specific Mayura translation state and concurrency handling."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID, uuid4

from sqlalchemy import and_, exists, select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.languages import MAYURA_LANGUAGE_CODES
from app.db.base import utc_now
from app.models.conversation import ConversationParticipant
from app.models.membership import FamilyMembership
from app.models.user import User
from app.models.voice_message import VoiceMessage, VoiceMessageTranslation
from app.schemas.voice import TranslationProcessingStatus, VoiceMessageTranslationItemResponse
from app.services.families import FamilyNotFoundError, get_active_family_membership
from app.services.conversations import (
    ConversationNotFoundError,
    get_accessible_voice_message_conversation,
)


MAX_TRANSLATION_ERROR_LENGTH = 256


class VoiceMessageNotFoundError(LookupError):
    """The message does not exist in the authorized family."""


class VoiceMessageNotTranslatableError(RuntimeError):
    """The source message has not completed transcription."""


class TranslationRecipientUnavailableError(LookupError):
    """A selected recipient is no longer an active family member."""


class TranslationPersistenceError(RuntimeError):
    """A translation claim or result could not be persisted."""


class InvalidTranslationStateError(RuntimeError):
    """A translation row has an invalid or conflicting processing state."""


@dataclass(frozen=True)
class TranslationContext:
    message_id: UUID
    family_id: UUID
    requester_id: UUID
    conversation_id: UUID | None
    conversation_kind: str | None
    sender_id: UUID


@dataclass(frozen=True)
class TranslationRecipient:
    recipient_id: UUID


@dataclass(frozen=True)
class TranslationClaim:
    translation_id: UUID
    message_id: UUID
    family_id: UUID
    requester_id: UUID
    conversation_id: UUID | None
    recipient_id: UUID
    target_language: str
    source_language: str
    source_text: str


@dataclass(frozen=True)
class TranslationClaimResult:
    claim: TranslationClaim | None
    item: VoiceMessageTranslationItemResponse


def get_voice_message_translation_context(
    db: Session,
    *,
    family_id: UUID,
    requester_id: UUID,
    message_id: UUID,
) -> tuple[TranslationContext, list[TranslationRecipient]]:
    """Authorize the caller and snapshot current active recipient IDs."""

    try:
        db.rollback()
        get_active_family_membership(db, requester_id, family_id)
        message = db.execute(
            select(VoiceMessage).where(
                VoiceMessage.id == message_id,
                VoiceMessage.family_id == family_id,
            )
        ).scalar_one_or_none()
        if message is None:
            raise VoiceMessageNotFoundError
        try:
            conversation = get_accessible_voice_message_conversation(
                db,
                requester_id,
                family_id,
                message,
            )
        except ConversationNotFoundError as exc:
            raise VoiceMessageNotFoundError from exc
        if (
            conversation is not None
            and conversation.kind == "direct"
            and message.sender_id == requester_id
        ):
            raise VoiceMessageNotFoundError
        if message.processing_status != "completed" or not (message.transcript or "").strip():
            raise VoiceMessageNotTranslatableError

        recipient_statement = select(User.id)
        if conversation is not None and conversation.kind == "direct":
            recipient_statement = recipient_statement.join(
                ConversationParticipant,
                and_(
                    ConversationParticipant.user_id == User.id,
                    ConversationParticipant.conversation_id == conversation.id,
                ),
            )
        recipient_ids = db.execute(
            recipient_statement
            .join(
                FamilyMembership,
                and_(
                    FamilyMembership.user_id == User.id,
                    FamilyMembership.family_id == family_id,
                    FamilyMembership.status == "active",
                ),
            )
            .where(
                User.is_active.is_(True),
                User.id != message.sender_id,
            )
            .order_by(User.id)
        ).scalars().all()
        context = TranslationContext(
            message_id=message.id,
            family_id=family_id,
            requester_id=requester_id,
            conversation_id=conversation.id if conversation is not None else None,
            conversation_kind=conversation.kind if conversation is not None else None,
            sender_id=message.sender_id,
        )
        recipients = [TranslationRecipient(recipient_id=recipient_id) for recipient_id in recipient_ids]
        db.rollback()
        return context, recipients
    except (FamilyNotFoundError, VoiceMessageNotFoundError, VoiceMessageNotTranslatableError):
        db.rollback()
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        raise TranslationPersistenceError from exc
    except Exception:
        db.rollback()
        raise


def claim_recipient_translation(
    db: Session,
    context: TranslationContext,
    recipient: TranslationRecipient,
) -> TranslationClaimResult:
    """Atomically create or claim a recipient/language translation row."""

    try:
        _begin_write_transaction(db)
        get_active_family_membership(
            db,
            context.requester_id,
            context.family_id,
            lock=True,
        )
        message = db.execute(
            select(VoiceMessage)
            .where(
                VoiceMessage.id == context.message_id,
                VoiceMessage.family_id == context.family_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if message is None:
            raise VoiceMessageNotFoundError
        try:
            conversation = get_accessible_voice_message_conversation(
                db,
                context.requester_id,
                context.family_id,
                message,
            )
        except ConversationNotFoundError as exc:
            raise VoiceMessageNotFoundError from exc
        if (
            (conversation.id if conversation is not None else None)
            != context.conversation_id
        ):
            raise VoiceMessageNotFoundError
        if message.processing_status != "completed" or not (message.transcript or "").strip():
            raise VoiceMessageNotTranslatableError

        recipient_statement = select(User)
        if conversation is not None and conversation.kind == "direct":
            recipient_statement = recipient_statement.join(
                ConversationParticipant,
                and_(
                    ConversationParticipant.user_id == User.id,
                    ConversationParticipant.conversation_id == conversation.id,
                ),
            )
        recipient_user = db.execute(
            recipient_statement
            .join(
                FamilyMembership,
                and_(
                    FamilyMembership.user_id == User.id,
                    FamilyMembership.family_id == context.family_id,
                    FamilyMembership.status == "active",
                ),
            )
            .where(
                User.id == recipient.recipient_id,
                User.id != message.sender_id,
                User.is_active.is_(True),
            )
            .with_for_update()
        ).scalar_one_or_none()
        if recipient_user is None:
            raise TranslationRecipientUnavailableError

        target_language = recipient_user.preferred_language
        insert_values = {
            "id": uuid4(),
            "voice_message_id": message.id,
            "recipient_id": recipient_user.id,
            "target_language": target_language,
            "processing_status": "pending",
            "created_at": utc_now(),
            "updated_at": utc_now(),
        }
        conflict_columns = ["voice_message_id", "recipient_id", "target_language"]
        dialect = db.get_bind().dialect.name
        if dialect == "sqlite":
            insert = sqlite_insert(VoiceMessageTranslation).values(**insert_values).on_conflict_do_nothing(
                index_elements=conflict_columns
            )
        elif dialect == "postgresql":
            insert = postgresql_insert(VoiceMessageTranslation).values(**insert_values).on_conflict_do_nothing(
                index_elements=conflict_columns
            )
        else:
            raise TranslationPersistenceError("The translation claim database is not supported.")
        db.execute(insert)

        translation = db.execute(
            select(VoiceMessageTranslation)
            .where(
                VoiceMessageTranslation.voice_message_id == message.id,
                VoiceMessageTranslation.recipient_id == recipient_user.id,
                VoiceMessageTranslation.target_language == target_language,
            )
            .with_for_update()
        ).scalar_one()
        if translation.processing_status in {"completed", "processing"}:
            item = _translation_response(translation)
            db.rollback()
            return TranslationClaimResult(claim=None, item=item)
        if translation.processing_status not in {"pending", "failed"}:
            raise InvalidTranslationStateError
        if target_language not in MAYURA_LANGUAGE_CODES:
            translation.processing_status = "failed"
            translation.processing_error = "Recipient language is not supported."
            translation.processed_at = utc_now()
            db.flush()
            item = _translation_response(translation)
            db.commit()
            return TranslationClaimResult(claim=None, item=item)

        translation.processing_status = "processing"
        translation.processing_error = None
        translation.translated_text = None
        translation.processed_at = None
        db.flush()
        claim = TranslationClaim(
            translation_id=translation.id,
            message_id=message.id,
            family_id=message.family_id,
            requester_id=context.requester_id,
            conversation_id=context.conversation_id,
            recipient_id=recipient_user.id,
            target_language=target_language,
            source_language=message.original_language,
            source_text=message.transcript.strip(),
        )
        db.commit()
        return TranslationClaimResult(claim=claim, item=_translation_response(translation))
    except (
        FamilyNotFoundError,
        VoiceMessageNotFoundError,
        VoiceMessageNotTranslatableError,
        TranslationRecipientUnavailableError,
        InvalidTranslationStateError,
    ):
        db.rollback()
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        raise TranslationPersistenceError from exc
    except Exception:
        db.rollback()
        raise


def complete_recipient_translation(
    db: Session,
    claim: TranslationClaim,
    translated_text: str,
) -> VoiceMessageTranslationItemResponse:
    translation = _processing_translation_for_update(db, claim)
    translation.translated_text = translated_text
    translation.processing_status = "completed"
    translation.processing_error = None
    translation.processed_at = utc_now()
    try:
        db.flush()
        item = _translation_response(translation)
        db.commit()
        return item
    except SQLAlchemyError as exc:
        db.rollback()
        raise TranslationPersistenceError from exc
    except Exception:
        db.rollback()
        raise


def fail_recipient_translation(
    db: Session,
    claim: TranslationClaim,
    safe_error: str,
) -> VoiceMessageTranslationItemResponse:
    translation = _processing_translation_for_update(db, claim)
    translation.processing_status = "failed"
    translation.processing_error = safe_error[:MAX_TRANSLATION_ERROR_LENGTH]
    translation.processed_at = utc_now()
    try:
        db.flush()
        item = _translation_response(translation)
        db.commit()
        return item
    except SQLAlchemyError as exc:
        db.rollback()
        raise TranslationPersistenceError from exc
    except Exception:
        db.rollback()
        raise


def _begin_write_transaction(db: Session) -> None:
    db.rollback()
    if db.get_bind().dialect.name == "sqlite":
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")


def _processing_translation_for_update(db: Session, claim: TranslationClaim) -> VoiceMessageTranslation:
    try:
        _begin_write_transaction(db)
        translation = db.execute(
            select(VoiceMessageTranslation)
            .where(
                VoiceMessageTranslation.id == claim.translation_id,
                VoiceMessageTranslation.voice_message_id == claim.message_id,
                VoiceMessageTranslation.recipient_id == claim.recipient_id,
                VoiceMessageTranslation.target_language == claim.target_language,
                VoiceMessageTranslation.processing_status == "processing",
            )
            .with_for_update()
        ).scalar_one_or_none()
        if translation is None:
            db.rollback()
            raise InvalidTranslationStateError
        message = db.get(VoiceMessage, claim.message_id)
        if message is None:
            db.rollback()
            raise VoiceMessageNotFoundError
        try:
            get_active_family_membership(
                db,
                claim.requester_id,
                claim.family_id,
                lock=True,
            )
            get_active_family_membership(
                db,
                claim.recipient_id,
                claim.family_id,
                lock=True,
            )
            conversation = get_accessible_voice_message_conversation(
                db,
                claim.requester_id,
                claim.family_id,
                message,
            )
        except FamilyNotFoundError as exc:
            db.rollback()
            raise VoiceMessageNotFoundError from exc
        except ConversationNotFoundError as exc:
            db.rollback()
            raise VoiceMessageNotFoundError from exc
        if (conversation.id if conversation is not None else None) != claim.conversation_id:
            db.rollback()
            raise VoiceMessageNotFoundError
        if conversation is not None and conversation.kind == "direct":
            recipient_is_participant = db.scalar(
                select(
                    exists().where(
                        ConversationParticipant.conversation_id == conversation.id,
                        ConversationParticipant.user_id == claim.recipient_id,
                    )
                )
            )
            if not recipient_is_participant:
                db.rollback()
                raise VoiceMessageNotFoundError
        return translation
    except SQLAlchemyError as exc:
        db.rollback()
        raise TranslationPersistenceError from exc
    except Exception:
        db.rollback()
        raise


def _translation_response(
    translation: VoiceMessageTranslation,
) -> VoiceMessageTranslationItemResponse:
    return VoiceMessageTranslationItemResponse(
        translation_id=translation.id,
        recipient_id=translation.recipient_id,
        target_language=translation.target_language,
        translated_text=translation.translated_text,
        processing_status=_translation_status(translation.processing_status),
        processing_error=translation.processing_error,
        created_at=translation.created_at,
        updated_at=translation.updated_at,
        processed_at=translation.processed_at,
    )


def _translation_status(value: str) -> TranslationProcessingStatus:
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
            raise InvalidTranslationStateError
