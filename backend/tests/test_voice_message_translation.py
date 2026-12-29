"""Isolated API tests for recipient-specific voice-message translation."""

from __future__ import annotations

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
from app.db.base import utc_now
from app.db.session import SessionLocal
from app.main import app
from app.models import Family, FamilyMembership, User, VoiceMessage, VoiceMessageTranslation
from app.services.private_audio_storage import LocalPrivateAudioStorage


@pytest.fixture
def translation_client(tmp_path: Path):
    previous_overrides = app.dependency_overrides.copy()
    storage = LocalPrivateAudioStorage(tmp_path / "private-audio")
    app.dependency_overrides[get_voice_message_storage] = lambda: storage
    try:
        with TestClient(app) as client:
            yield client, storage
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)


def _register(client: TestClient, email: str, preferred_language: str = "en-IN") -> str:
    response = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": "secure-test-password",
            "display_name": "Member",
            "preferred_language": preferred_language,
        },
    )
    assert response.status_code == 201
    return response.json()["access_token"]


def _create_family(
    owner_email: str,
    members: list[tuple[str, str]],
    *,
    active: bool = True,
) -> UUID:
    with SessionLocal() as db:
        owner = db.query(User).filter(User.email == owner_email).one()
        family = Family(name=f"Family {uuid4()}", creator=owner, is_active=active)
        db.add(family)
        db.flush()
        db.add(
            FamilyMembership(
                family_id=family.id,
                user_id=owner.id,
                role="owner",
                status="active",
            )
        )
        for email, membership_status in members:
            user = db.query(User).filter(User.email == email).one()
            db.add(
                FamilyMembership(
                    family_id=family.id,
                    user_id=user.id,
                    role="member",
                    status=membership_status,
                )
            )
        db.commit()
        return family.id


def _create_completed_message(
    family_id: UUID,
    sender_email: str,
    *,
    processing_status: str = "completed",
    transcript: str | None = "नमस्ते, आप कैसे हैं?",
) -> UUID:
    with SessionLocal() as db:
        sender = db.query(User).filter(User.email == sender_email).one()
        message = VoiceMessage(
            family_id=family_id,
            sender_id=sender.id,
            original_language="hi-IN",
            original_audio_path=f"{uuid4()}.wav",
            original_audio_mime_type="audio/wav",
            original_audio_size=100,
            original_audio_duration=1.0,
            transcript=transcript,
            processing_status=processing_status,
            processed_at=utc_now() if processing_status == "completed" else None,
        )
        db.add(message)
        db.commit()
        return message.id


def _translate(client: TestClient, token: str, family_id: UUID, message_id: UUID):
    return client.post(
        f"/api/families/{family_id}/messages/{message_id}/translate",
        headers={"Authorization": f"Bearer {token}"},
    )


def _family_with_two_recipients(client: TestClient, suffix: str = ""):
    sender_email = f"translation-sender{suffix}@example.com"
    english_email = f"translation-english{suffix}@example.com"
    tamil_email = f"translation-tamil{suffix}@example.com"
    sender_token = _register(client, sender_email, "hi-IN")
    _register(client, english_email, "en-IN")
    _register(client, tamil_email, "ta-IN")
    family_id = _create_family(
        sender_email,
        [(english_email, "active"), (tamil_email, "active")],
    )
    message_id = _create_completed_message(family_id, sender_email)
    with SessionLocal() as db:
        recipients = {
            user.email: user.id
            for user in db.query(User).filter(User.email.in_([english_email, tamil_email])).all()
        }
    return sender_token, family_id, message_id, recipients


def test_translates_for_each_active_recipient_using_preferred_language(translation_client) -> None:
    client, _storage = translation_client
    token, family_id, message_id, recipients = _family_with_two_recipients(client)

    def translate(*_args, target_language_code: str, **_kwargs):
        return SimpleNamespace(translated_text=f"translated-{target_language_code}")

    with patch("app.api.voice_messages.translate_text", side_effect=translate) as provider:
        response = _translate(client, token, family_id, message_id)

    assert response.status_code == 200
    body = response.json()
    assert body["message_id"] == str(message_id)
    assert {item["recipient_id"] for item in body["translations"]} == {
        str(recipients["translation-english@example.com"]),
        str(recipients["translation-tamil@example.com"]),
    }
    assert {item["target_language"] for item in body["translations"]} == {"en-IN", "ta-IN"}
    assert {item["processing_status"] for item in body["translations"]} == {"completed"}
    assert {item["translated_text"] for item in body["translations"]} == {
        "translated-en-IN",
        "translated-ta-IN",
    }
    assert provider.call_count == 2
    assert all(call.args[0] == "नमस्ते, आप कैसे हैं?" for call in provider.call_args_list)
    assert all(call.kwargs["source_language_code"] == "hi-IN" for call in provider.call_args_list)
    assert all("timeout_seconds" in call.kwargs for call in provider.call_args_list)
    assert "private-audio" not in response.text
    assert "SARVAM_API_KEY" not in response.text

    with SessionLocal() as db:
        rows = db.query(VoiceMessageTranslation).filter_by(voice_message_id=message_id).all()
        assert len(rows) == 2
        assert {row.recipient_id for row in rows} == set(recipients.values())
        assert all(row.processing_status == "completed" for row in rows)
        assert all(row.processed_at is not None for row in rows)


