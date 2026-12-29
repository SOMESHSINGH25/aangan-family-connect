"""Isolated tests for authenticated private voice-message uploads."""

from __future__ import annotations

import io
import asyncio
import os
import stat
import tempfile
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy import event
from sqlalchemy.orm import Session as SQLAlchemySession
from starlette.requests import Request

import app.services.audio_upload as audio_upload
import app.middleware.upload_size as upload_size
from app.api.voice_messages import get_voice_message_storage
from app.db.session import SessionLocal, engine
from app.main import app
from app.models import Family, FamilyMembership, User, VoiceMessage
from app.services.audio_upload import AudioDurationError
from app.services.private_audio_storage import LocalPrivateAudioStorage, StorageError


@pytest.fixture
def upload_client(tmp_path: Path, monkeypatch):
    previous_overrides = app.dependency_overrides.copy()
    storage = LocalPrivateAudioStorage(tmp_path / "private-audio")
    staging_dir = tmp_path / "staging"
    staging_dir.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(staging_dir))
    app.dependency_overrides[get_voice_message_storage] = lambda: storage
    try:
        with TestClient(app) as client:
            yield client, storage
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)
        assert list(staging_dir.iterdir()) == []


def _register(client: TestClient, email: str) -> str:
    response = client.post(
        "/api/auth/register",
        json={"email": email, "password": "secure-test-password", "display_name": "Member"},
    )
    assert response.status_code == 201
    return response.json()["access_token"]


def _create_family(
    email: str,
    *,
    family_active: bool = True,
    membership_status: str = "active",
) -> Family:
    with SessionLocal() as db:
        user = db.query(User).filter(User.email == email).one()
        family = Family(name=f"Family {uuid4()}", creator=user, is_active=family_active)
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
        return family


