"""Conversation persistence model tests."""

from datetime import timezone
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models import (
    Conversation,
    ConversationMessage,
    ConversationParticipant,
    Family,
    User,
    VoiceMessage,
)


def _family_members(db: Session) -> tuple[Family, User, User, User]:
    owner = User(
        email=f"owner-{uuid4()}@example.com",
        display_name="Owner",
        password_hash="not-used-in-model-tests",
    )
    first = User(
        email=f"first-{uuid4()}@example.com",
        display_name="First",
        password_hash="not-used-in-model-tests",
    )
    second = User(
        email=f"second-{uuid4()}@example.com",
        display_name="Second",
        password_hash="not-used-in-model-tests",
    )
    family = Family(name="Family", creator=owner)
    db.add_all([owner, first, second, family])
    db.flush()
    return family, owner, first, second


def _direct_key(first_id, second_id) -> str:
    return ":".join(sorted((str(first_id), str(second_id))))


def test_family_conversation_creation_and_relationships() -> None:
    with SessionLocal() as db:
        family, owner, _first, _second = _family_members(db)
        conversation = Conversation(family=family, kind="family", creator=owner)
        db.add(conversation)
        db.commit()

        assert conversation.id is not None
        assert conversation.family is family
        assert conversation.creator is owner
        assert conversation in family.conversations
        assert conversation.created_at.tzinfo == timezone.utc
        assert conversation.updated_at.tzinfo == timezone.utc


def test_family_conversation_is_unique_per_family() -> None:
    with SessionLocal() as db:
        family, owner, _first, _second = _family_members(db)
        db.add(Conversation(family=family, kind="family", creator=owner))
        db.commit()

        db.add(Conversation(family=family, kind="family", creator=owner))
        with pytest.raises(IntegrityError):
            db.commit()


def test_direct_conversation_is_unique_per_canonical_pair_in_a_family() -> None:
    with SessionLocal() as db:
        family, owner, first, second = _family_members(db)
        key = _direct_key(first.id, second.id)
        db.add(
            Conversation(
                family=family,
                kind="direct",
                direct_key=key,
                creator=owner,
            )
        )
        db.commit()

        db.add(
            Conversation(
                family=family,
                kind="direct",
                direct_key=key,
                creator=owner,
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()


def test_participant_pair_is_unique() -> None:
    with SessionLocal() as db:
        family, owner, first, _second = _family_members(db)
        conversation = Conversation(
            family=family,
            kind="direct",
            direct_key=_direct_key(owner.id, first.id),
            creator=owner,
        )
        db.add(conversation)
        db.flush()
        db.add(ConversationParticipant(conversation=conversation, user=first))
        db.commit()

        db.add(ConversationParticipant(conversation=conversation, user=first))
        with pytest.raises(IntegrityError):
            db.commit()


def test_text_and_voice_messages_link_without_duplicate_audio_fields() -> None:
    with SessionLocal() as db:
        family, owner, _first, _second = _family_members(db)
        conversation = Conversation(family=family, kind="family", creator=owner)
        text_message = ConversationMessage(
            conversation=conversation,
            sender=owner,
            kind="text",
            body="Hello from home.",
        )
        voice_envelope = ConversationMessage(
            conversation=conversation,
            sender=owner,
            kind="voice",
        )
        voice_message = VoiceMessage(
            family=family,
            sender=owner,
            original_language="hi-IN",
            original_audio_path="private/family/message.wav",
            original_audio_mime_type="audio/wav",
            original_audio_size=1024,
            conversation_message=voice_envelope,
        )
        db.add_all([text_message, voice_envelope, voice_message])
        db.commit()

        stored_text = db.scalar(
            select(ConversationMessage).where(ConversationMessage.id == text_message.id)
        )
        stored_voice = db.scalar(
            select(VoiceMessage).where(VoiceMessage.id == voice_message.id)
        )
        assert stored_text is not None
        assert stored_text.kind == "text"
        assert stored_text.body == "Hello from home."
        assert stored_voice is not None
        assert stored_voice.conversation_message is voice_envelope
        assert voice_envelope.voice_message is stored_voice
        assert voice_envelope.created_at.tzinfo == timezone.utc
        assert stored_voice.original_audio_path == "private/family/message.wav"


@pytest.mark.parametrize(
    "values",
    [
        {"kind": "other", "body": "Hello"},
        {"kind": "text", "body": None},
        {"kind": "text", "body": "  "},
    ],
)
def test_conversation_message_check_constraints(values: dict[str, str | None]) -> None:
    with SessionLocal() as db:
        family, owner, _first, _second = _family_members(db)
        conversation = Conversation(family=family, kind="family", creator=owner)
        db.add(conversation)
        db.flush()
        db.add(
            ConversationMessage(
                conversation=conversation,
                sender=owner,
                **values,
            )
        )

        with pytest.raises(IntegrityError):
            db.commit()


def test_voice_message_conversation_link_is_unique() -> None:
    with SessionLocal() as db:
        family, owner, _first, _second = _family_members(db)
        conversation = Conversation(family=family, kind="family", creator=owner)
        envelope = ConversationMessage(
            conversation=conversation,
            sender=owner,
            kind="voice",
        )
        db.add(envelope)
        db.flush()
        first_voice_message = VoiceMessage(
            family=family,
            sender=owner,
            original_language="hi-IN",
            original_audio_path="private/first.wav",
            original_audio_mime_type="audio/wav",
            original_audio_size=512,
            conversation_message=envelope,
        )
        second_voice_message = VoiceMessage(
            family=family,
            sender=owner,
            original_language="hi-IN",
            original_audio_path="private/second.wav",
            original_audio_mime_type="audio/wav",
            original_audio_size=512,
            conversation_message=envelope,
        )
        db.add_all([first_voice_message, second_voice_message])

        with pytest.raises(IntegrityError):
            db.commit()
