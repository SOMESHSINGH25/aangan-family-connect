"""Voice message model tests."""

from datetime import timezone
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.base import utc_now
from app.db.session import SessionLocal
from app.models import Family, User, VoiceMessage, VoiceMessageTranslation


def _user(email: str, display_name: str) -> User:
    return User(email=email, display_name=display_name, password_hash="not-used-in-model-tests")


def _message_with_family(db: Session) -> VoiceMessage:
    sender = _user("sender@example.com", "Sender")
    family = Family(name="Family", creator=sender)
    message = VoiceMessage(
        family=family,
        sender=sender,
        original_language="hi-IN",
        original_audio_path="private/family/message.ogg",
        original_audio_mime_type="audio/ogg",
        original_audio_size=4096,
        original_audio_duration=2.5,
    )
    db.add(message)
    db.flush()
    return message


def test_voice_message_creation_and_relationships() -> None:
    with SessionLocal() as db:
        message = _message_with_family(db)
        family = message.family
        sender = message.sender
        db.commit()

        assert message.id is not None
        assert message.processing_status == "pending"
        assert message.transcript is None
        assert message.family is family
        assert message.sender is sender
        assert message in family.voice_messages
        assert message in sender.sent_voice_messages
        assert message.created_at.tzinfo == timezone.utc
        assert message.updated_at.tzinfo == timezone.utc
        assert message.processed_at is None


def test_translations_are_recipient_and_language_specific() -> None:
    with SessionLocal() as db:
        message = _message_with_family(db)
        first_recipient = _user("first@example.com", "First")
        second_recipient = _user("second@example.com", "Second")
        db.add_all([first_recipient, second_recipient])
        db.flush()

        hindi_translation = VoiceMessageTranslation(
            voice_message=message,
            recipient=first_recipient,
            target_language="hi-IN",
            translated_text="नमस्ते",
        )
        tamil_translation = VoiceMessageTranslation(
            voice_message=message,
            recipient=second_recipient,
            target_language="ta-IN",
            translated_audio_path="private/family/message-ta.ogg",
            translated_audio_mime_type="audio/ogg",
            processing_status="failed",
            processing_error="Translation generation failed",
        )
        db.add_all([hindi_translation, tamil_translation])
        db.commit()

        stored = db.scalar(select(VoiceMessage).where(VoiceMessage.id == message.id))
        assert stored is not None
        assert set(stored.translations) == {hindi_translation, tamil_translation}
        assert hindi_translation.voice_message is stored
        assert hindi_translation.recipient is first_recipient
        assert hindi_translation in first_recipient.received_voice_message_translations
        assert tamil_translation.translated_text is None
        assert tamil_translation.processing_status == "failed"
        assert stored.original_audio_path == "private/family/message.ogg"
        assert hindi_translation.created_at.tzinfo == timezone.utc


def test_duplicate_recipient_language_translation_is_rejected() -> None:
    with SessionLocal() as db:
        message = _message_with_family(db)
        recipient = _user("recipient@example.com", "Recipient")
        db.add(recipient)
        db.flush()
        db.add(
            VoiceMessageTranslation(
                voice_message=message,
                recipient=recipient,
                target_language="ta-IN",
            )
        )
        db.commit()
        db.add(
            VoiceMessageTranslation(
                voice_message=message,
                recipient=recipient,
                target_language="ta-IN",
            )
        )

        with pytest.raises(IntegrityError):
            db.commit()


@pytest.mark.parametrize(
    "invalid_foreign_key",
    ["family_id", "sender_id"],
)
def test_voice_message_rejects_unknown_foreign_keys(invalid_foreign_key: str) -> None:
    with SessionLocal() as db:
        message = _message_with_family(db)
        values: dict[str, object] = {
            "family_id": message.family.id,
            "sender_id": message.sender.id,
            "original_language": "en-IN",
            "original_audio_path": "private/original.wav",
            "original_audio_mime_type": "audio/wav",
            "original_audio_size": 1024,
        }
        values[invalid_foreign_key] = uuid4()
        db.add(VoiceMessage(**values))
        with pytest.raises(IntegrityError):
            db.commit()


@pytest.mark.parametrize("invalid_foreign_key", ["voice_message_id", "recipient_id"])
def test_translation_rejects_unknown_foreign_keys(invalid_foreign_key: str) -> None:
    with SessionLocal() as db:
        message = _message_with_family(db)
        recipient = _user("recipient@example.com", "Recipient")
        db.add(recipient)
        db.flush()
        values: dict[str, object] = {
            "voice_message_id": message.id,
            "recipient_id": recipient.id,
            "target_language": "en-IN",
        }
        values[invalid_foreign_key] = uuid4()
        db.add(VoiceMessageTranslation(**values))
        with pytest.raises(IntegrityError):
            db.commit()


@pytest.mark.parametrize(
    "overrides",
    [
        {"original_audio_size": 0},
        {"original_audio_duration": 0},
        {"original_language": " "},
        {"processing_status": "unknown"},
    ],
)
def test_voice_message_check_constraints(overrides: dict[str, object]) -> None:
    with SessionLocal() as db:
        message = _message_with_family(db)
        values: dict[str, object] = {
            "family": message.family,
            "sender": message.sender,
            "original_language": "en-IN",
            "original_audio_path": "private/audio.wav",
            "original_audio_mime_type": "audio/wav",
            "original_audio_size": 256,
        }
        values.update(overrides)
        db.add(VoiceMessage(**values))

        with pytest.raises(IntegrityError):
            db.commit()


@pytest.mark.parametrize(
    "overrides",
    [
        {"target_language": " "},
        {"processing_status": "unknown"},
        {"translated_audio_path": "private/translation.wav"},
    ],
)
def test_translation_check_constraints(overrides: dict[str, object]) -> None:
    with SessionLocal() as db:
        message = _message_with_family(db)
        recipient = _user("recipient@example.com", "Recipient")
        db.add(recipient)
        db.flush()
        values: dict[str, object] = {
            "voice_message": message,
            "recipient": recipient,
            "target_language": "en-IN",
        }
        values.update(overrides)
        db.add(VoiceMessageTranslation(**values))

        with pytest.raises(IntegrityError):
            db.commit()


def test_updated_at_changes_on_update_and_processed_at_is_optional() -> None:
    with SessionLocal() as db:
        message = _message_with_family(db)
        db.commit()
        original_updated_at = message.updated_at
        message.transcript = "Hello"
        message.processed_at = utc_now()
        message.processing_status = "completed"
        db.commit()

        assert message.updated_at >= original_updated_at
        assert message.processed_at is not None
        assert message.processed_at.tzinfo == timezone.utc


def test_timeline_and_recipient_lookup_indexes_exist() -> None:
    message_indexes = {index.name for index in VoiceMessage.__table__.indexes}
    translation_indexes = {index.name for index in VoiceMessageTranslation.__table__.indexes}

    assert "ix_voice_messages_family_created_at" in message_indexes
    assert "ix_voice_message_translations_recipient_message" in translation_indexes