def _wav_bytes(duration_seconds: float = 1.0, sample_rate: int = 8000) -> bytes:
    frame_count = int(duration_seconds * sample_rate)
    stream = io.BytesIO()
    with wave.open(stream, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(sample_rate)
        audio.writeframes(b"\x00\x00" * frame_count)
    return stream.getvalue()


def _upload(
    client: TestClient,
    token: str,
    family_id,
    content: bytes,
    *,
    filename: str = "voice.wav",
    content_type: str = "audio/wav",
    original_language: str | None = "auto",
):
    form_data = {} if original_language is None else {"original_language": original_language}
    return client.post(
        f"/api/families/{family_id}/messages",
        headers={"Authorization": f"Bearer {token}"},
        files={"file": (filename, content, content_type)},
        data=form_data,
    )


def test_unauthenticated_upload_is_rejected_before_multipart_parse(upload_client) -> None:
    client, storage = upload_client
    with patch.object(Request, "form", side_effect=AssertionError("multipart parsed before authorization")) as parse:
        response = client.post(
            f"/api/families/{uuid4()}/messages",
            files={"file": ("voice.wav", _wav_bytes(), "audio/wav")},
        )

    assert response.status_code == 401
    parse.assert_not_called()
    assert list(storage.root.glob("*")) == []
    with SessionLocal() as db:
        assert db.query(VoiceMessage).count() == 0


def test_active_member_upload_stores_private_audio_and_returns_only_metadata(upload_client) -> None:
    client, storage = upload_client
    token = _register(client, "active-upload@example.com")
    family = _create_family("active-upload@example.com")
    expected_audio = _wav_bytes()
    if os.name != "nt":
        storage.root.mkdir(mode=0o755)
        storage.root.chmod(0o755)

    response = _upload(client, token, family.id, expected_audio, original_language="hi-IN")

    assert response.status_code == 201
    body = response.json()
    assert set(body) == {
        "message_id",
        "family_id",
        "sender_id",
        "original_language",
        "original_audio_mime_type",
        "original_audio_size",
        "original_audio_duration",
        "processing_status",
        "created_at",
    }
    assert body["family_id"] == str(family.id)
    assert body["original_language"] == "hi-IN"
    assert body["original_audio_mime_type"] == "audio/wav"
    assert body["original_audio_size"] == len(expected_audio)
    assert body["original_audio_duration"] == pytest.approx(1.0)
    assert body["processing_status"] == "pending"
    assert str(storage.root) not in response.text
    assert "voice.wav" not in response.text

    with SessionLocal() as db:
        message = db.query(VoiceMessage).one()
        sender = db.query(User).filter(User.email == "active-upload@example.com").one()
        assert message.family_id == family.id
        assert message.sender_id == sender.id
        assert body["sender_id"] == str(sender.id)
        assert message.processing_status == "pending"
        assert message.original_audio_size == len(expected_audio)
        assert UUID(Path(message.original_audio_path).stem)
        assert Path(message.original_audio_path).name == message.original_audio_path
        stored_file = storage.root / message.original_audio_path
        assert stored_file.is_file()
        assert stored_file.read_bytes() == expected_audio
        if os.name != "nt":
            assert stat.S_IMODE(storage.root.stat().st_mode) == 0o700
            assert stat.S_IMODE(stored_file.stat().st_mode) == 0o600


def test_auto_detection_is_used_when_language_is_omitted(upload_client) -> None:
    client, _storage = upload_client
    email = "auto-language@example.com"
    token = _register(client, email)
    family = _create_family(email)

    response = _upload(client, token, family.id, _wav_bytes(), original_language=None)

    assert response.status_code == 201
    assert response.json()["original_language"] == "auto"


def test_client_cannot_supply_a_sender_id(upload_client) -> None:
    client, storage = upload_client
    email = "spoof-sender@example.com"
    token = _register(client, email)
    family = _create_family(email)

    response = client.post(
        f"/api/families/{family.id}/messages",
        headers={"Authorization": f"Bearer {token}"},
        files={"file": ("voice.wav", _wav_bytes(), "audio/wav")},
        data={"sender_id": str(uuid4())},
    )

    assert response.status_code == 400
    assert list(storage.root.glob("*")) == []
    with SessionLocal() as db:
        assert db.query(VoiceMessage).count() == 0


def test_local_storage_rejects_path_traversal_keys(tmp_path: Path) -> None:
    storage = LocalPrivateAudioStorage(tmp_path / "private-audio")

    for storage_key in ("../../outside.wav", str(tmp_path / "outside.wav"), "not-a-uuid.wav"):
        with pytest.raises(StorageError):
            storage.delete(storage_key)


def test_nonmember_cannot_upload_to_family(upload_client) -> None:
    client, storage = upload_client
    token = _register(client, "nonmember@example.com")
    _register(client, "family-owner@example.com")
    family = _create_family("family-owner@example.com")

    response = _upload(client, token, family.id, _wav_bytes())

    assert response.status_code == 404
    assert list(storage.root.glob("*")) == []
    with SessionLocal() as db:
        assert db.query(VoiceMessage).count() == 0


@pytest.mark.parametrize("membership_status", ["suspended", "removed"])
def test_nonactive_members_cannot_upload(upload_client, membership_status: str) -> None:
    client, storage = upload_client
    email = f"{membership_status}@example.com"
    token = _register(client, email)
    family = _create_family(email, membership_status=membership_status)

    response = _upload(client, token, family.id, _wav_bytes())

    assert response.status_code == 404
    assert list(storage.root.glob("*")) == []


def test_member_cannot_upload_to_inactive_family(upload_client) -> None:
    client, storage = upload_client
    email = "inactive-family@example.com"
    token = _register(client, email)
    family = _create_family(email, family_active=False)

    response = _upload(client, token, family.id, _wav_bytes())

    assert response.status_code == 404
    assert list(storage.root.glob("*")) == []


def test_membership_revoked_after_initial_check_is_rejected(upload_client) -> None:
    client, storage = upload_client
    email = "revoked-during-upload@example.com"
    token = _register(client, email)
    family = _create_family(email)
    original_save = storage.save

    def save_then_revoke(staged_audio_path: Path) -> str:
        storage_key = original_save(staged_audio_path)
        with SessionLocal() as db:
            membership = db.query(FamilyMembership).filter_by(family_id=family.id).one()
            membership.status = "removed"
            db.commit()
        return storage_key

    with patch.object(storage, "save", side_effect=save_then_revoke):
        response = _upload(client, token, family.id, _wav_bytes())

    assert response.status_code == 404
    assert list(storage.root.glob("*")) == []
    with SessionLocal() as db:
        assert db.query(VoiceMessage).count() == 0


def test_sqlite_write_reservation_precedes_membership_recheck(upload_client) -> None:
    client, _storage = upload_client
    email = "sqlite-upload-lock@example.com"
    token = _register(client, email)
    family = _create_family(email)
    statements: list[str] = []

    def capture_statement(_connection, _cursor, statement, _parameters, _context, _executemany):
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", capture_statement)
    try:
        response = _upload(client, token, family.id, _wav_bytes())
    finally:
        event.remove(engine, "before_cursor_execute", capture_statement)

    normalized = [statement.upper() for statement in statements]
    begin_index = normalized.index("BEGIN IMMEDIATE")
    membership_selects = [
        index
        for index, statement in enumerate(normalized)
        if statement.lstrip().startswith("SELECT") and "FAMILY_MEMBERSHIPS" in statement
    ]
    insert_index = next(
        index for index, statement in enumerate(normalized) if "INSERT INTO VOICE_MESSAGES" in statement
    )
    assert response.status_code == 201
    assert len(membership_selects) >= 2
    assert membership_selects[0] < begin_index < membership_selects[-1] < insert_index


@pytest.mark.parametrize(
    ("content", "filename", "content_type", "expected_status"),
    [
        (b"", "empty.wav", "audio/wav", 400),
        (b"not a wav file", "corrupt.wav", "audio/wav", 400),
        (b"not audio", "voice.mp3", "audio/mpeg", 415),
        (b"not a webm file", "voice.webm", "audio/webm", 415),
        (_wav_bytes(), "voice.mp3", "audio/wav", 415),
        (_wav_bytes(), "voice.wav", "audio/mpeg", 415),
    ],
    ids=["empty", "corrupt-wav", "unsupported-format", "webm-unavailable", "extension-mismatch", "mime-mismatch"],
)
def test_invalid_audio_is_rejected_without_storage_or_row(
    upload_client,
    content: bytes,
    filename: str,
    content_type: str,
    expected_status: int,
) -> None:
    client, storage = upload_client
    email = f"invalid-audio-{uuid4()}@example.com"
    token = _register(client, email)
    family = _create_family(email)

    response = _upload(
        client,
        token,
        family.id,
        content,
        filename=filename,
        content_type=content_type,
    )

    assert response.status_code == expected_status
    assert list(storage.root.glob("*")) == []
    with SessionLocal() as db:
        assert db.query(VoiceMessage).count() == 0


def test_oversized_upload_is_rejected(upload_client, monkeypatch) -> None:
    client, storage = upload_client
    email = "oversized@example.com"
    token = _register(client, email)
    family = _create_family(email)
    monkeypatch.setattr(audio_upload, "MAX_UPLOAD_BYTES", 64)

    response = _upload(client, token, family.id, b"x" * 65)

    assert response.status_code == 413
    assert list(storage.root.glob("*")) == []
    with SessionLocal() as db:
        assert db.query(VoiceMessage).count() == 0


def test_streamed_body_limit_stops_file_body_before_multipart_spooling(upload_client, monkeypatch) -> None:
    client, storage = upload_client
    email = "stream-limit@example.com"
    token = _register(client, email)
    family = _create_family(email)
    monkeypatch.setattr(audio_upload, "MAX_UPLOAD_BYTES", 64)
    monkeypatch.setattr(upload_size, "MAX_MULTIPART_OVERHEAD_BYTES", 0)

    response = _upload(client, token, family.id, b"x" * 65)

    assert response.status_code == 413
    assert list(storage.root.glob("*")) == []
    with SessionLocal() as db:
        assert db.query(VoiceMessage).count() == 0


@pytest.mark.parametrize("content_length", [None, b"1"], ids=["missing", "misleading"])
def test_streamed_body_limit_counts_actual_bytes_without_content_length(content_length, monkeypatch) -> None:
    monkeypatch.setattr(audio_upload, "MAX_UPLOAD_BYTES", 64)
    monkeypatch.setattr(upload_size, "MAX_MULTIPART_OVERHEAD_BYTES", 0)
    headers = [] if content_length is None else [(b"content-length", content_length)]
    scope = {
        "type": "http",
        "method": "POST",
        "path": f"/api/families/{uuid4()}/messages",
        "headers": headers,
    }
    request_messages = iter(
        [
            {"type": "http.request", "body": b"a" * 40, "more_body": True},
            {"type": "http.request", "body": b"b" * 40, "more_body": False},
        ]
    )
    sent_messages = []

    async def receive():
        return next(request_messages)

    async def send(message):
        sent_messages.append(message)

    async def consume_body(_scope, receive, _send):
        while True:
            message = await receive()
            if not message.get("more_body", False):
                return

    asyncio.run(
        upload_size.UploadRequestSizeLimitMiddleware(consume_body)(scope, receive, send)
    )

    assert sent_messages[0]["status"] == 413
    assert b"allowed size limit" in sent_messages[1]["body"]


def test_configured_audio_limit_is_respected(upload_client, monkeypatch) -> None:
    client, storage = upload_client
    email = "configured-limit@example.com"
    token = _register(client, email)
    family = _create_family(email)
    monkeypatch.setattr(audio_upload, "MAX_UPLOAD_BYTES", 25_000_000)
    monkeypatch.setattr(
        audio_upload,
        "get_settings",
        lambda: SimpleNamespace(max_audio_file_size_bytes=64),
    )

    response = _upload(client, token, family.id, b"x" * 65)

    assert response.status_code == 413
    assert list(storage.root.glob("*")) == []
    with SessionLocal() as db:
        assert db.query(VoiceMessage).count() == 0


def test_multipart_overhead_allowance_exceeds_previous_limit(monkeypatch) -> None:
    monkeypatch.setattr(audio_upload, "MAX_UPLOAD_BYTES", 64)
    scope = {
        "type": "http",
        "method": "POST",
        "path": f"/api/families/{uuid4()}/messages",
        "headers": [],
    }
    request_messages = iter(
        [
            {
                "type": "http.request",
                "body": b"x" * (64 + 70 * 1024),
                "more_body": False,
            }
        ]
    )
    sent_messages = []

    async def receive():
        return next(request_messages)

    async def send(message):
        sent_messages.append(message)

    async def consume_body(_scope, receive, send):
        await receive()
        await send({"type": "http.response.start", "status": 204, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    asyncio.run(
        upload_size.UploadRequestSizeLimitMiddleware(consume_body)(scope, receive, send)
    )

    assert sent_messages[0]["status"] == 204


@pytest.mark.parametrize("malformation", ["truncated_chunk", "partial_frame", "bad_alignment"])
def test_malformed_wav_chunk_metadata_is_rejected(tmp_path: Path, malformation: str) -> None:
    malformed = bytearray(_wav_bytes())
    if malformation == "truncated_chunk":
        malformed[40:44] = (len(malformed)).to_bytes(4, "little")
    elif malformation == "partial_frame":
        malformed = malformed[:-1]
        malformed.append(0)
        malformed[4:8] = (len(malformed) - 8).to_bytes(4, "little")
        malformed[40:44] = (len(malformed) - 45).to_bytes(4, "little")
    else:
        malformed[32:34] = (4).to_bytes(2, "little")

    wav_path = tmp_path / "malformed.wav"
    wav_path.write_bytes(malformed)

    with pytest.raises(audio_upload.InvalidAudioError):
        audio_upload.validate_wav_file(wav_path, len(malformed))


@pytest.mark.parametrize("duration", [29.0, 30.0])
def test_audio_at_or_below_thirty_seconds_is_accepted(upload_client, duration: float) -> None:
    client, storage = upload_client
    email = f"audio-{duration}-seconds@example.com"
    token = _register(client, email)
    family = _create_family(email)

    response = _upload(client, token, family.id, _wav_bytes(duration))

    assert response.status_code == 201
    assert len(list(storage.root.glob("*"))) == 1


def test_audio_longer_than_thirty_seconds_is_rejected(upload_client) -> None:
    client, storage = upload_client
    email = "long-audio@example.com"
    token = _register(client, email)
    family = _create_family(email)

    response = _upload(client, token, family.id, _wav_bytes(30.01))

    assert response.status_code == 400
    assert response.json()["detail"] == "Voice messages can be up to 30 seconds long."
    assert list(storage.root.glob("*")) == []
    with SessionLocal() as db:
        assert db.query(VoiceMessage).count() == 0


@pytest.mark.parametrize("duration", [float("nan"), float("inf"), float("-inf"), 0.0, -1.0])
def test_nonfinite_or_nonpositive_duration_is_rejected(duration: float) -> None:
    with pytest.raises(AudioDurationError):
        audio_upload._duration_seconds(duration, 1)


def test_invalid_language_is_rejected_without_storage_or_row(upload_client) -> None:
    client, storage = upload_client
    email = "invalid-language@example.com"
    token = _register(client, email)
    family = _create_family(email)

    response = _upload(client, token, family.id, _wav_bytes(), original_language="xx-XX")

    assert response.status_code == 422
    assert list(storage.root.glob("*")) == []
    with SessionLocal() as db:
        assert db.query(VoiceMessage).count() == 0


def test_database_failure_removes_newly_stored_audio(upload_client) -> None:
    client, storage = upload_client
    email = "db-failure@example.com"
    token = _register(client, email)
    family = _create_family(email)

    with patch("sqlalchemy.orm.Session.flush", side_effect=SQLAlchemyError("internal database detail")):
        response = _upload(client, token, family.id, _wav_bytes())

    assert response.status_code == 500
    assert "internal database detail" not in response.text
    assert list(storage.root.glob("*")) == []
    with SessionLocal() as db:
        assert db.query(VoiceMessage).count() == 0


def test_commit_failure_without_visible_row_removes_stored_audio(upload_client) -> None:
    client, storage = upload_client
    email = "commit-failure@example.com"
    token = _register(client, email)
    family = _create_family(email)

    with (
        patch.object(SQLAlchemySession, "commit", autospec=True, side_effect=SQLAlchemyError("commit failed")),
        patch("app.services.voice_messages.logger.error") as commit_log,
    ):
        response = _upload(client, token, family.id, _wav_bytes())

    assert response.status_code == 500
    assert list(storage.root.glob("*.wav")) == []
    assert "Could not confirm commit outcome" in commit_log.call_args.args[0]
    with SessionLocal() as db:
        assert db.query(VoiceMessage).count() == 0


def test_commit_error_after_successful_commit_preserves_message_and_audio(upload_client) -> None:
    client, storage = upload_client
    email = "ambiguous-commit@example.com"
    token = _register(client, email)
    family = _create_family(email)
    original_commit = SQLAlchemySession.commit

    def commit_then_raise(db: SQLAlchemySession) -> None:
        original_commit(db)
        raise SQLAlchemyError("commit response was lost")

    with patch.object(
        SQLAlchemySession,
        "commit",
        autospec=True,
        side_effect=commit_then_raise,
    ):
        response = _upload(client, token, family.id, _wav_bytes())

    assert response.status_code == 201
    with SessionLocal() as db:
        message = db.query(VoiceMessage).one()
        assert (storage.root / message.original_audio_path).is_file()


def test_unverifiable_commit_outcome_preserves_audio_for_reconciliation(upload_client) -> None:
    client, storage = upload_client
    email = "unknown-commit-outcome@example.com"
    token = _register(client, email)
    family = _create_family(email)

    with (
        patch.object(SQLAlchemySession, "commit", autospec=True, side_effect=SQLAlchemyError("unknown outcome")),
        patch("app.services.voice_messages._is_message_committed", return_value=None),
    ):
        response = _upload(client, token, family.id, _wav_bytes())

    assert response.status_code == 500
    assert len(list(storage.root.glob("*.wav"))) == 1
    with SessionLocal() as db:
        assert db.query(VoiceMessage).count() == 0


def test_storage_save_failure_creates_no_message(upload_client) -> None:
    client, storage = upload_client
    email = "storage-save-failure@example.com"
    token = _register(client, email)
    family = _create_family(email)

    with patch.object(storage, "save", side_effect=StorageError("storage unavailable")):
        response = _upload(client, token, family.id, _wav_bytes())

    assert response.status_code == 503
    assert list(storage.root.glob("*")) == []
    with SessionLocal() as db:
        assert db.query(VoiceMessage).count() == 0


def test_cleanup_failure_is_logged_without_leaking_details(upload_client) -> None:
    client, storage = upload_client
    email = "storage-cleanup-failure@example.com"
    token = _register(client, email)
    family = _create_family(email)

    with (
        patch.object(SQLAlchemySession, "flush", autospec=True, side_effect=SQLAlchemyError("db failure")),
        patch.object(storage, "delete", side_effect=StorageError("cleanup unavailable")),
        patch("app.services.voice_messages.logger.exception") as cleanup_log,
    ):
        response = _upload(client, token, family.id, _wav_bytes())

    assert response.status_code == 500
    assert "cleanup unavailable" not in response.text
    assert "Failed to clean up private audio key" in cleanup_log.call_args.args[0]
    assert len(list(storage.root.glob("*.wav"))) == 1
    with SessionLocal() as db:
        assert db.query(VoiceMessage).count() == 0


def test_partial_storage_write_cleanup_failure_logs_opaque_key_and_preserves_other_files(
    tmp_path: Path,
) -> None:
    storage = LocalPrivateAudioStorage(tmp_path / "private-audio")
    storage.root.mkdir()
    sentinel = storage.root / "unrelated.txt"
    sentinel.write_text("keep", encoding="utf-8")
    staged_audio = tmp_path / "staged.wav"
    staged_audio.write_bytes(_wav_bytes())
    generated_id = uuid4()
    storage_key = f"{generated_id}.wav"
    original_unlink = Path.unlink

    def fail_generated_key_unlink(path: Path, missing_ok: bool = False) -> None:
        if path == storage.root / storage_key:
            raise OSError("cleanup denied")
        original_unlink(path, missing_ok=missing_ok)

    with (
        patch("app.services.private_audio_storage.uuid.uuid4", return_value=generated_id),
        patch(
            "app.services.private_audio_storage.shutil.copyfileobj",
            side_effect=OSError("write failed"),
        ),
        patch.object(Path, "unlink", autospec=True, side_effect=fail_generated_key_unlink),
        patch("app.services.private_audio_storage.logger.exception") as cleanup_log,
    ):
        with pytest.raises(StorageError):
            storage.save(staged_audio)

    assert (storage.root / storage_key).exists()
    assert sentinel.read_text(encoding="utf-8") == "keep"
    assert storage_key in cleanup_log.call_args.args[1]