def test_sender_is_not_a_translation_recipient(translation_client) -> None:
    client, _storage = translation_client
    token, family_id, message_id, _recipients = _family_with_two_recipients(client, "-exclude-sender")

    with patch(
        "app.api.voice_messages.translate_text",
        side_effect=lambda *_args, target_language_code, **_kwargs: SimpleNamespace(
            translated_text=f"{target_language_code} text"
        ),
    ):
        response = _translate(client, token, family_id, message_id)

    assert response.status_code == 200
    with SessionLocal() as db:
        sender_id = db.query(User.id).filter_by(email="translation-sender-exclude-sender@example.com").scalar()
        assert all(item["recipient_id"] != str(sender_id) for item in response.json()["translations"])
        assert len(response.json()["translations"]) == 2


def test_nonmember_and_inactive_family_are_rejected(translation_client) -> None:
    client, _storage = translation_client
    outsider_email = "translation-outsider@example.com"
    outsider_token = _register(client, outsider_email)
    owner_email = "translation-private-owner@example.com"
    _register(client, owner_email)
    family_id = _create_family(owner_email, [])
    message_id = _create_completed_message(family_id, owner_email)

    with patch("app.api.voice_messages.translate_text") as provider:
        response = _translate(client, outsider_token, family_id, message_id)

    assert response.status_code == 404
    provider.assert_not_called()

    inactive_owner = "translation-inactive-family@example.com"
    inactive_token = _register(client, inactive_owner)
    inactive_family = _create_family(inactive_owner, [], active=False)
    inactive_message = _create_completed_message(inactive_family, inactive_owner)
    assert _translate(client, inactive_token, inactive_family, inactive_message).status_code == 404


def test_unauthenticated_translation_is_rejected(translation_client) -> None:
    client, _storage = translation_client
    owner_email = "translation-unauthenticated-owner@example.com"
    _register(client, owner_email)
    family_id = _create_family(owner_email, [])
    message_id = _create_completed_message(family_id, owner_email)

    with patch("app.api.voice_messages.translate_text") as provider:
        response = client.post(f"/api/families/{family_id}/messages/{message_id}/translate")

    assert response.status_code == 401
    provider.assert_not_called()
    with SessionLocal() as db:
        assert db.query(VoiceMessageTranslation).filter_by(voice_message_id=message_id).count() == 0


@pytest.mark.parametrize("membership_status", ["suspended", "removed"])
def test_suspended_or_removed_member_cannot_translate(translation_client, membership_status: str) -> None:
    client, _storage = translation_client
    owner_email = f"translation-status-owner-{membership_status}@example.com"
    member_email = f"translation-status-member-{membership_status}@example.com"
    _register(client, owner_email)
    member_token = _register(client, member_email, "ta-IN")
    family_id = _create_family(owner_email, [(member_email, membership_status)])
    message_id = _create_completed_message(family_id, owner_email)

    with patch("app.api.voice_messages.translate_text") as provider:
        response = _translate(client, member_token, family_id, message_id)

    assert response.status_code == 404
    provider.assert_not_called()


def test_message_not_found_and_wrong_family_are_hidden(translation_client) -> None:
    client, _storage = translation_client
    sender_a = "translation-family-a@example.com"
    sender_b = "translation-family-b@example.com"
    token_a = _register(client, sender_a)
    _register(client, sender_b)
    family_a = _create_family(sender_a, [])
    family_b = _create_family(sender_b, [])
    message_b = _create_completed_message(family_b, sender_b)

    assert _translate(client, token_a, family_a, uuid4()).status_code == 404
    with patch("app.api.voice_messages.translate_text") as provider:
        wrong_family_response = _translate(client, token_a, family_a, message_b)

    assert wrong_family_response.status_code == 404
    provider.assert_not_called()


