"""Isolated API tests for transcription of stored family voice messages."""

from __future__ import annotations

import io
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sarvamai.core.api_error import ApiError

from app.api.voice_messages import get_voice_message_storage
from app.core.config import get_settings
from app.db.session import SessionLocal
from app.main import app
from app.models import Family, FamilyMembership, User, VoiceMessage
from app.services.private_audio_storage import LocalPrivateAudioStorage
from app.services.sarvam.transcription import transcribe_audio


@pytest.fixture
def transcription_client(tmp_path: Path):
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
        json={"email": email, "password": "secure-test-password", "display_name": "Member"},
    )
    assert response.status_code == 201
    return response.json()["access_token"]


def _create_family(email: str, *, active: bool = True, membership_status: str = "active") -> UUID:
    with SessionLocal() as db:
        user = db.query(User).filter(User.email == email).one()
        family = Family(name=f"Family {uuid4()}", creator=user, is_active=active)
        db.add(family)
        db.flush()
        db.add(
            FamilyMembership(
                family=family,
                user=user,
                role="owner",
                status=membership_status,
            )
        )
        db.commit()
        return family.id


def _wav_bytes() -> bytes:
    stream = io.BytesIO()
    with wave.open(stream, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(8_000)
        audio.writeframes(b"\x00\x00" * 8_000)
    return stream.getvalue()


def _create_message(
    storage: LocalPrivateAudioStorage,
    family_id: UUID,
    email: str,
    *,
    original_language: str = "hi-IN",
    store_audio: bool = True,
) -> tuple[UUID, str]:
    content = _wav_bytes()
    storage_key = f"{uuid4()}.wav"
    if store_audio:
        staged_path = storage.root.parent / f"{uuid4()}.wav"
        staged_path.parent.mkdir(parents=True, exist_ok=True)
        staged_path.write_bytes(content)
        storage_key = storage.save(staged_path)
        staged_path.unlink()

    with SessionLocal() as db:
        user = db.query(User).filter(User.email == email).one()
        message = VoiceMessage(
            family_id=family_id,
            sender_id=user.id,
            original_language=original_language,
            original_audio_path=storage_key,
            original_audio_mime_type="audio/wav",
            original_audio_size=len(content),
            original_audio_duration=1.0,
            processing_status="pending",
        )
        db.add(message)
        db.commit()
        return message.id, storage_key


def _transcribe(client: TestClient, token: str, family_id: UUID, message_id: UUID):
    return client.post(
        f"/api/families/{family_id}/messages/{message_id}/transcribe",
        headers={"Authorization": f"Bearer {token}"},
    )


@pytest.mark.parametrize(
    ("language", "transcript"),
    [
        ("hi-IN", "नमस्ते, आप कैसे हैं?"),
        ("en-IN", "Hello, how are you?"),
    ],
)
def test_transcribes_stored_message_in_original_language(
    transcription_client,
    language: str,
    transcript: str,
) -> None:
    client, storage = transcription_client
    email = f"transcribe-{language.lower()}@example.com"
    token = _register(client, email)
    family_id = _create_family(email)
    message_id, storage_key = _create_message(
        storage,
        family_id,
        email,
        original_language=language,
    )
    provider = Mock(return_value=SimpleNamespace(transcript=transcript))

    with patch("app.api.voice_messages.transcribe_audio", provider):
        response = _transcribe(client, token, family_id, message_id)

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {
        "message_id",
        "transcript",
        "original_language",
        "processing_status",
        "created_at",
        "updated_at",
        "processed_at",
    }
    assert body["message_id"] == str(message_id)
    assert body["transcript"] == transcript
    assert body["original_language"] == language
    assert body["processing_status"] == "completed"
    assert body["processed_at"] is not None
    assert str(storage.root) not in response.text
    assert storage_key not in response.text
    provider.assert_called_once()
    assert provider.call_args.kwargs["language_code"] == language
    assert provider.call_args.kwargs["timeout_seconds"] == get_settings().sarvam_timeout_seconds

    with SessionLocal() as db:
        message = db.get(VoiceMessage, message_id)
        assert message is not None
        assert message.transcript == transcript
        assert message.processing_status == "completed"
        assert message.processing_error is None
        assert message.processed_at is not None
        assert message.updated_at >= message.created_at


def test_auto_language_uses_saaras_detection(transcription_client) -> None:
    client, storage = transcription_client
    email = "transcribe-auto@example.com"
    token = _register(client, email)
    family_id = _create_family(email)
    message_id, _storage_key = _create_message(
        storage,
        family_id,
        email,
        original_language="auto",
    )

    with patch(
        "app.api.voice_messages.transcribe_audio",
        return_value=SimpleNamespace(transcript="Detected speech."),
    ) as provider:
        response = _transcribe(client, token, family_id, message_id)

    assert response.status_code == 200
    assert provider.call_args.kwargs["language_code"] is None


def test_transcription_rejects_a_stored_message_above_thirty_seconds(transcription_client) -> None:
    client, storage = transcription_client
    email = "transcribe-too-long@example.com"
    token = _register(client, email)
    family_id = _create_family(email)
    message_id, _storage_key = _create_message(storage, family_id, email)

    with SessionLocal() as db:
        message = db.get(VoiceMessage, message_id)
        assert message is not None
        message.original_audio_duration = 30.01
        db.commit()

    with patch("app.api.voice_messages.transcribe_audio") as provider:
        response = _transcribe(client, token, family_id, message_id)

    assert response.status_code == 400
    assert response.json()["detail"] == "Voice messages can be up to 30 seconds long."
    provider.assert_not_called()


def test_transcribe_service_forwards_optional_configured_timeout() -> None:
    sdk_client = SimpleNamespace(
        speech_to_text=SimpleNamespace(
            transcribe=Mock(return_value=SimpleNamespace(transcript="Hello"))
        )
    )
    with patch(
        "app.services.sarvam.transcription.create_sarvam_client",
        return_value=sdk_client,
    ) as create_client:
        transcribe_audio(
            b"wav",
            filename="message.wav",
            content_type="audio/wav",
            language_code="en-IN",
            timeout_seconds=37.5,
        )

    create_client.assert_called_once_with(timeout=37.5)


@pytest.mark.parametrize("membership_status", ["suspended", "removed"])
def test_inactive_member_cannot_transcribe(transcription_client, membership_status: str) -> None:
    client, storage = transcription_client
    email = f"inactive-{membership_status}@example.com"
    token = _register(client, email)
    family_id = _create_family(email, membership_status=membership_status)
    message_id, _storage_key = _create_message(storage, family_id, email)

    with patch("app.api.voice_messages.transcribe_audio") as provider:
        response = _transcribe(client, token, family_id, message_id)

    assert response.status_code == 404
    provider.assert_not_called()


def test_nonmember_and_inactive_family_cannot_transcribe(transcription_client) -> None:
    client, storage = transcription_client
    token = _register(client, "transcribe-nonmember@example.com")
    owner_email = "transcribe-owner@example.com"
    _register(client, owner_email)
    family_id = _create_family(owner_email)
    message_id, _storage_key = _create_message(storage, family_id, owner_email)

    with patch("app.api.voice_messages.transcribe_audio") as provider:
        nonmember_response = _transcribe(client, token, family_id, message_id)
    assert nonmember_response.status_code == 404
    provider.assert_not_called()

    inactive_email = "transcribe-inactive-family@example.com"
    inactive_token = _register(client, inactive_email)
    inactive_family = _create_family(inactive_email, active=False)
    inactive_message, _key = _create_message(storage, inactive_family, inactive_email)
    inactive_response = _transcribe(client, inactive_token, inactive_family, inactive_message)
    assert inactive_response.status_code == 404


def test_message_not_found_and_wrong_family_are_hidden(transcription_client) -> None:
    client, storage = transcription_client
    email = "transcribe-family-a@example.com"
    token = _register(client, email)
    family_a = _create_family(email)
    _register(client, "transcribe-family-b@example.com")
    family_b = _create_family("transcribe-family-b@example.com")
    message_b, _storage_key = _create_message(storage, family_b, "transcribe-family-b@example.com")

    assert _transcribe(client, token, family_a, uuid4()).status_code == 404
    with patch("app.api.voice_messages.transcribe_audio") as provider:
        response = _transcribe(client, token, family_a, message_b)

    assert response.status_code == 404
    provider.assert_not_called()


def test_missing_stored_audio_marks_message_failed(transcription_client) -> None:
    client, storage = transcription_client
    email = "transcribe-missing-audio@example.com"
    token = _register(client, email)
    family_id = _create_family(email)
    message_id, storage_key = _create_message(storage, family_id, email, store_audio=False)

    with patch("app.api.voice_messages.transcribe_audio") as provider:
        response = _transcribe(client, token, family_id, message_id)

    assert response.status_code == 503
    assert storage_key not in response.text
    provider.assert_not_called()
    with SessionLocal() as db:
        message = db.get(VoiceMessage, message_id)
        assert message is not None
        assert message.processing_status == "failed"
        assert message.processing_error == "Stored audio is unavailable or invalid."
        assert message.processed_at is not None


def test_provider_failure_marks_failed_and_hides_provider_details(transcription_client) -> None:
    client, storage = transcription_client
    email = "transcribe-provider-error@example.com"
    token = _register(client, email)
    family_id = _create_family(email)
    message_id, _storage_key = _create_message(storage, family_id, email)

    with patch(
        "app.api.voice_messages.transcribe_audio",
        side_effect=ApiError(status_code=500, body={"message": "provider-secret-detail"}),
    ):
        response = _transcribe(client, token, family_id, message_id)

    assert response.status_code == 502
    assert "provider-secret-detail" not in response.text
    with SessionLocal() as db:
        message = db.get(VoiceMessage, message_id)
        assert message is not None
        assert message.processing_status == "failed"
        assert message.processing_error == "Speech transcription service is unavailable."
        assert message.processed_at is not None


@pytest.mark.parametrize("provider_transcript", [None, "", "   ", 42])
def test_empty_or_malformed_provider_transcript_marks_failed(
    transcription_client,
    provider_transcript,
) -> None:
    client, storage = transcription_client
    email = f"transcribe-invalid-output-{uuid4()}@example.com"
    token = _register(client, email)
    family_id = _create_family(email)
    message_id, _storage_key = _create_message(storage, family_id, email)

    with patch(
        "app.api.voice_messages.transcribe_audio",
        return_value=SimpleNamespace(transcript=provider_transcript),
    ):
        response = _transcribe(client, token, family_id, message_id)

    assert response.status_code == 502
    assert "transcription service returned an invalid response" in response.json()["detail"]
    with SessionLocal() as db:
        message = db.get(VoiceMessage, message_id)
        assert message is not None
        assert message.processing_status == "failed"
        assert message.transcript is None


def test_failed_message_can_be_retried(transcription_client) -> None:
    client, storage = transcription_client
    email = "transcribe-retry@example.com"
    token = _register(client, email)
    family_id = _create_family(email)
    message_id, _storage_key = _create_message(storage, family_id, email)
    provider = Mock(
        side_effect=[
            ApiError(status_code=500, body={"message": "temporary provider error"}),
            SimpleNamespace(transcript="Retry succeeded."),
        ]
    )

    with patch("app.api.voice_messages.transcribe_audio", provider):
        failed_response = _transcribe(client, token, family_id, message_id)
        successful_response = _transcribe(client, token, family_id, message_id)

    assert failed_response.status_code == 502
    assert successful_response.status_code == 200
    assert successful_response.json()["transcript"] == "Retry succeeded."
    assert provider.call_count == 2
    with SessionLocal() as db:
        message = db.get(VoiceMessage, message_id)
        assert message is not None
        assert message.processing_status == "completed"
        assert message.processing_error is None
        assert message.transcript == "Retry succeeded."


def test_completed_message_is_idempotent_and_not_overwritten(transcription_client) -> None:
    client, storage = transcription_client
    email = "transcribe-completed@example.com"
    token = _register(client, email)
    family_id = _create_family(email)
    message_id, _storage_key = _create_message(storage, family_id, email)
    provider = Mock(return_value=SimpleNamespace(transcript="Original transcript."))

    with patch("app.api.voice_messages.transcribe_audio", provider):
        first_response = _transcribe(client, token, family_id, message_id)
        second_response = _transcribe(client, token, family_id, message_id)

    assert first_response.status_code == second_response.status_code == 200
    assert first_response.json() == second_response.json()
    assert provider.call_count == 1


def test_concurrent_duplicate_transcription_is_claimed_once(transcription_client) -> None:
    client, storage = transcription_client
    email = "transcribe-concurrent@example.com"
    token = _register(client, email)
    family_id = _create_family(email)
    message_id, _storage_key = _create_message(storage, family_id, email)
    provider_started = Event()
    release_provider = Event()

    def blocked_provider(*_args, **_kwargs):
        provider_started.set()
        if not release_provider.wait(timeout=10):
            raise TimeoutError("test provider was not released")
        return SimpleNamespace(transcript="Only one transcription.")

    with patch("app.api.voice_messages.transcribe_audio", side_effect=blocked_provider) as provider:
        with ThreadPoolExecutor(max_workers=1) as executor:
            first_request = executor.submit(_transcribe, client, token, family_id, message_id)
            assert provider_started.wait(timeout=10)
            duplicate_response = _transcribe(client, token, family_id, message_id)
            release_provider.set()
            first_response = first_request.result(timeout=15)

    assert duplicate_response.status_code == 409
    assert first_response.status_code == 200
    provider.assert_called_once()
