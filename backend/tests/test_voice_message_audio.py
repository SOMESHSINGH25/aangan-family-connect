"""Isolated API tests for recipient-only translated speech generation and playback."""

from __future__ import annotations

import base64
import io
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session as SQLAlchemySession

from app.api.voice_messages import get_voice_message_storage
from app.db.base import utc_now
from app.db.session import SessionLocal
from app.main import app
from app.models import Family, FamilyMembership, User, VoiceMessage, VoiceMessageTranslation
from app.services.private_audio_storage import LocalPrivateAudioStorage, StorageError


@pytest.fixture
def voice_audio_client(tmp_path: Path):
    previous_overrides = app.dependency_overrides.copy()
    storage = LocalPrivateAudioStorage(tmp_path / "private-audio")
    app.dependency_overrides[get_voice_message_storage] = lambda: storage
    try:
        with TestClient(app) as client:
            yield client, storage
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)


def _register(client: TestClient, email: str) -> str:
    response = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": "secure-test-password",
            "display_name": "Member",
            "preferred_language": "en-IN",
        },
    )
    assert response.status_code == 201
    return response.json()["access_token"]


def _create_translation(
    sender_email: str,
    recipient_email: str,
    other_email: str,
    *,
    message_status: str = "completed",
    translated_text: str | None = "Hello, how are you?",
    translation_status: str = "completed",
    audio_status: str = "pending",
    recipient_membership_status: str = "active",
) -> tuple[UUID, UUID, UUID]:
    with SessionLocal() as db:
        sender = db.query(User).filter(User.email == sender_email).one()
        recipient = db.query(User).filter(User.email == recipient_email).one()
        other = db.query(User).filter(User.email == other_email).one()
        family = Family(name=f"Family {uuid4()}", creator=sender, is_active=True)
        db.add(family)
        db.flush()
        for user, role, membership_status in (
            (sender, "owner", "active"),
            (recipient, "member", recipient_membership_status),
            (other, "member", "active"),
        ):
            db.add(
                FamilyMembership(
                    family_id=family.id,
                    user_id=user.id,
                    role=role,
                    status=membership_status,
                )
            )
        message = VoiceMessage(
            family_id=family.id,
            sender_id=sender.id,
            original_language="hi-IN",
            original_audio_path=f"{uuid4()}.wav",
            original_audio_mime_type="audio/wav",
            original_audio_size=100,
            original_audio_duration=1.0,
            transcript="नमस्ते",
            processing_status=message_status,
            processed_at=utc_now() if message_status == "completed" else None,
        )
        db.add(message)
        db.flush()
        translation = VoiceMessageTranslation(
            voice_message_id=message.id,
            recipient_id=recipient.id,
            target_language="en-IN",
            translated_text=translated_text,
            processing_status=translation_status,
            translated_audio_status=audio_status,
            processed_at=utc_now() if translation_status == "completed" else None,
        )
        db.add(translation)
        db.commit()
        return family.id, message.id, translation.id


def _audio_path(family_id: UUID, message_id: UUID, translation_id: UUID) -> str:
    return (
        f"/api/families/{family_id}/messages/{message_id}/"
        f"translations/{translation_id}/audio"
    )


