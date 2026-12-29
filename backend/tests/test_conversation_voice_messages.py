"""Conversation voice upload, history, and direct-chat privacy tests."""

from __future__ import annotations

import io
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from app.api.voice_messages import get_voice_message_storage
from app.db.session import SessionLocal
from app.main import app
from app.models import (
    ConversationMessage,
    ConversationParticipant,
    FamilyMembership,
    User,
    VoiceMessage,
    VoiceMessageTranslation,
)
from app.services.private_audio_storage import LocalPrivateAudioStorage


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _register(client: TestClient, email: str, display_name: str) -> str:
    response = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": "secure-test-password",
            "display_name": display_name,
            "preferred_language": "en-IN",
        },
    )
    assert response.status_code == 201
    return response.json()["access_token"]


def _create_family(client: TestClient, token: str, name: str) -> UUID:
    response = client.post(
        "/api/families",
        headers=_auth(token),
        json={"name": name},
    )
    assert response.status_code == 201
    return UUID(response.json()["id"])


def _add_member(family_id: UUID, email: str) -> UUID:
    with SessionLocal() as db:
        user = db.query(User).filter_by(email=email).one()
        db.add(
            FamilyMembership(
                family_id=family_id,
                user_id=user.id,
                role="member",
                status="active",
            )
        )
        db.commit()
        return user.id


def _family_conversation(client: TestClient, token: str) -> UUID:
    response = client.get("/api/conversations", headers=_auth(token))
    assert response.status_code == 200
    return UUID(next(item["id"] for item in response.json() if item["kind"] == "family"))


def _direct_conversation(
    client: TestClient,
    token: str,
    family_id: UUID,
    participant_id: UUID,
) -> UUID:
    response = client.post(
        f"/api/families/{family_id}/conversations/direct",
        headers=_auth(token),
        json={"participant_id": str(participant_id)},
    )
    assert response.status_code == 201
    return UUID(response.json()["id"])


def _wav_bytes() -> bytes:
    stream = io.BytesIO()
    with wave.open(stream, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(8_000)
        audio.writeframes(b"\0\0" * 8_000)
    return stream.getvalue()


def _upload(client: TestClient, token: str, conversation_id: UUID):
    return client.post(
        f"/api/conversations/{conversation_id}/voice-messages",
        headers=_auth(token),
        files={"file": ("message.wav", _wav_bytes(), "audio/wav")},
        data={"original_language": "hi-IN"},
    )


def _setup(client: TestClient):
    owner_email = f"voice-owner-{uuid4()}@example.com"
    recipient_email = f"voice-recipient-{uuid4()}@example.com"
    outsider_email = f"voice-outsider-{uuid4()}@example.com"
    owner_token = _register(client, owner_email, "Owner")
    recipient_token = _register(client, recipient_email, "Recipient")
    outsider_token = _register(client, outsider_email, "Outsider")
    family_id = _create_family(client, owner_token, "Voice Family")
    recipient_id = _add_member(family_id, recipient_email)
    outsider_id = _add_member(family_id, outsider_email)
    family_conversation_id = _family_conversation(client, owner_token)
    direct_conversation_id = _direct_conversation(
        client,
        owner_token,
        family_id,
        recipient_id,
    )
    return (
        family_id,
        owner_token,
        recipient_token,
        outsider_token,
        outsider_id,
        family_conversation_id,
        direct_conversation_id,
    )


def test_family_and_direct_voice_uploads_persist_linked_envelopes_and_safe_history(
    tmp_path: Path,
) -> None:
    previous_overrides = app.dependency_overrides.copy()
    storage = LocalPrivateAudioStorage(tmp_path / "private-audio")
    app.dependency_overrides[get_voice_message_storage] = lambda: storage
    try:
        with TestClient(app) as client:
            (
                _family_id,
                owner_token,
                _recipient_token,
                _outsider_token,
                _outsider_id,
                family_conversation_id,
                direct_conversation_id,
            ) = _setup(client)
            for conversation_id in (family_conversation_id, direct_conversation_id):
                upload = _upload(client, owner_token, conversation_id)
                assert upload.status_code == 201
                body = upload.json()
                assert body["kind"] == "voice"
                assert body["voice_message"]["original_audio_available"] is True
                assert body["voice_message"]["processing_status"] == "pending"
                assert "original_audio_path" not in upload.text
                assert str(storage.root) not in upload.text
                voice_message_id = UUID(body["voice_message_id"])
                with SessionLocal() as db:
                    voice_message = db.get(VoiceMessage, voice_message_id)
                    envelope = db.get(ConversationMessage, UUID(body["id"]))
                    assert voice_message is not None
                    assert envelope is not None
                    assert voice_message.conversation_message_id == envelope.id
                    assert envelope.conversation_id == conversation_id
                    assert envelope.kind == "voice"

                history = client.get(
                    f"/api/conversations/{conversation_id}/messages",
                    headers=_auth(owner_token),
                )
                assert history.status_code == 200
                assert history.json()["items"][-1]["voice_message"]["id"] == str(voice_message_id)
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)


