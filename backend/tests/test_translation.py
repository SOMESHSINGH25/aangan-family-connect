"""Mocked tests for the Mayura v1 translation endpoint."""

from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from fastapi.testclient import TestClient
from sarvamai.core.api_error import ApiError

from app.core.config import DEFAULT_SARVAM_TRANSLATION_MODE, get_settings
from app.main import app
from app.services.sarvam.client import SarvamConfigurationError


client = TestClient(app)


def _response(source_language_code: str = "hi-IN") -> SimpleNamespace:
    return SimpleNamespace(
        request_id="translation-request-123",
        translated_text="Hello, how are you?",
        source_language_code=source_language_code,
    )


def test_hindi_to_english_translation_verifies_sdk_parameters() -> None:
    sdk_translate = Mock(return_value=_response())
    sdk_client = SimpleNamespace(text=SimpleNamespace(translate=sdk_translate))
    with patch("app.services.sarvam.translation.create_sarvam_client", return_value=sdk_client):
        response = client.post(
            "/api/voice/translate",
            json={
                "input": "नमस्ते, आप कैसे हैं?",
                "source_language_code": "hi-IN",
                "target_language_code": "en-IN",
            },
        )

    assert response.status_code == 200
    assert response.json() == {
        "request_id": "translation-request-123",
        "translated_text": "Hello, how are you?",
        "source_language_code": "hi-IN",
        "status": "completed",
    }
    sdk_translate.assert_called_once_with(
        input="नमस्ते, आप कैसे हैं?",
        source_language_code="hi-IN",
        target_language_code="en-IN",
        mode="classic-colloquial",
        model="mayura:v1",
    )


def test_default_translation_mode_is_classic_colloquial() -> None:
    get_settings.cache_clear()
    assert get_settings().sarvam_translation_mode == DEFAULT_SARVAM_TRANSLATION_MODE
    assert DEFAULT_SARVAM_TRANSLATION_MODE == "classic-colloquial"


def test_environment_translation_mode_is_validated_and_used(monkeypatch) -> None:
    monkeypatch.setenv("SARVAM_TRANSLATION_MODE", "formal")
    get_settings.cache_clear()
    try:
        assert get_settings().sarvam_translation_mode == "formal"
    finally:
        get_settings.cache_clear()


@pytest.mark.parametrize("mode", ["formal", "modern-colloquial", "classic-colloquial", "code-mixed"])
def test_explicit_translation_modes_are_forwarded(mode: str) -> None:
    with patch("app.api.voice.translate_text", return_value=_response()) as translate:
        response = client.post(
            "/api/voice/translate",
            json={
                "input": "आप कैसे हैं?",
                "source_language_code": "hi-IN",
                "target_language_code": "en-IN",
                "mode": mode,
            },
        )

    assert response.status_code == 200
    assert translate.call_args.kwargs["mode"] == mode


def test_hindi_to_tamil_translation() -> None:
    with patch(
        "app.api.voice.translate_text",
        return_value=_response(),
    ) as translate:
        response = client.post(
            "/api/voice/translate",
            json={
                "input": "नमस्ते",
                "source_language_code": "hi-IN",
                "target_language_code": "ta-IN",
            },
        )

    assert response.status_code == 200
    translate.assert_called_once()
    assert translate.call_args.kwargs["target_language_code"] == "ta-IN"


def test_automatic_source_language_detection() -> None:
    with patch("app.api.voice.translate_text", return_value=_response("hi-IN")) as translate:
        response = client.post(
            "/api/voice/translate",
            json={
                "input": "नमस्ते",
                "source_language_code": "auto",
                "target_language_code": "en-IN",
            },
        )

    assert response.status_code == 200
    assert response.json()["source_language_code"] == "hi-IN"
    assert translate.call_args.kwargs["source_language_code"] == "auto"


def test_modern_colloquial_mode_is_forwarded() -> None:
    with patch("app.api.voice.translate_text", return_value=_response()) as translate:
        response = client.post(
            "/api/voice/translate",
            json={
                "input": "आप कैसे हैं?",
                "source_language_code": "hi-IN",
                "target_language_code": "en-IN",
                "mode": "modern-colloquial",
            },
        )

    assert response.status_code == 200
    assert translate.call_args.kwargs["mode"] == "modern-colloquial"


def test_optional_output_script_is_forwarded() -> None:
    with patch("app.api.voice.translate_text", return_value=_response()) as translate:
        response = client.post(
            "/api/voice/translate",
            json={
                "input": "नमस्ते",
                "source_language_code": "hi-IN",
                "target_language_code": "en-IN",
                "output_script": "roman",
            },
        )

    assert response.status_code == 200
    assert translate.call_args.kwargs["output_script"] == "roman"


def test_empty_input_is_rejected() -> None:
    response = client.post(
        "/api/voice/translate",
        json={
            "input": "   ",
            "source_language_code": "hi-IN",
            "target_language_code": "en-IN",
        },
    )

    assert response.status_code == 422


def test_input_over_1000_characters_is_rejected() -> None:
    response = client.post(
        "/api/voice/translate",
        json={
            "input": "a" * 1001,
            "source_language_code": "hi-IN",
            "target_language_code": "en-IN",
        },
    )

    assert response.status_code == 422


def test_unsupported_language_code_is_rejected() -> None:
    response = client.post(
        "/api/voice/translate",
        json={
            "input": "नमस्ते",
            "source_language_code": "fr-FR",
            "target_language_code": "en-IN",
        },
    )

    assert response.status_code == 422


def test_missing_api_key_is_reported_without_exposing_details() -> None:
    with patch(
        "app.services.sarvam.translation.create_sarvam_client",
        side_effect=SarvamConfigurationError("SARVAM_API_KEY is not configured: secret-value"),
    ):
        response = client.post(
            "/api/voice/translate",
            json={
                "input": "नमस्ते",
                "source_language_code": "hi-IN",
                "target_language_code": "en-IN",
            },
        )

    assert response.status_code == 503
    assert response.json()["detail"] == "Text translation service is not configured."
    assert "secret-value" not in response.text


def test_sarvam_api_failure_is_safe() -> None:
    with patch(
        "app.api.voice.translate_text",
        side_effect=ApiError(status_code=500, body={"message": "private provider detail"}),
    ):
        response = client.post(
            "/api/voice/translate",
            json={
                "input": "नमस्ते",
                "source_language_code": "hi-IN",
                "target_language_code": "en-IN",
            },
        )

    assert response.status_code == 502
    assert response.json()["detail"] == "Text translation service is unavailable."
    assert "private provider detail" not in response.text
