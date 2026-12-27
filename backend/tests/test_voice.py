"""Mocked tests for the voice transcription endpoint."""

from types import SimpleNamespace
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
from sarvamai.core.api_error import ApiError

from app.main import app
from app.services.sarvam.client import SarvamConfigurationError


client = TestClient(app)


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
