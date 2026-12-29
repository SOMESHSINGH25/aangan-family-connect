"""Bounded staging and structural validation for uploaded audio."""

from __future__ import annotations

import math
import os
import struct
import tempfile
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from app.core.config import get_settings


MAX_UPLOAD_BYTES = 25_000_000
MAX_DURATION_SECONDS = 30.0
UPLOAD_COPY_CHUNK_BYTES = 64 * 1024
SUPPORTED_WAV_EXTENSIONS = {".wav", ".wave"}
SUPPORTED_WAV_MIME_TYPES = {"audio/wav", "audio/x-wav"}


def effective_max_upload_bytes() -> int:
    """Apply the configured audio limit without exceeding the Phase 3B hard cap."""

    return min(MAX_UPLOAD_BYTES, get_settings().max_audio_file_size_bytes)


class AudioUploadError(ValueError):
    """Base error for invalid audio upload metadata or content."""


class UnsupportedAudioError(AudioUploadError):
    """The filename or declared MIME type is not a supported WAV combination."""


class EmptyAudioError(AudioUploadError):
    """The uploaded audio contains no bytes or audio frames."""


class AudioTooLargeError(AudioUploadError):
    """The upload exceeds the configured hard size limit."""


class InvalidAudioError(AudioUploadError):
    """The file is not a complete supported PCM WAV recording."""


class AudioDurationError(AudioUploadError):
    """The WAV duration is invalid or exceeds the supported limit."""


@dataclass(frozen=True)
class ValidatedAudio:
    """Verified WAV metadata derived from the file rather than request headers."""

    size: int
    duration: float
    mime_type: str


def validate_client_audio_metadata(filename: str | None, content_type: str | None) -> str:
    """Require a matching WAV filename extension and supported declared MIME type."""

    extension = Path(filename or "").suffix.lower()
    normalized_type = (content_type or "").split(";", 1)[0].strip().lower()
    if extension not in SUPPORTED_WAV_EXTENSIONS or normalized_type not in SUPPORTED_WAV_MIME_TYPES:
        raise UnsupportedAudioError
    return normalized_type


def copy_upload_to_temporary_file(source: BinaryIO) -> tuple[Path, int]:
    """Copy an upload to a temporary file while enforcing a strict byte limit."""

    maximum_size = effective_max_upload_bytes()
    file_descriptor, temporary_name = tempfile.mkstemp(prefix="aangan-voice-", suffix=".wav")
    temporary_path = Path(temporary_name)
    total_size = 0
    try:
        source.seek(0)
        with os.fdopen(file_descriptor, "wb") as target:
            while True:
                chunk = source.read(min(UPLOAD_COPY_CHUNK_BYTES, maximum_size - total_size + 1))
                if not chunk:
                    break
                total_size += len(chunk)
                if total_size > maximum_size:
                    raise AudioTooLargeError
                target.write(chunk)
        if total_size == 0:
            raise EmptyAudioError
        return temporary_path, total_size
    except BaseException:
        temporary_path.unlink(missing_ok=True)
        raise


def _duration_seconds(frame_count: int | float, frame_rate: int | float) -> float:
    if (
        not math.isfinite(frame_count)
        or not math.isfinite(frame_rate)
        or frame_count <= 0
        or frame_rate <= 0
    ):
        raise AudioDurationError
    duration = frame_count / frame_rate
    if not math.isfinite(duration) or duration <= 0:
        raise AudioDurationError
    if duration > MAX_DURATION_SECONDS:
        raise AudioDurationError
    return duration


def _read_riff_wave_metadata(path: Path, size: int) -> tuple[int, int, int, int, int, int, int]:
    """Validate RIFF chunk boundaries and return PCM format plus data-chunk size."""

    with path.open("rb") as audio_file:
        header = audio_file.read(12)
        if (
            len(header) != 12
            or header[:4] != b"RIFF"
            or header[8:12] != b"WAVE"
            or int.from_bytes(header[4:8], "little") + 8 != size
        ):
            raise InvalidAudioError

        offset = 12
        format_fields: tuple[int, int, int, int, int] | None = None
        data_size: int | None = None
        while offset < size:
            if size - offset < 8:
                raise InvalidAudioError
            audio_file.seek(offset)
            chunk_header = audio_file.read(8)
            chunk_id = chunk_header[:4]
            chunk_size = int.from_bytes(chunk_header[4:8], "little")
            data_offset = offset + 8
            padded_chunk_size = chunk_size + (chunk_size & 1)
            if padded_chunk_size > size - data_offset:
                raise InvalidAudioError

            if chunk_id == b"fmt ":
                if format_fields is not None or chunk_size < 16:
                    raise InvalidAudioError
                raw_format = audio_file.read(16)
                if len(raw_format) != 16:
                    raise InvalidAudioError
                format_fields = struct.unpack("<HHIIHH", raw_format)
            elif chunk_id == b"data":
                if data_size is not None:
                    raise InvalidAudioError
                data_size = chunk_size

            offset = data_offset + padded_chunk_size

        if offset != size or format_fields is None or data_size is None:
            raise InvalidAudioError
        return (*format_fields, data_size)


def validate_wav_file(path: Path, size: int) -> ValidatedAudio:
    """Validate RIFF/WAVE boundaries and read the complete PCM payload in chunks."""

    try:
        format_tag, channels_in_header, frame_rate_in_header, byte_rate, block_align, bits_per_sample, data_size = (
            _read_riff_wave_metadata(path, size)
        )
        sample_width_in_header = (bits_per_sample + 7) // 8
        if (
            channels_in_header <= 0
            or frame_rate_in_header <= 0
            or bits_per_sample not in {8, 16, 24, 32}
            or block_align != channels_in_header * sample_width_in_header
            or byte_rate != frame_rate_in_header * block_align
        ):
            raise InvalidAudioError

        with wave.open(str(path), "rb") as audio:
            channels = audio.getnchannels()
            sample_width = audio.getsampwidth()
            frame_rate = audio.getframerate()
            frame_count = audio.getnframes()
            if (
                audio.getcomptype() != "NONE"
                or channels <= 0
                or sample_width not in {1, 2, 3, 4}
                or frame_rate <= 0
                or frame_count <= 0
            ):
                raise InvalidAudioError
            if (
                format_tag not in {1, 0xFFFE}
                or channels != channels_in_header
                or sample_width != sample_width_in_header
                or frame_rate != frame_rate_in_header
            ):
                raise InvalidAudioError

            duration = _duration_seconds(frame_count, frame_rate)
            frame_size = channels * sample_width
            expected_data_size = frame_count * frame_size
            if data_size % frame_size != 0 or expected_data_size != data_size:
                raise InvalidAudioError

            frames_remaining = frame_count
            while frames_remaining:
                frame_batch = min(frames_remaining, max(1, UPLOAD_COPY_CHUNK_BYTES // frame_size))
                frame_data = audio.readframes(frame_batch)
                if len(frame_data) != frame_batch * frame_size:
                    raise InvalidAudioError
                frames_remaining -= frame_batch
    except AudioUploadError:
        raise
    except (wave.Error, EOFError, OSError, OverflowError, ValueError) as exc:
        raise InvalidAudioError from exc

    return ValidatedAudio(size=size, duration=duration, mime_type="audio/wav")
