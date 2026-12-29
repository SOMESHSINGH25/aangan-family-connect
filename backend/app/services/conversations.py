"""Conversation access, creation, and persistent text-message operations."""

from __future__ import annotations

from collections import defaultdict
from uuid import UUID

from sqlalchemy import and_, exists, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models.conversation import (
    Conversation,
    ConversationMessage,
    ConversationParticipant,
)
from app.models.family import Family
from app.models.membership import FamilyMembership
from app.models.user import User
from app.models.voice_message import VoiceMessage
from app.schemas.conversation import (
    ConversationMessagePageResponse,
    ConversationMessageResponse,
    ConversationParticipantResponse,
    ConversationResponse,
    DirectConversationCreateRequest,
    TextMessageCreateRequest,
    VoiceMessageHistoryResponse,
    VoiceMessageTranslationHistoryResponse,
)
from app.services.families import FamilyNotFoundError, get_active_family_membership


class ConversationNotFoundError(LookupError):
    """Raised when a conversation is missing or inaccessible to the caller."""


class SelfConversationError(ValueError):
    """Raised when a user attempts to start a direct conversation with themselves."""


class ConversationConflictError(RuntimeError):
    """Raised when a stored direct conversation violates its participant invariant."""


class InvalidMessageCursorError(ValueError):
    """Raised when a message cursor does not belong to the requested conversation."""


def _direct_key(first_user_id: UUID, second_user_id: UUID) -> str:
    """Return a stable pair key independent of which participant starts the chat."""

    return ":".join(sorted((str(first_user_id), str(second_user_id))))


def _get_direct_conversation(
    db: Session, family_id: UUID, direct_key: str
) -> Conversation | None:
    return db.scalar(
        select(Conversation)
        .options(joinedload(Conversation.family))
        .where(
            Conversation.family_id == family_id,
            Conversation.kind == "direct",
            Conversation.direct_key == direct_key,
        )
    )


def _validate_direct_participants(
    db: Session, conversation: Conversation, expected_user_ids: set[UUID]
) -> None:
    participant_ids = set(
        db.scalars(
            select(ConversationParticipant.user_id).where(
                ConversationParticipant.conversation_id == conversation.id
            )
        ).all()
    )
    if participant_ids != expected_user_ids:
        raise ConversationConflictError(
            "Stored direct conversation does not contain its canonical participants."
        )


def _conversation_responses(
    db: Session, conversations: list[Conversation]
) -> list[ConversationResponse]:
    """Build conversation responses with active participants in batched queries."""

    if not conversations:
        return []

    participants_by_conversation: dict[UUID, list[ConversationParticipantResponse]] = defaultdict(list)
    family_conversation_ids = {
        conversation.id
        for conversation in conversations
        if conversation.kind == "family"
    }
    direct_conversation_ids = {
        conversation.id
        for conversation in conversations
        if conversation.kind == "direct"
    }

    if family_conversation_ids:
        family_rows = db.execute(
            select(
                Conversation.id,
                User.id,
                User.display_name,
            )
            .join(FamilyMembership, FamilyMembership.family_id == Conversation.family_id)
            .join(User, User.id == FamilyMembership.user_id)
            .where(
                Conversation.id.in_(family_conversation_ids),
                FamilyMembership.status == "active",
                User.is_active.is_(True),
            )
            .order_by(User.display_name.asc(), User.id.asc())
        ).all()
        for conversation_id, user_id, display_name in family_rows:
            participants_by_conversation[conversation_id].append(
                ConversationParticipantResponse(
                    user_id=user_id,
                    display_name=display_name,
                )
            )

    if direct_conversation_ids:
        direct_rows = db.execute(
            select(
                ConversationParticipant.conversation_id,
                User.id,
                User.display_name,
            )
            .join(
                Conversation,
                Conversation.id == ConversationParticipant.conversation_id,
            )
            .join(User, User.id == ConversationParticipant.user_id)
            .join(
                FamilyMembership,
                and_(
                    FamilyMembership.family_id == Conversation.family_id,
                    FamilyMembership.user_id == User.id,
                ),
            )
            .where(
                ConversationParticipant.conversation_id.in_(direct_conversation_ids),
                FamilyMembership.status == "active",
                User.is_active.is_(True),
            )
            .order_by(User.display_name.asc(), User.id.asc())
        ).all()
        for conversation_id, user_id, display_name in direct_rows:
            participants_by_conversation[conversation_id].append(
                ConversationParticipantResponse(
                    user_id=user_id,
                    display_name=display_name,
                )
            )

    return [
        ConversationResponse(
            id=conversation.id,
            family_id=conversation.family_id,
            family_name=conversation.family.name,
            kind=conversation.kind,
            created_by=conversation.created_by,
            created_at=conversation.created_at,
            updated_at=conversation.updated_at,
            participants=participants_by_conversation[conversation.id],
        )
        for conversation in conversations
    ]


