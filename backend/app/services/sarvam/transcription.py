"""Saaras v4 speech-to-text service."""

from __future__ import annotations

from app.services.sarvam.client import create_sarvam_client
from sarvamai.types.speech_to_text_response import SpeechToTextResponse


MODEL = "saaras:v4"
MODE = "transcribe"


def transcribe_audio(
    audio: bytes,
    *,
    filename: str,
    content_type: str | None,
    language_code: str | None = None,
    timeout_seconds: float | None = None,
) -> SpeechToTextResponse:
    """Transcribe audio with Saaras v4 in the source language.

    The installed SDK operation is synchronous; the API route runs this function
    in a worker thread so it does not block the FastAPI event loop.
    """

    client = (
        create_sarvam_client(timeout=timeout_seconds)
        if timeout_seconds is not None
        else create_sarvam_client()
    )
    sdk_file = (filename, audio, content_type or "application/octet-stream")
    request: dict[str, object] = {
        "file": sdk_file,
        "model": MODEL,
        "mode": MODE,
    }
    if language_code:
        request["language_code"] = language_code
    return client.speech_to_text.transcribe(**request)