@pytest.mark.parametrize(
    ("processing_status", "transcript"),
    [
        ("pending", "Transcript exists but is not completed."),
        ("completed", None),
        ("completed", "   "),
    ],
)
def test_untranscribed_or_empty_source_is_rejected(
    translation_client,
    processing_status: str,
    transcript: str | None,
) -> None:
    client, _storage = translation_client
    email = f"translation-incomplete-{uuid4()}@example.com"
    token = _register(client, email)
    family_id = _create_family(email, [])
    message_id = _create_completed_message(
        family_id,
        email,
        processing_status=processing_status,
        transcript=transcript,
    )

    with patch("app.api.voice_messages.translate_text") as provider:
        response = _translate(client, token, family_id, message_id)

    assert response.status_code == 409
    provider.assert_not_called()
    with SessionLocal() as db:
        assert db.query(VoiceMessageTranslation).filter_by(voice_message_id=message_id).count() == 0


def test_transcript_over_mayura_input_limit_fails_without_provider_call(translation_client) -> None:
    client, _storage = translation_client
    sender_email = "translation-long-transcript@example.com"
    recipient_email = "translation-long-recipient@example.com"
    token = _register(client, sender_email, "hi-IN")
    _register(client, recipient_email, "en-IN")
    family_id = _create_family(sender_email, [(recipient_email, "active")])
    message_id = _create_completed_message(
        family_id,
        sender_email,
        transcript="a" * 1001,
    )

    with patch("app.api.voice_messages.translate_text") as provider:
        response = _translate(client, token, family_id, message_id)

    assert response.status_code == 200
    assert response.json()["translations"][0]["processing_status"] == "failed"
    assert response.json()["translations"][0]["processing_error"] == (
        "Transcript exceeds the supported translation length."
    )
    provider.assert_not_called()


def test_repeated_request_is_idempotent_for_completed_rows(translation_client) -> None:
    client, _storage = translation_client
    token, family_id, message_id, _recipients = _family_with_two_recipients(client, "-idempotent")
    provider = Mock(
        side_effect=lambda *_args, target_language_code, **_kwargs: SimpleNamespace(
            translated_text=f"completed-{target_language_code}"
        )
    )

    with patch("app.api.voice_messages.translate_text", provider):
        first = _translate(client, token, family_id, message_id)
        second = _translate(client, token, family_id, message_id)

    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    assert provider.call_count == 2
    with SessionLocal() as db:
        assert db.query(VoiceMessageTranslation).filter_by(voice_message_id=message_id).count() == 2


def test_provider_failure_does_not_lose_other_recipients_success(translation_client) -> None:
    client, _storage = translation_client
    token, family_id, message_id, recipients = _family_with_two_recipients(client, "-partial")

    def partial_provider(*_args, target_language_code: str, **_kwargs):
        if target_language_code == "ta-IN":
            raise ApiError(status_code=500, body={"message": "provider-secret"})
        return SimpleNamespace(translated_text="English success")

    with patch("app.api.voice_messages.translate_text", side_effect=partial_provider):
        response = _translate(client, token, family_id, message_id)

    assert response.status_code == 200
    results = {item["target_language"]: item for item in response.json()["translations"]}
    assert results["en-IN"]["processing_status"] == "completed"
    assert results["en-IN"]["translated_text"] == "English success"
    assert results["ta-IN"]["processing_status"] == "failed"
    assert results["ta-IN"]["processing_error"] == "Translation service is unavailable."
    assert "provider-secret" not in response.text
    with SessionLocal() as db:
        stored = {
            row.recipient_id: row
            for row in db.query(VoiceMessageTranslation).filter_by(voice_message_id=message_id).all()
        }
        assert stored[recipients["translation-english-partial@example.com"]].processing_status == "completed"
        assert stored[recipients["translation-tamil-partial@example.com"]].processing_status == "failed"


def test_same_language_translation_is_completed_without_mayura_call(translation_client) -> None:
    client, _storage = translation_client
    sender_email = "translation-same-language-sender@example.com"
    recipient_email = "translation-same-language-recipient@example.com"
    token = _register(client, sender_email, "hi-IN")
    _register(client, recipient_email, "hi-IN")
    family_id = _create_family(sender_email, [(recipient_email, "active")])
    source_text = "नमस्कार, मेरा नाम अभय है और मैं एक बीजेएमसी का छात्र हूँ।"
    message_id = _create_completed_message(
        family_id,
        sender_email,
        transcript=source_text,
    )

    with patch("app.api.voice_messages.translate_text") as provider:
        response = _translate(client, token, family_id, message_id)

    assert response.status_code == 200
    item = response.json()["translations"][0]
    assert item["target_language"] == "hi-IN"
    assert item["processing_status"] == "completed"
    assert item["translated_text"] == source_text
    provider.assert_not_called()
    with SessionLocal() as db:
        stored = db.query(VoiceMessageTranslation).filter_by(voice_message_id=message_id).one()
        assert stored.processing_status == "completed"
        assert stored.translated_text == source_text