def list_conversations(db: Session, user_id: UUID) -> list[ConversationResponse]:
    """List active family conversations and direct conversations the user joined."""

    active_family_ids = (
        select(FamilyMembership.family_id)
        .join(Family, Family.id == FamilyMembership.family_id)
        .where(
            FamilyMembership.user_id == user_id,
            FamilyMembership.status == "active",
            Family.is_active.is_(True),
        )
    )
    is_direct_participant = exists(
        select(1).where(
            ConversationParticipant.conversation_id == Conversation.id,
            ConversationParticipant.user_id == user_id,
        )
    )
    statement = (
        select(Conversation)
        .options(joinedload(Conversation.family))
        .where(
            Conversation.family_id.in_(active_family_ids),
            or_(
                Conversation.kind == "family",
                and_(Conversation.kind == "direct", is_direct_participant),
            ),
        )
        .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
    )
    conversations = list(db.scalars(statement).all())
    return _conversation_responses(db, conversations)


def get_accessible_conversation(
    db: Session, user_id: UUID, conversation_id: UUID
) -> Conversation:
    conversation = db.scalar(
        select(Conversation)
        .options(joinedload(Conversation.family))
        .where(Conversation.id == conversation_id)
    )
    if conversation is None:
        raise ConversationNotFoundError

    try:
        get_active_family_membership(db, user_id, conversation.family_id)
    except FamilyNotFoundError as exc:
        raise ConversationNotFoundError from exc

    if conversation.kind == "direct":
        is_participant = db.scalar(
            select(
                exists().where(
                    ConversationParticipant.conversation_id == conversation.id,
                    ConversationParticipant.user_id == user_id,
                )
            )
        )
        if not is_participant:
            raise ConversationNotFoundError

    return conversation


def get_conversation(
    db: Session, user_id: UUID, conversation_id: UUID
) -> ConversationResponse:
    """Get one conversation only when the caller can access its family and kind."""

    conversation = get_accessible_conversation(db, user_id, conversation_id)
    return _conversation_responses(db, [conversation])[0]


def get_accessible_voice_message_conversation(
    db: Session,
    user_id: UUID,
    family_id: UUID,
    voice_message: VoiceMessage,
) -> Conversation | None:
    """Authorize a voice operation and return its linked conversation, if any."""

    if voice_message.family_id != family_id:
        raise ConversationNotFoundError
    if voice_message.conversation_message_id is None:
        try:
            get_active_family_membership(db, user_id, family_id)
        except FamilyNotFoundError as exc:
            raise ConversationNotFoundError from exc
        return None

    envelope = db.get(ConversationMessage, voice_message.conversation_message_id)
    if envelope is None:
        raise ConversationNotFoundError
    conversation = get_accessible_conversation(db, user_id, envelope.conversation_id)
    if conversation.family_id != family_id or envelope.kind != "voice":
        raise ConversationNotFoundError
    return conversation


def create_or_get_direct_conversation(
    db: Session,
    actor_id: UUID,
    family_id: UUID,
    request: DirectConversationCreateRequest,
) -> tuple[ConversationResponse, bool]:
    """Create one canonical direct conversation or return the existing one."""

    participant_id = request.participant_id
    if participant_id == actor_id:
        raise SelfConversationError

    try:
        get_active_family_membership(db, actor_id, family_id, lock=True)
    except FamilyNotFoundError as exc:
        raise ConversationNotFoundError from exc

    target_membership = db.scalar(
        select(FamilyMembership)
        .join(User, User.id == FamilyMembership.user_id)
        .where(
            FamilyMembership.family_id == family_id,
            FamilyMembership.user_id == participant_id,
            FamilyMembership.status == "active",
            User.is_active.is_(True),
        )
        .with_for_update()
    )
    if target_membership is None:
        raise ConversationNotFoundError

    direct_key = _direct_key(actor_id, participant_id)
    expected_user_ids = {actor_id, participant_id}
    existing = _get_direct_conversation(db, family_id, direct_key)
    if existing is not None:
        _validate_direct_participants(db, existing, expected_user_ids)
        return _conversation_responses(db, [existing])[0], False

    try:
        conversation = Conversation(
            family_id=family_id,
            kind="direct",
            direct_key=direct_key,
            created_by=actor_id,
        )
        db.add(conversation)
        db.flush()
        db.add_all(
            [
                ConversationParticipant(conversation_id=conversation.id, user_id=actor_id),
                ConversationParticipant(conversation_id=conversation.id, user_id=participant_id),
            ]
        )
        db.commit()
        db.refresh(conversation)
    except IntegrityError:
        db.rollback()
        existing = _get_direct_conversation(db, family_id, direct_key)
        if existing is None:
            raise
        _validate_direct_participants(db, existing, expected_user_ids)
        return _conversation_responses(db, [existing])[0], False
    except Exception:
        db.rollback()
        raise

    return _conversation_responses(db, [conversation])[0], True