def test_direct_translation_is_only_initiated_by_recipient_and_history_is_private(
    tmp_path: Path,
) -> None:
    previous_overrides = app.dependency_overrides.copy()
    storage = LocalPrivateAudioStorage(tmp_path / "private-audio")
    app.dependency_overrides[get_voice_message_storage] = lambda: storage
    try:
        with TestClient(app) as client:
            (
                family_id,
                owner_token,
                recipient_token,
                outsider_token,
                _outsider_id,
                _family_conversation_id,
                direct_conversation_id,
            ) = _setup(client)
            upload = _upload(client, owner_token, direct_conversation_id)
            assert upload.status_code == 201
            voice_message_id = UUID(upload.json()["voice_message_id"])
            with SessionLocal() as db:
                voice_message = db.get(VoiceMessage, voice_message_id)
                assert voice_message is not None
                voice_message.processing_status = "completed"
                voice_message.transcript = "नमस्ते"
                db.commit()

            with patch(
                "app.api.voice_messages.translate_text",
                return_value=SimpleNamespace(translated_text="Hello"),
            ) as provider:
                sender_translation = client.post(
                    f"/api/families/{family_id}/messages/{voice_message_id}/translate",
                    headers=_auth(owner_token),
                )
                assert sender_translation.status_code == 404
                provider.assert_not_called()

                outsider_translation = client.post(
                    f"/api/families/{family_id}/messages/{voice_message_id}/translate",
                    headers=_auth(outsider_token),
                )
                assert outsider_translation.status_code == 404
                provider.assert_not_called()

                recipient_translation = client.post(
                    f"/api/families/{family_id}/messages/{voice_message_id}/translate",
                    headers=_auth(recipient_token),
                )
            assert recipient_translation.status_code == 200
            assert len(recipient_translation.json()["translations"]) == 1
            assert recipient_translation.json()["translations"][0]["translated_text"] == "Hello"
            provider.assert_called_once()

            with SessionLocal() as db:
                translation = (
                    db.query(VoiceMessageTranslation)
                    .filter_by(voice_message_id=voice_message_id)
                    .one()
                )
                voice_message = db.get(VoiceMessage, voice_message_id)
                assert voice_message is not None
                participant_ids = {
                    row.user_id
                    for row in db.query(ConversationParticipant)
                    .filter_by(conversation_id=direct_conversation_id)
                    .all()
                }
                assert translation.recipient_id in participant_ids
                assert translation.recipient_id != voice_message.sender_id
                assert (
                    db.query(VoiceMessageTranslation)
                    .filter_by(voice_message_id=voice_message_id)
                    .count()
                    == 1
                )

            recipient_history = client.get(
                f"/api/conversations/{direct_conversation_id}/messages",
                headers=_auth(recipient_token),
            )
            sender_history = client.get(
                f"/api/conversations/{direct_conversation_id}/messages",
                headers=_auth(owner_token),
            )
            recipient_voice = recipient_history.json()["items"][-1]["voice_message"]
            sender_voice = sender_history.json()["items"][-1]["voice_message"]
            assert recipient_voice["translations"][0]["translated_text"] == "Hello"
            assert sender_voice["translations"] == []

            outsider_history = client.get(
                f"/api/conversations/{direct_conversation_id}/messages",
                headers=_auth(outsider_token),
            )
            assert outsider_history.status_code == 404
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)


def test_family_conversation_sender_can_translate_for_active_recipients(
    tmp_path: Path,
) -> None:
    previous_overrides = app.dependency_overrides.copy()
    storage = LocalPrivateAudioStorage(tmp_path / "private-audio")
    app.dependency_overrides[get_voice_message_storage] = lambda: storage
    try:
        with TestClient(app) as client:
            (
                family_id,
                owner_token,
                _recipient_token,
                _outsider_token,
                _outsider_id,
                family_conversation_id,
                _direct_conversation_id,
            ) = _setup(client)
            upload = _upload(client, owner_token, family_conversation_id)
            assert upload.status_code == 201
            voice_message_id = UUID(upload.json()["voice_message_id"])
            with SessionLocal() as db:
                voice_message = db.get(VoiceMessage, voice_message_id)
                assert voice_message is not None
                voice_message.processing_status = "completed"
                voice_message.transcript = "नमस्ते"
                db.commit()

            with patch(
                "app.api.voice_messages.translate_text",
                side_effect=lambda *_args, target_language_code, **_kwargs: SimpleNamespace(
                    translated_text=f"translated-{target_language_code}"
                ),
            ) as provider:
                response = client.post(
                    f"/api/families/{family_id}/messages/{voice_message_id}/translate",
                    headers=_auth(owner_token),
                )

            assert response.status_code == 200
            assert len(response.json()["translations"]) == 2
            with SessionLocal() as db:
                voice_message = db.get(VoiceMessage, voice_message_id)
                assert voice_message is not None
                sender_id = voice_message.sender_id
                active_member_ids = {
                    row.user_id
                    for row in db.query(FamilyMembership.user_id)
                    .join(User, User.id == FamilyMembership.user_id)
                    .filter(
                        FamilyMembership.family_id == family_id,
                        FamilyMembership.status == "active",
                        User.is_active.is_(True),
                    )
                    .all()
                }
            assert {
                UUID(item["recipient_id"])
                for item in response.json()["translations"]
            } == active_member_ids - {sender_id}
            assert provider.call_count == 2
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)


