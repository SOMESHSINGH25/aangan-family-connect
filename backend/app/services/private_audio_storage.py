"""Private audio storage interface and local filesystem implementation."""

from __future__ import annotations

import logging
import os
import shutil
import uuid
from pathlib import Path
from typing import BinaryIO, Protocol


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
        try:
            stem, suffix = storage_key.rsplit(".", 1)
            parsed_uuid = uuid.UUID(stem)
        except (AttributeError, ValueError) as exc:
            raise StorageError from exc
        if suffix != "wav" or str(parsed_uuid) != stem:
            raise StorageError

        path = (self.root / storage_key).resolve()
        if path.parent != self.root:
            raise StorageError
        return path
