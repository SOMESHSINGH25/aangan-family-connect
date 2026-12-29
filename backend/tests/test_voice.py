"""Mocked tests for the voice transcription endpoint."""

import io
import wave
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from fastapi.testclient import TestClient
from sarvamai.core.api_error import ApiError

from app.main import app
from app.services.sarvam.client import SarvamConfigurationError


client = TestClient(app)


def _wav_bytes(duration_seconds: float) -> bytes:
    stream = io.BytesIO()
    with wave.open(stream, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(8000)
        audio.writeframes(b"\0\0" * int(duration_seconds * 8000))
    return stream.getvalue()


def _response(language_code: str = "hi-IN") -> SimpleNamespace:
    return SimpleNamespace(
        request_id="request-123",
        transcript="नमस्ते, आप कैसे हैं?",
        language_code=language_code,
        language_probability=0.99,
    )


def test_successful_hindi_transcription() -> None:
    sdk_transcribe = Mock(return_value=_response())
    sdk_client = SimpleNamespace(speech_to_text=SimpleNamespace(transcribe=sdk_transcribe))
    with patch(
        "app.services.sarvam.transcription.create_sarvam_client",
        return_value=sdk_client,
    ):
        response = client.post(
            "/api/voice/transcribe",
            files={"file": ("greeting.wav", b"audio-bytes", "audio/wav")},
        )

    assert response.status_code == 200
    assert response.json() == {
        "request_id": "request-123",
        "transcript": "नमस्ते, आप कैसे हैं?",
        "language_code": "hi-IN",
        "language_probability": 0.99,
        "status": "completed",
    }
    sdk_transcribe.assert_called_once_with(
        file=("greeting.wav", b"audio-bytes", "audio/wav"),
        model="saaras:v4",
        mode="transcribe",
    )


def test_automatic_language_detection_omits_language_code() -> None:
    with patch("app.api.voice.transcribe_audio", return_value=_response("mr-IN")) as transcribe:
        response = client.post(
            "/api/voice/transcribe",
            files={"file": ("greeting.mp3", b"audio-bytes", "audio/mpeg")},
        )

    assert response.status_code == 200
    assert response.json()["language_code"] == "mr-IN"
    assert transcribe.call_args.kwargs["language_code"] is None


def test_optional_language_code_is_forwarded() -> None:
    with patch("app.api.voice.transcribe_audio", return_value=_response()) as transcribe:
        response = client.post(
            "/api/voice/transcribe",
            files={"file": ("greeting.flac", b"audio-bytes", "audio/flac")},
            data={"language_code": "hi-IN"},
        )

    assert response.status_code == 200
    assert transcribe.call_args.kwargs["language_code"] == "hi-IN"


def test_empty_audio_is_rejected() -> None:
    response = client.post(
        "/api/voice/transcribe",
        files={"file": ("empty.wav", b"", "audio/wav")},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "The audio file is empty."


@pytest.mark.parametrize("duration", [29.0, 30.0])
def test_legacy_transcription_accepts_audio_at_or_below_thirty_seconds(duration: float) -> None:
    with patch("app.api.voice.transcribe_audio", return_value=_response()) as transcribe:
        response = client.post(
            "/api/voice/transcribe",
            files={"file": ("recording.wav", _wav_bytes(duration), "audio/wav")},
        )

    assert response.status_code == 200
    transcribe.assert_called_once()


def test_legacy_transcription_rejects_audio_above_thirty_seconds() -> None:
    with patch("app.api.voice.transcribe_audio") as transcribe:
        response = client.post(
            "/api/voice/transcribe",
            files={"file": ("recording.wav", _wav_bytes(30.01), "audio/wav")},
        )

    assert response.status_code == 400
    assert response.json()["detail"] == "Audio duration must not exceed 30 seconds."
    transcribe.assert_not_called()


def test_unsupported_file_type_is_rejected() -> None:
    response = client.post(
        "/api/voice/transcribe",
        files={"file": ("notes.txt", b"not audio", "text/plain")},
    )

    assert response.status_code == 415
    assert response.json()["detail"] == "Unsupported audio format. Use a supported audio file type."


def test_missing_api_key_is_reported_without_exposing_details() -> None:
    with patch(
        "app.services.sarvam.transcription.create_sarvam_client",
        side_effect=SarvamConfigurationError("SARVAM_API_KEY is not configured: secret-value"),
    ):
        response = client.post(
            "/api/voice/transcribe",
            files={"file": ("greeting.wav", b"audio-bytes", "audio/wav")},
        )

    assert response.status_code == 503
    assert response.json()["detail"] == "Speech transcription service is not configured."
    assert "secret-value" not in response.text


def test_sarvam_api_failure_is_safe() -> None:
    with patch(
        "app.api.voice.transcribe_audio",
        side_effect=ApiError(status_code=500, body={"message": "private provider detail"}),
    ):
        response = client.post(
            "/api/voice/transcribe",
            files={"file": ("greeting.webm", b"audio-bytes", "audio/webm")},
        )

    assert response.status_code == 502
    assert response.json()["detail"] == "Speech transcription service is unavailable."
    assert "private provider detail" not in response.text