def test_direct_voice_upload_rejects_nonparticipants_and_cross_family_users(
    tmp_path: Path,
) -> None:
    previous_overrides = app.dependency_overrides.copy()
    storage = LocalPrivateAudioStorage(tmp_path / "private-audio")
    app.dependency_overrides[get_voice_message_storage] = lambda: storage
    try:
        with TestClient(app) as client:
            (
                _family_id,
                _owner_token,
                _recipient_token,
                outsider_token,
                _outsider_id,
                _family_conversation_id,
                direct_conversation_id,
            ) = _setup(client)
            other_email = f"voice-other-family-{uuid4()}@example.com"
            other_token = _register(client, other_email, "Other Family Member")
            other_family_id = _create_family(client, other_token, "Other Family")
            other_conversation_id = _family_conversation(client, other_token)
            assert other_family_id != _family_id

            assert _upload(client, outsider_token, direct_conversation_id).status_code == 404
            assert _upload(client, other_token, direct_conversation_id).status_code == 404
            assert list(storage.root.glob("*.wav")) == []
            assert client.post(
                f"/api/conversations/{other_conversation_id}/voice-messages",
                files={"file": ("message.wav", _wav_bytes(), "audio/wav")},
            ).status_code == 401
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)


def test_direct_transcription_and_translation_audio_require_conversation_participation(
    tmp_path: Path,
) -> None:
    previous_overrides = app.dependency_overrides.copy()
    storage = LocalPrivateAudioStorage(tmp_path / "private-audio")
    app.dependency_overrides[get_voice_message_storage] = lambda: storage
    try:
        with TestClient(app) as client:
            (
                family_id,
                owner_token,
                recipient_token,
                outsider_token,
                _outsider_id,
                _family_conversation_id,
                direct_conversation_id,
            ) = _setup(client)
            upload = _upload(client, owner_token, direct_conversation_id)
            assert upload.status_code == 201
            voice_message_id = UUID(upload.json()["voice_message_id"])
            transcribe_url = (
                f"/api/families/{family_id}/messages/{voice_message_id}/transcribe"
            )
            with patch("app.api.voice_messages.transcribe_audio") as provider:
                forbidden_transcription = client.post(
                    transcribe_url,
                    headers=_auth(outsider_token),
                )
            assert forbidden_transcription.status_code == 404
            provider.assert_not_called()
            with patch(
                "app.api.voice_messages.transcribe_audio",
                return_value=SimpleNamespace(transcript="नमस्ते"),
            ) as provider:
                transcription = client.post(
                    transcribe_url,
                    headers=_auth(owner_token),
                )
            assert transcription.status_code == 200
            provider.assert_called_once()

            staged = tmp_path / "translated.wav"
            staged.write_bytes(_wav_bytes())
            audio_key = storage.save(staged)
            staged.unlink()
            with SessionLocal() as db:
                voice_message = db.get(VoiceMessage, voice_message_id)
                assert voice_message is not None
                voice_message.transcript = "नमस्ते"
                translation = VoiceMessageTranslation(
                    voice_message_id=voice_message_id,
                    recipient_id=next(
                        row.user_id
                        for row in db.query(ConversationParticipant)
                        .filter_by(conversation_id=direct_conversation_id)
                        .all()
                        if row.user_id != voice_message.sender_id
                    ),
                    target_language="en-IN",
                    translated_text="Hello",
                    translated_audio_path=audio_key,
                    processing_status="completed",
                    translated_audio_status="completed",
                    translated_audio_mime_type="audio/wav",
                )
                db.add(translation)
                db.flush()
                translation_id = translation.id
                db.commit()

            audio_url = (
                f"/api/families/{family_id}/messages/{voice_message_id}/"
                f"translations/{translation_id}/audio"
            )
            with patch("app.api.voice_messages.synthesize_speech") as provider:
                assert client.post(audio_url, headers=_auth(owner_token)).status_code == 404
                assert client.post(audio_url, headers=_auth(outsider_token)).status_code == 404
            provider.assert_not_called()
            assert client.get(audio_url, headers=_auth(recipient_token)).status_code == 200
            assert client.get(audio_url, headers=_auth(owner_token)).status_code == 404
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)