def _wav_response() -> SimpleNamespace:
    stream = io.BytesIO()
    with wave.open(stream, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(16000)
        audio.writeframes(b"\0\0" * 16000)
    return SimpleNamespace(
        request_id="mock-request",
        audios=[base64.b64encode(stream.getvalue()).decode("ascii")],
    )


def _setup(client: TestClient):
    sender_email = "speech-sender@example.com"
    recipient_email = "speech-recipient@example.com"
    other_email = "speech-other@example.com"
    sender_token = _register(client, sender_email)
    recipient_token = _register(client, recipient_email)
    other_token = _register(client, other_email)
    family_id, message_id, translation_id = _create_translation(
        sender_email,
        recipient_email,
        other_email,
    )
    return family_id, message_id, translation_id, sender_token, recipient_token, other_token


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_recipient_generates_and_streams_private_wav(voice_audio_client) -> None:
    client, storage = voice_audio_client
    family_id, message_id, translation_id, _sender, recipient, _other = _setup(client)
    tts_response = _wav_response()

    with patch("app.api.voice_messages.synthesize_speech", return_value=tts_response) as synthesize:
        response = client.post(
            _audio_path(family_id, message_id, translation_id),
            headers=_auth(recipient),
        )

    assert response.status_code == 200
    body = response.json()
    assert body["translated_audio_status"] == "completed"
    assert body["translated_audio_mime_type"] == "audio/wav"
    assert "translated_audio_path" not in body
    assert "SARVAM_API_KEY" not in response.text
    synthesize.assert_called_once()
    assert synthesize.call_args.kwargs["target_language_code"] == "en-IN"
    assert synthesize.call_args.kwargs["timeout_seconds"] > 0

    with SessionLocal() as db:
        translation = db.get(VoiceMessageTranslation, translation_id)
        assert translation is not None
        assert translation.processing_status == "completed"
        assert translation.translated_audio_status == "completed"
        assert translation.translated_audio_mime_type == "audio/wav"
        assert translation.translated_audio_path is not None
        stored_key = translation.translated_audio_path
    with storage.open(stored_key) as stored_audio:
        assert stored_audio.read() == base64.b64decode(tts_response.audios[0])

    playback = client.get(_audio_path(family_id, message_id, translation_id), headers=_auth(recipient))
    assert playback.status_code == 200
    assert playback.headers["content-type"] == "audio/wav"
    assert playback.headers["cache-control"] == "private, no-store"
    assert playback.headers["x-content-type-options"] == "nosniff"
    assert playback.content == base64.b64decode(tts_response.audios[0])


def test_audio_generation_and_playback_are_private_to_translation_recipient(voice_audio_client) -> None:
    client, _storage = voice_audio_client
    family_id, message_id, translation_id, sender, _recipient, other = _setup(client)
    path = _audio_path(family_id, message_id, translation_id)

    for token in (sender, other):
        response = client.post(path, headers=_auth(token))
        assert response.status_code == 404
        assert client.get(path, headers=_auth(token)).status_code == 404
    assert client.post(path).status_code == 401


def test_suspended_translation_recipient_cannot_generate_or_play_audio(voice_audio_client) -> None:
    client, _storage = voice_audio_client
    sender_email = "suspended-sender@example.com"
    recipient_email = "suspended-recipient@example.com"
    other_email = "suspended-other@example.com"
    _register(client, sender_email)
    recipient = _register(client, recipient_email)
    _register(client, other_email)
    family_id, message_id, translation_id = _create_translation(
        sender_email,
        recipient_email,
        other_email,
        recipient_membership_status="suspended",
    )
    path = _audio_path(family_id, message_id, translation_id)

    assert client.post(path, headers=_auth(recipient)).status_code == 404
    assert client.get(path, headers=_auth(recipient)).status_code == 404


def test_simultaneous_requests_claim_audio_generation_only_once(voice_audio_client) -> None:
    client, _storage = voice_audio_client
    family_id, message_id, translation_id, _sender, recipient, _other = _setup(client)
    provider_started = Event()
    release_provider = Event()

    def slow_synthesize(*_args, **_kwargs):
        provider_started.set()
        assert release_provider.wait(timeout=10)
        return _wav_response()

    with patch("app.api.voice_messages.synthesize_speech", side_effect=slow_synthesize) as synthesize:
        with ThreadPoolExecutor(max_workers=1) as executor:
            first_request = executor.submit(
                client.post,
                _audio_path(family_id, message_id, translation_id),
                headers=_auth(recipient),
            )
            assert provider_started.wait(timeout=10)
            second = client.post(
                _audio_path(family_id, message_id, translation_id),
                headers=_auth(recipient),
            )
            release_provider.set()
            first = first_request.result(timeout=10)

    assert first.status_code == 200
    assert second.status_code == 409
    synthesize.assert_called_once()


@pytest.mark.parametrize(
    ("translated_text", "translation_status"),
    [
        ("   ", "completed"),
        ("Hello", "processing"),
    ],
)
def test_requires_completed_nonempty_translation(
    voice_audio_client,
    translated_text: str,
    translation_status: str,
) -> None:
    client, _storage = voice_audio_client
    sender_email = "not-ready-sender@example.com"
    recipient_email = "not-ready-recipient@example.com"
    other_email = "not-ready-other@example.com"
    _register(client, sender_email)
    recipient = _register(client, recipient_email)
    _register(client, other_email)
    family_id, message_id, translation_id = _create_translation(
        sender_email,
        recipient_email,
        other_email,
        translated_text=translated_text,
        translation_status=translation_status,
    )

    with patch("app.api.voice_messages.synthesize_speech") as synthesize:
        response = client.post(
            _audio_path(family_id, message_id, translation_id),
            headers=_auth(recipient),
        )
    assert response.status_code == 409
    synthesize.assert_not_called()


def test_completed_audio_request_is_idempotent(voice_audio_client) -> None:
    client, _storage = voice_audio_client
    family_id, message_id, translation_id, _sender, recipient, _other = _setup(client)

    with patch("app.api.voice_messages.synthesize_speech", return_value=_wav_response()) as synthesize:
        first = client.post(_audio_path(family_id, message_id, translation_id), headers=_auth(recipient))
        second = client.post(_audio_path(family_id, message_id, translation_id), headers=_auth(recipient))

    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    synthesize.assert_called_once()


def test_existing_processing_claim_rejects_duplicate_generation(voice_audio_client) -> None:
    client, _storage = voice_audio_client
    sender_email = "processing-sender@example.com"
    recipient_email = "processing-recipient@example.com"
    other_email = "processing-other@example.com"
    _register(client, sender_email)
    recipient = _register(client, recipient_email)
    _register(client, other_email)
    family_id, message_id, translation_id = _create_translation(
        sender_email,
        recipient_email,
        other_email,
        audio_status="processing",
    )

    with patch("app.api.voice_messages.synthesize_speech") as synthesize:
        response = client.post(
            _audio_path(family_id, message_id, translation_id),
            headers=_auth(recipient),
        )
    assert response.status_code == 409
    synthesize.assert_not_called()


def test_provider_failure_is_safe_and_retryable(voice_audio_client) -> None:
    client, storage = voice_audio_client
    family_id, message_id, translation_id, _sender, recipient, _other = _setup(client)

    with patch(
        "app.api.voice_messages.synthesize_speech",
        side_effect=RuntimeError("secret provider detail"),
    ) as synthesize:
        response = client.post(
            _audio_path(family_id, message_id, translation_id),
            headers=_auth(recipient),
        )
    assert response.status_code == 502
    assert "secret provider detail" not in response.text
    with SessionLocal() as db:
        translation = db.get(VoiceMessageTranslation, translation_id)
        assert translation is not None
        assert translation.processing_status == "completed"
        assert translation.translated_audio_status == "failed"
        assert "secret" not in (translation.translated_audio_error or "")
    assert list(storage.root.glob("*.wav")) == []

    with patch("app.api.voice_messages.synthesize_speech", return_value=_wav_response()):
        retry = client.post(
            _audio_path(family_id, message_id, translation_id),
            headers=_auth(recipient),
        )
    assert retry.status_code == 200
    synthesize.assert_called_once()


def test_invalid_provider_audio_marks_generation_failed(voice_audio_client) -> None:
    client, _storage = voice_audio_client
    family_id, message_id, translation_id, _sender, recipient, _other = _setup(client)

    with patch(
        "app.api.voice_messages.synthesize_speech",
        return_value=SimpleNamespace(request_id="mock-request", audios=["not-base64!"]),
    ):
        response = client.post(
            _audio_path(family_id, message_id, translation_id),
            headers=_auth(recipient),
        )
    assert response.status_code == 502
    with SessionLocal() as db:
        translation = db.get(VoiceMessageTranslation, translation_id)
        assert translation is not None
        assert translation.translated_audio_status == "failed"
        assert translation.translated_audio_path is None


def test_storage_failure_marks_audio_failed_without_exposing_storage_details(voice_audio_client) -> None:
    client, storage = voice_audio_client
    family_id, message_id, translation_id, _sender, recipient, _other = _setup(client)

    with (
        patch.object(storage, "save", side_effect=StorageError("private path")),
        patch("app.api.voice_messages.synthesize_speech", return_value=_wav_response()),
    ):
        response = client.post(
            _audio_path(family_id, message_id, translation_id),
            headers=_auth(recipient),
        )
    assert response.status_code == 503
    assert "private path" not in response.text
    with SessionLocal() as db:
        translation = db.get(VoiceMessageTranslation, translation_id)
        assert translation is not None
        assert translation.translated_audio_status == "failed"
        assert translation.translated_audio_path is None
    assert list(storage.root.glob("*.wav")) == []


def test_database_commit_failure_deletes_unreferenced_generated_file(voice_audio_client) -> None:
    client, storage = voice_audio_client
    family_id, message_id, translation_id, _sender, recipient, _other = _setup(client)
    original_commit = SQLAlchemySession.commit
    commit_count = 0

    def fail_audio_commit(db: SQLAlchemySession) -> None:
        nonlocal commit_count
        commit_count += 1
        if commit_count == 2:
            raise SQLAlchemyError("simulated commit failure")
        original_commit(db)

    with (
        patch.object(SQLAlchemySession, "commit", autospec=True, side_effect=fail_audio_commit),
        patch("app.api.voice_messages.synthesize_speech", return_value=_wav_response()),
    ):
        response = client.post(
            _audio_path(family_id, message_id, translation_id),
            headers=_auth(recipient),
        )

    assert response.status_code == 500
    assert list(storage.root.glob("*.wav")) == []
    with SessionLocal() as db:
        translation = db.get(VoiceMessageTranslation, translation_id)
        assert translation is not None
        assert translation.translated_audio_path is None
        assert translation.translated_audio_status == "failed"
