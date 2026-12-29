"""Private audio storage interface and local filesystem implementation."""

from __future__ import annotations

import logging
import os
import shutil
import uuid
from pathlib import Path
from typing import BinaryIO, Protocol, cast

import boto3
from botocore.config import Config as BotoConfig
from botocore.exceptions import BotoCoreError, ClientError


logger = logging.getLogger(__name__)


class StorageError(RuntimeError):
    """A private audio storage operation failed."""


class StoredAudioNotFoundError(StorageError):
    """A previously stored audio object does not exist."""


class VoiceMessageStorage(Protocol):
    """Storage operations required by voice-message business logic."""

    def save(self, source_path: Path) -> str:
        """Persist validated audio and return an opaque storage key."""

    def delete(self, storage_key: str) -> None:
        """Delete a previously stored object by its opaque key."""

    def open(self, storage_key: str) -> BinaryIO:
        """Open a stored object for bounded, read-only processing."""


def validate_audio_storage_key(storage_key: str) -> str:
    """Validate and return an opaque UUID-based WAV object key."""

    try:
        stem, suffix = storage_key.rsplit(".", 1)
        parsed_uuid = uuid.UUID(stem)
    except (AttributeError, ValueError) as exc:
        raise StorageError from exc
    if suffix != "wav" or str(parsed_uuid) != stem:
        raise StorageError
    return storage_key


class LocalPrivateAudioStorage:
    """Store uploads under an application-private directory using UUID keys."""

    def __init__(self, root: Path) -> None:
        self.root = root.expanduser().resolve()

    def save(self, source_path: Path) -> str:
        storage_key = f"{uuid.uuid4()}.wav"
        destination: Path | None = None
        created = False
        try:
            self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
            if os.name != "nt":
                self.root.chmod(0o700)
            destination = self._path_for_key(storage_key)
            descriptor = os.open(
                destination,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0),
                0o600,
            )
            created = True
            with os.fdopen(descriptor, "wb") as target:
                with source_path.open("rb") as source:
                    shutil.copyfileobj(source, target, length=64 * 1024)
                target.flush()
        except OSError as exc:
            if created and destination is not None:
                try:
                    destination.unlink(missing_ok=True)
                except OSError as cleanup_error:
                    logger.exception(
                        "Could not clean up incomplete private audio key %s after a storage write failure.",
                        storage_key,
                    )
                    raise StorageError("Could not clean up an incomplete local audio object.") from cleanup_error
            raise StorageError from exc
        return storage_key

    def delete(self, storage_key: str) -> None:
        try:
            path = self._path_for_key(storage_key)
            path.unlink(missing_ok=True)
        except OSError as exc:
            raise StorageError from exc

    def open(self, storage_key: str) -> BinaryIO:
        try:
            return self._path_for_key(storage_key).open("rb")
        except FileNotFoundError as exc:
            raise StoredAudioNotFoundError from exc
        except OSError as exc:
            raise StorageError from exc

    def _path_for_key(self, storage_key: str) -> Path:
        validate_audio_storage_key(storage_key)

        path = (self.root / storage_key).resolve()
        if path.parent != self.root:
            raise StorageError
        return path


class FilebasePrivateAudioStorage:
    """Store private audio objects in a Filebase S3-compatible bucket."""

    def __init__(self, *, access_key_id: str, secret_access_key: str, bucket_name: str,
                 endpoint_url: str, region: str, client=None) -> None:
        self.bucket_name = bucket_name
        self._client = client or boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            region_name=region,
            aws_access_key_id=access_key_id,
            aws_secret_access_key=secret_access_key,
            config=BotoConfig(
                signature_version="s3v4",
                connect_timeout=10,
                read_timeout=60,
                retries={"max_attempts": 3, "mode": "standard"},
            ),
        )

    def save(self, source_path: Path) -> str:
        storage_key = f"{uuid.uuid4()}.wav"
        try:
            self._client.upload_file(
                str(source_path), self.bucket_name, storage_key,
                ExtraArgs={"ContentType": "audio/wav"},
            )
        except (BotoCoreError, ClientError, OSError) as exc:
            logger.exception("Private audio upload to object storage failed.")
            raise StorageError from exc
        return storage_key

    def delete(self, storage_key: str) -> None:
        validate_audio_storage_key(storage_key)
        try:
            self._client.delete_object(Bucket=self.bucket_name, Key=storage_key)
        except (BotoCoreError, ClientError) as exc:
            logger.exception("Private audio object cleanup failed.")
            raise StorageError from exc

    def open(self, storage_key: str) -> BinaryIO:
        validate_audio_storage_key(storage_key)
        try:
            response = self._client.get_object(Bucket=self.bucket_name, Key=storage_key)
            return _validated_response_body(response)
        except ClientError as exc:
            error_code = str(exc.response.get("Error", {}).get("Code", ""))
            if error_code in {"404", "NoSuchKey", "NoSuchObject", "NotFound"}:
                raise StoredAudioNotFoundError from exc
            logger.exception("Private audio object retrieval failed.")
            raise StorageError from exc
        except BotoCoreError as exc:
            logger.exception("Private audio object retrieval failed.")
            raise StorageError from exc


def _validated_response_body(response: object) -> BinaryIO:
    """Return a usable S3 response body without exposing provider details."""

    try:
        body = response["Body"]  # type: ignore[index]
    except (AttributeError, KeyError, TypeError) as exc:
        raise StorageError from exc

    if body is None:
        raise StorageError

    read = getattr(body, "read", None)
    close = getattr(body, "close", None)
    enter = getattr(body, "__enter__", None)
    exit_ = getattr(body, "__exit__", None)
    if not all(callable(method) for method in (read, close, enter, exit_)):
        if callable(close):
            try:
                close()
            except Exception:
                logger.exception("Could not close an unusable private audio response body.")
        raise StorageError
    return cast(BinaryIO, body)