def _voice_message_history(
    voice_message: VoiceMessage,
    viewer_id: UUID,
) -> VoiceMessageHistoryResponse:
    recipient_translations = [
        VoiceMessageTranslationHistoryResponse(
            target_language=translation.target_language,
            translated_text=translation.translated_text,
            processing_status=translation.processing_status,
            translated_audio_status=translation.translated_audio_status,
            translated_audio_available=(
                translation.translated_audio_status == "completed"
                and bool(translation.translated_audio_path)
                and translation.translated_audio_mime_type == "audio/wav"
            ),
        )
        for translation in sorted(
            voice_message.translations,
            key=lambda item: (item.created_at, item.id),
        )
        if translation.recipient_id == viewer_id
    ]
    return VoiceMessageHistoryResponse(
        id=voice_message.id,
        original_language=voice_message.original_language,
        original_audio_mime_type=voice_message.original_audio_mime_type,
        original_audio_size=voice_message.original_audio_size,
        original_audio_duration=voice_message.original_audio_duration,
        original_audio_available=bool(voice_message.original_audio_path),
        processing_status=voice_message.processing_status,
        transcript=voice_message.transcript,
        transcription_available=bool((voice_message.transcript or "").strip()),
        translations=recipient_translations,
    )


def _message_response(
    message: ConversationMessage,
    viewer_id: UUID,
) -> ConversationMessageResponse:
    voice_message = message.voice_message if message.kind == "voice" else None
    voice_message_id = voice_message.id if voice_message is not None else None
    response = ConversationMessageResponse(
        id=message.id,
        conversation_id=message.conversation_id,
        sender_id=message.sender_id,
        sender_display_name=message.sender.display_name,
        kind=message.kind,
        body=message.body,
        voice_message_id=voice_message_id,
        created_at=message.created_at,
    )
    if voice_message is not None:
        response.voice_message = _voice_message_history(voice_message, viewer_id)
    return response


def get_conversation_message_response(
    db: Session,
    user_id: UUID,
    conversation_id: UUID,
    message_id: UUID,
) -> ConversationMessageResponse:
    """Fetch one authorized message, including recipient-filtered voice metadata."""

    get_accessible_conversation(db, user_id, conversation_id)
    message = db.scalar(
        select(ConversationMessage)
        .options(
            joinedload(ConversationMessage.sender),
            selectinload(ConversationMessage.voice_message).selectinload(
                VoiceMessage.translations
            ),
        )
        .where(
            ConversationMessage.id == message_id,
            ConversationMessage.conversation_id == conversation_id,
        )
    )
    if message is None:
        raise ConversationNotFoundError
    return _message_response(message, user_id)


def send_text_message(
    db: Session,
    user: User,
    conversation_id: UUID,
    request: TextMessageCreateRequest,
) -> ConversationMessageResponse:
    """Persist and return a text message authored by the authenticated user."""

    conversation = get_accessible_conversation(db, user.id, conversation_id)
    message = ConversationMessage(
        conversation_id=conversation.id,
        sender_id=user.id,
        kind="text",
        body=request.body,
    )
    try:
        db.add(message)
        db.flush()
        conversation.updated_at = message.created_at
        db.commit()
        db.refresh(message)
    except Exception:
        db.rollback()
        raise

    return _message_response(message, user.id)


def list_messages(
    db: Session,
    user_id: UUID,
    conversation_id: UUID,
    *,
    limit: int,
    before: UUID | None,
) -> ConversationMessagePageResponse:
    """Return the newest bounded page before a cursor, ordered chronologically."""

    get_accessible_conversation(db, user_id, conversation_id)
    cursor_message: ConversationMessage | None = None
    if before is not None:
        cursor_message = db.scalar(
            select(ConversationMessage).where(
                ConversationMessage.id == before,
                ConversationMessage.conversation_id == conversation_id,
            )
        )
        if cursor_message is None:
            raise InvalidMessageCursorError

    statement = select(ConversationMessage).options(
        joinedload(ConversationMessage.sender),
        selectinload(ConversationMessage.voice_message).selectinload(
            VoiceMessage.translations
        ),
    ).where(ConversationMessage.conversation_id == conversation_id)
    if cursor_message is not None:
        statement = statement.where(
            or_(
                ConversationMessage.created_at < cursor_message.created_at,
                and_(
                    ConversationMessage.created_at == cursor_message.created_at,
                    ConversationMessage.id < cursor_message.id,
                ),
            )
        )
    rows = list(
        db.scalars(
            statement.order_by(
                ConversationMessage.created_at.desc(),
                ConversationMessage.id.desc(),
            ).limit(limit + 1)
        ).all()
    )
    has_more = len(rows) > limit
    page = rows[:limit]
    page.reverse()
    next_cursor = page[0].id if has_more and page else None
    return ConversationMessagePageResponse(
        items=[_message_response(message, user_id) for message in page],
        next_cursor=next_cursor,
    )
