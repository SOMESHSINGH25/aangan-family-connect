"""Mocked tests for the Bulbul text-to-speech endpoint."""

import base64
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
from sarvamai.core.api_error import ApiError

from app.main import app
from app.services.sarvam.client import SarvamConfigurationError


client = TestClient(app)
WAV_BYTES = b"RIFF" + b"\x00" * 4 + b"WAVE" + b"\x00" * 8


def _response() -> SimpleNamespace:
    return SimpleNamespace(
        request_id="tts-request-123",
        audios=[base64.b64encode(WAV_BYTES).decode("ascii")],
    )


def test_hindi_synthesis_verifies_sdk_method_model_and_parameters() -> None:
    sdk_convert = Mock(return_value=_response())
    sdk_client = SimpleNamespace(text_to_speech=SimpleNamespace(convert=sdk_convert))
    with patch("app.services.sarvam.tts.create_sarvam_client", return_value=sdk_client):
        response = client.post(
            "/api/voice/synthesize",
            json={"text": "नमस्ते, आप कैसे हैं?", "target_language_code": "hi-IN"},
        )

    assert response.status_code == 200
    assert response.content == WAV_BYTES
    assert response.headers["content-type"] == "audio/wav"
    assert response.headers["x-request-id"] == "tts-request-123"
    assert response.headers["x-audio-codec"] == "wav"
    sdk_convert.assert_called_once_with(
        text="नमस्ते, आप कैसे हैं?",
        language_code="hi-IN",
        speaker="shubh_enhi_ads",
        model="bulbul:v4-flash",
        output_audio_codec="wav",
    )


def test_english_synthesis() -> None:
    with patch("app.api.voice.synthesize_speech", return_value=_response()) as synthesize:
        response = client.post(
            "/api/voice/synthesize",
            json={"text": "Hello, how are you?", "target_language_code": "en-IN"},
        )

    assert response.status_code == 200
    assert response.content == WAV_BYTES
    assert synthesize.call_args.kwargs["target_language_code"] == "en-IN"


def test_supported_speaker_selection_and_optional_parameters() -> None:
    with patch("app.api.voice.synthesize_speech", return_value=_response()) as synthesize:
        response = client.post(
            "/api/voice/synthesize",
            json={
                "text": "नमस्ते",
                "target_language_code": "hi-IN",
                "speaker": "simran_hi_conversation",
                "pace": 1.1,
                "speech_sample_rate": 24000,
            },
        )

    assert response.status_code == 200
    assert synthesize.call_args.kwargs["speaker"] == "simran_hi_conversation"
    assert synthesize.call_args.kwargs["pace"] == 1.1
    assert synthesize.call_args.kwargs["speech_sample_rate"] == 24000
    assert response.headers["x-speech-sample-rate"] == "24000"


def test_default_model_and_speaker_behaviour() -> None:
    with patch("app.services.sarvam.tts.create_sarvam_client") as create_client:
        sdk_convert = Mock(return_value=_response())
        create_client.return_value = SimpleNamespace(text_to_speech=SimpleNamespace(convert=sdk_convert))
        response = client.post(
            "/api/voice/synthesize",
            json={"text": "नमस्ते", "target_language_code": "hi-IN"},
        )

    assert response.status_code == 200
    assert sdk_convert.call_args.kwargs["model"] == "bulbul:v4-flash"
    assert sdk_convert.call_args.kwargs["speaker"] == "shubh_enhi_ads"


def test_empty_text_is_rejected() -> None:
    response = client.post(
        "/api/voice/synthesize",
        json={"text": "  ", "target_language_code": "hi-IN"},
    )

    assert response.status_code == 422


def test_excessively_long_text_is_rejected() -> None:
    response = client.post(
        "/api/voice/synthesize",
        json={"text": "a" * 2501, "target_language_code": "hi-IN"},
    )

    assert response.status_code == 422


def test_unsupported_language_is_rejected() -> None:
    response = client.post(
        "/api/voice/synthesize",
        json={"text": "Hello", "target_language_code": "fr-FR"},
    )

    assert response.status_code == 422


def test_unsupported_speaker_is_rejected() -> None:
    response = client.post(
        "/api/voice/synthesize",
        json={
            "text": "Hello",
            "target_language_code": "en-IN",
            "speaker": "not-a-real-speaker",
        },
    )

    assert response.status_code == 422


def test_missing_api_key_is_reported_without_exposing_details() -> None:
    with patch(
        "app.services.sarvam.tts.create_sarvam_client",
        side_effect=SarvamConfigurationError("SARVAM_API_KEY is not configured: secret-value"),
    ):
        response = client.post(
            "/api/voice/synthesize",
            json={"text": "नमस्ते", "target_language_code": "hi-IN"},
        )

    assert response.status_code == 503
    assert response.json()["detail"] == "Text-to-speech service is not configured."
    assert "secret-value" not in response.text


def test_sarvam_api_failure_is_safe() -> None:
    with patch(
        "app.api.voice.synthesize_speech",
        side_effect=ApiError(status_code=500, body={"message": "private provider detail"}),
    ):
        response = client.post(
            "/api/voice/synthesize",
            json={"text": "Hello", "target_language_code": "en-IN"},
        )

    assert response.status_code == 502
    assert response.json()["detail"] == "Text-to-speech service is unavailable."
    assert "private provider detail" not in response.text


def test_invalid_audio_payload_is_not_returned_as_playable_audio() -> None:
    invalid_response = SimpleNamespace(
        request_id="tts-request-123",
        audios=[base64.b64encode(b"not audio").decode("ascii")],
    )
    with patch("app.api.voice.synthesize_speech", return_value=invalid_response):
        response = client.post(
            "/api/voice/synthesize",
            json={"text": "Hello", "target_language_code": "en-IN"},
        )

    assert response.status_code == 502
    assert response.json()["detail"] == "Text-to-speech service returned invalid audio."
