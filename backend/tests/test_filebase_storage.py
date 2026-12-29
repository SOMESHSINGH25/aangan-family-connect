"""Tests for the mocked Filebase S3-compatible voice storage adapter."""

from __future__ import annotations

import io
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID

import pytest
from botocore.exceptions import BotoCoreError, ClientError
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session as SQLAlchemySession

from app.api.voice_messages import get_voice_message_storage
from app.db.session import SessionLocal
from app.main import app
from app.models import Family, FamilyMembership, User, VoiceMessage
from app.services.private_audio_storage import (
    FilebasePrivateAudioStorage,
    StorageError,
    StoredAudioNotFoundError,
)


class FakeS3Client:
    def __init__(self) -> None:
        self.uploads: list[tuple[str, str, str, dict]] = []
        self.downloads: list[tuple[str, str]] = []
        self.deletions: list[tuple[str, str]] = []
        self.body = io.BytesIO(b"wav-data")
        self.response: dict[str, object] = {"Body": self.body}
        self.upload_error: Exception | None = None
        self.download_error: Exception | None = None

    def upload_file(self, filename: str, bucket: str, key: str, *, ExtraArgs: dict) -> None:
        if self.upload_error:
            raise self.upload_error
        self.uploads.append((filename, bucket, key, ExtraArgs))

    def get_object(self, *, Bucket: str, Key: str) -> dict:
        if self.download_error:
            raise self.download_error
        self.downloads.append((Bucket, Key))
        self.body.seek(0)
        return self.response

    def delete_object(self, *, Bucket: str, Key: str) -> None:
        self.deletions.append((Bucket, Key))


def _storage(client: FakeS3Client) -> FilebasePrivateAudioStorage:
    return FilebasePrivateAudioStorage(
        access_key_id="access",
        secret_access_key="secret",
        bucket_name="aangan-voice",
        endpoint_url="https://s3.filebase.io",
        region="auto",
        client=client,
    )


def _client_error(code: str) -> ClientError:
    return ClientError(
        {"Error": {"Code": code, "Message": "provider error"}, "ResponseMetadata": {"HTTPStatusCode": 500}},
        "GetObject",
    )


def test_filebase_upload_retrieval_and_delete_use_uuid_wav_keys(tmp_path: Path) -> None:
    source = tmp_path / "staged.wav"
    source.write_bytes(b"wav-data")
    client = FakeS3Client()
    storage = _storage(client)

    key = storage.save(source)
    assert UUID(Path(key).stem)
    assert Path(key).suffix == ".wav"
    assert client.uploads == [(str(source), "aangan-voice", key, {"ContentType": "audio/wav"})]
    assert storage.open(key).read() == b"wav-data"
    storage.delete(key)
    assert client.downloads == [("aangan-voice", key)]
    assert client.deletions == [("aangan-voice", key)]


def test_filebase_missing_object_maps_to_not_found() -> None:
    client = FakeS3Client()
    client.download_error = _client_error("NoSuchKey")

    with pytest.raises(StoredAudioNotFoundError):
        _storage(client).open("00000000-0000-0000-0000-000000000000.wav")


def test_filebase_missing_body_key_maps_to_storage_error() -> None:
    client = FakeS3Client()
    client.response = {}

    with pytest.raises(StorageError):
        _storage(client).open("00000000-0000-0000-0000-000000000000.wav")


def test_filebase_none_body_maps_to_storage_error() -> None:
    client = FakeS3Client()
    client.response = {"Body": None}

    with pytest.raises(StorageError):
        _storage(client).open("00000000-0000-0000-0000-000000000000.wav")


def test_filebase_invalid_body_is_closed_and_maps_to_storage_error() -> None:
    class InvalidBody:
        def __init__(self) -> None:
            self.closed = False

        def read(self, _size: int = -1) -> bytes:
            return b""

        def close(self) -> None:
            self.closed = True

    client = FakeS3Client()
    body = InvalidBody()
    client.response = {"Body": body}

    with pytest.raises(StorageError):
        _storage(client).open("00000000-0000-0000-0000-000000000000.wav")
    assert body.closed is True


@pytest.mark.parametrize("operation", ["upload", "download"])
def test_filebase_provider_errors_map_to_storage_error(tmp_path: Path, operation: str) -> None:
    client = FakeS3Client()
    client.upload_error = BotoCoreError() if operation == "upload" else None
    client.download_error = BotoCoreError() if operation == "download" else None
    storage = _storage(client)
    source = tmp_path / "staged.wav"
    source.write_bytes(b"wav-data")

    with pytest.raises(StorageError):
        if operation == "upload":
            storage.save(source)
        else:
            storage.open("00000000-0000-0000-0000-000000000000.wav")


def test_filebase_rejects_non_opaque_keys_without_calling_provider() -> None:
    client = FakeS3Client()

    with pytest.raises(StorageError):
        _storage(client).open("../../outside.wav")
    assert client.downloads == []


def test_filebase_factory_does_not_fall_back_to_local_storage() -> None:
    settings = SimpleNamespace(
        voice_storage_backend="filebase",
        filebase_access_key_id="access",
        filebase_secret_access_key="secret",
        filebase_bucket_name="aangan-voice",
        filebase_endpoint_url="https://s3.filebase.io",
        filebase_region="auto",
        voice_message_storage_dir=Path("unused"),
    )
    with (
        patch("app.api.voice_messages.get_settings", return_value=settings),
        patch("app.api.voice_messages.FilebasePrivateAudioStorage") as filebase_storage,
    ):
        get_voice_message_storage()

    filebase_storage.assert_called_once_with(
        access_key_id="access",
        secret_access_key="secret",
        bucket_name="aangan-voice",
        endpoint_url="https://s3.filebase.io",
        region="auto",
    )


def _register(client: TestClient, email: str) -> str:
    response = client.post(
        "/api/auth/register",
        json={"email": email, "password": "secure-test-password", "display_name": "Member"},
    )
    assert response.status_code == 201
    return response.json()["access_token"]


def _create_family(email: str) -> Family:
    with SessionLocal() as db:
        user = db.query(User).filter(User.email == email).one()
        family = Family(name="Filebase Test Family", creator=user, is_active=True)
        db.add(family)
        db.flush()
        db.add(FamilyMembership(family=family, user=user, role="owner", status="active"))
        db.commit()
        return family


def _wav_bytes() -> bytes:
    stream = io.BytesIO()
    with wave.open(stream, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(8000)
        audio.writeframes(b"\x00\x00" * 8000)
    return stream.getvalue()


def test_filebase_upload_database_failure_deletes_uploaded_key(tmp_path: Path) -> None:
    previous_overrides = app.dependency_overrides.copy()
    client = FakeS3Client()
    storage = _storage(client)
    app.dependency_overrides[get_voice_message_storage] = lambda: storage
    try:
        with TestClient(app) as api_client:
            email = "filebase-db-failure@example.com"
            token = _register(api_client, email)
            family = _create_family(email)
            with patch.object(SQLAlchemySession, "flush", side_effect=SQLAlchemyError("database failure")):
                response = api_client.post(
                    f"/api/families/{family.id}/messages",
                    headers={"Authorization": f"Bearer {token}"},
                    files={"file": ("voice.wav", _wav_bytes(), "audio/wav")},
                )

        assert response.status_code == 500
        assert len(client.uploads) == 1
        uploaded_key = client.uploads[0][2]
        assert client.deletions == [("aangan-voice", uploaded_key)]
        with SessionLocal() as db:
            assert db.query(VoiceMessage).count() == 0
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)