def test_provider_rejection_is_persisted_without_provider_details(translation_client) -> None:
    client, _storage = translation_client
    sender_email = "translation-provider-error-sender@example.com"
    recipient_email = "translation-provider-error-recipient@example.com"
    token = _register(client, sender_email, "hi-IN")
    _register(client, recipient_email, "en-IN")
    family_id = _create_family(sender_email, [(recipient_email, "active")])
    message_id = _create_completed_message(family_id, sender_email)

    with patch(
        "app.api.voice_messages.translate_text",
        side_effect=ApiError(
            status_code=400,
            body={
                "error": {
                    "code": "invalid_request_error",
                    "message": "provider-private-detail",
                    "request_id": "safe-request-id",
                }
            },
        ),
    ) as provider:
        response = _translate(client, token, family_id, message_id)

    assert response.status_code == 200
    item = response.json()["translations"][0]
    assert item["processing_status"] == "failed"
    assert item["processing_error"] == "Translation provider rejected the request."
    provider.assert_called_once()
    assert "provider-private-detail" not in response.text
    with SessionLocal() as db:
        stored = db.query(VoiceMessageTranslation).filter_by(voice_message_id=message_id).one()
        assert stored.processing_status == "failed"


def test_malformed_provider_translation_is_failed_safely(translation_client) -> None:
    client, _storage = translation_client
    sender_email = "translation-malformed-sender@example.com"
    recipient_email = "translation-malformed-recipient@example.com"
    token = _register(client, sender_email, "hi-IN")
    _register(client, recipient_email, "en-IN")
    family_id = _create_family(sender_email, [(recipient_email, "active")])
    message_id = _create_completed_message(family_id, sender_email)

    with patch(
        "app.api.voice_messages.translate_text",
        return_value=SimpleNamespace(translated_text="   "),
    ):
        response = _translate(client, token, family_id, message_id)

    assert response.status_code == 200
    item = response.json()["translations"][0]
    assert item["processing_status"] == "failed"
    assert item["translated_text"] is None
    assert item["processing_error"] == "Translation service returned an invalid response."


def test_failed_translation_retries_without_overwriting_completed_recipient(translation_client) -> None:
    client, _storage = translation_client
    token, family_id, message_id, _recipients = _family_with_two_recipients(client, "-retry")
    tamil_failure_used = False

    def fail_tamil_then_succeed(*_args, target_language_code: str, **_kwargs):
        nonlocal tamil_failure_used
        if target_language_code == "ta-IN":
            if not tamil_failure_used:
                tamil_failure_used = True
                raise ApiError(status_code=500, body={"message": "temporary"})
        return SimpleNamespace(translated_text=f"success-{target_language_code}")

    with patch("app.api.voice_messages.translate_text", side_effect=fail_tamil_then_succeed) as provider:
        first = _translate(client, token, family_id, message_id)
        second = _translate(client, token, family_id, message_id)

    assert first.status_code == second.status_code == 200
    assert provider.call_count == 3
    assert {item["processing_status"] for item in second.json()["translations"]} == {"completed"}
    with SessionLocal() as db:
        rows = db.query(VoiceMessageTranslation).filter_by(voice_message_id=message_id).all()
        assert len(rows) == 2
        assert all(row.processing_status == "completed" for row in rows)


def test_concurrent_duplicate_translation_claims_only_once(translation_client) -> None:
    client, _storage = translation_client
    sender_email = "translation-concurrent-sender@example.com"
    recipient_email = "translation-concurrent-recipient@example.com"
    token = _register(client, sender_email, "hi-IN")
    _register(client, recipient_email, "en-IN")
    family_id = _create_family(sender_email, [(recipient_email, "active")])
    message_id = _create_completed_message(family_id, sender_email)
    provider_started = Event()
    release_provider = Event()

    def blocked_provider(*_args, **_kwargs):
        provider_started.set()
        if not release_provider.wait(timeout=10):
            raise TimeoutError("test provider was not released")
        return SimpleNamespace(translated_text="One translation.")

    with patch("app.api.voice_messages.translate_text", side_effect=blocked_provider) as provider:
        with ThreadPoolExecutor(max_workers=1) as executor:
            first_request = executor.submit(_translate, client, token, family_id, message_id)
            assert provider_started.wait(timeout=10)
            duplicate_response = _translate(client, token, family_id, message_id)
            release_provider.set()
            first_response = first_request.result(timeout=15)

    assert first_response.status_code == duplicate_response.status_code == 200
    assert first_response.json()["translations"][0]["processing_status"] == "completed"
    assert duplicate_response.json()["translations"][0]["processing_status"] == "processing"
    provider.assert_called_once()
    with SessionLocal() as db:
        assert db.query(VoiceMessageTranslation).filter_by(voice_message_id=message_id).count() == 1