def test_original_audio_playback_authorizes_family_and_direct_participants(
    tmp_path: Path,
) -> None:
    previous_overrides = app.dependency_overrides.copy()
    storage = LocalPrivateAudioStorage(tmp_path / "private-audio")
    app.dependency_overrides[get_voice_message_storage] = lambda: storage
    try:
        with TestClient(app) as client:
            (
                family_id,
                owner_token,
                recipient_token,
                outsider_token,
                _outsider_id,
                family_conversation_id,
                direct_conversation_id,
            ) = _setup(client)

            family_upload = _upload(client, owner_token, family_conversation_id)
            direct_upload = _upload(client, owner_token, direct_conversation_id)
            assert family_upload.status_code == 201
            assert direct_upload.status_code == 201

            family_audio_url = (
                f"/api/families/{family_id}/messages/{family_upload.json()['voice_message_id']}/audio"
            )
            direct_audio_url = (
                f"/api/families/{family_id}/messages/{direct_upload.json()['voice_message_id']}/audio"
            )
            assert client.get(family_audio_url, headers=_auth(recipient_token)).status_code == 200
            assert client.get(direct_audio_url, headers=_auth(recipient_token)).status_code == 200
            family_audio = client.get(family_audio_url, headers=_auth(owner_token))
            assert family_audio.status_code == 200
            assert family_audio.headers["content-type"] == "audio/wav"
            assert family_audio.headers["content-disposition"] == 'inline; filename="original-voice.wav"'
            assert family_audio.content == _wav_bytes()

            assert client.get(direct_audio_url, headers=_auth(outsider_token)).status_code == 404

            other_token = _register(client, f"voice-audio-other-{uuid4()}@example.com", "Other")
            other_family_id = _create_family(client, other_token, "Other Audio Family")
            assert client.get(family_audio_url, headers=_auth(other_token)).status_code == 404
            assert client.get(
                f"/api/families/{family_id}/messages/not-a-uuid/audio",
                headers=_auth(owner_token),
            ).status_code == 422
            assert client.get(
                f"/api/families/{family_id}/messages/{uuid4()}/audio",
                headers=_auth(owner_token),
            ).status_code == 404
            assert client.get(
                f"/api/families/{other_family_id}/messages/{family_upload.json()['voice_message_id']}/audio",
                headers=_auth(owner_token),
            ).status_code == 404
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)


def test_original_audio_playback_returns_not_found_when_file_is_missing(
    tmp_path: Path,
) -> None:
    previous_overrides = app.dependency_overrides.copy()
    storage = LocalPrivateAudioStorage(tmp_path / "private-audio")
    app.dependency_overrides[get_voice_message_storage] = lambda: storage
    try:
        with TestClient(app) as client:
            family_id, owner_token, *_rest = _setup(client)
            conversation_id = _family_conversation(client, owner_token)
            upload = _upload(client, owner_token, conversation_id)
            assert upload.status_code == 201
            voice_message_id = UUID(upload.json()["voice_message_id"])
            with SessionLocal() as db:
                voice_message = db.get(VoiceMessage, voice_message_id)
                assert voice_message is not None
                storage_key = voice_message.original_audio_path
            storage.delete(storage_key)

            response = client.get(
                f"/api/families/{family_id}/messages/{voice_message_id}/audio",
                headers=_auth(owner_token),
            )
            assert response.status_code == 404
            assert response.json()["detail"] == "Original audio not found."
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)


def test_failed_voice_message_transaction_removes_stored_file(tmp_path: Path) -> None:
    from sqlalchemy.exc import SQLAlchemyError

    previous_overrides = app.dependency_overrides.copy()
    storage = LocalPrivateAudioStorage(tmp_path / "private-audio")
    app.dependency_overrides[get_voice_message_storage] = lambda: storage
    try:
        with TestClient(app) as client:
            family_id, owner_token, *_rest = _setup(client)
            conversation_id = _family_conversation(client, owner_token)
            with patch(
                "sqlalchemy.orm.Session.flush",
                side_effect=SQLAlchemyError("database failure"),
            ):
                response = _upload(client, owner_token, conversation_id)
            assert response.status_code == 500
            assert list(storage.root.glob("*.wav")) == []
            with SessionLocal() as db:
                assert db.query(VoiceMessage).filter_by(family_id=family_id).count() == 0
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)
