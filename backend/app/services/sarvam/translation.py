"""Mayura v1 text translation service."""

from __future__ import annotations

from sarvamai.types.translation_response import TranslationResponse as SarvamTranslationResponse

from app.core.config import DEFAULT_SARVAM_TRANSLATION_MODE, get_settings
from app.services.sarvam.client import create_sarvam_client


MODEL = "mayura:v1"
DEFAULT_MODE = DEFAULT_SARVAM_TRANSLATION_MODE


def translate_text(
    input_text: str,
    *,
    source_language_code: str,
    target_language_code: str,
    mode: str | None = None,
    output_script: str | None = None,
    timeout_seconds: float | None = None,
) -> SarvamTranslationResponse:
    """Translate text with Mayura v1 using the synchronous SDK client."""

    client = (
        create_sarvam_client(timeout=timeout_seconds)
        if timeout_seconds is not None
        else create_sarvam_client()
    )
    request: dict[str, object] = {
        "input": input_text,
        "source_language_code": source_language_code,
        "target_language_code": target_language_code,
        "mode": mode or get_settings().sarvam_translation_mode,
        "model": MODEL,
    }
    if output_script is not None:
        request["output_script"] = output_script
    return client.text.translate(**request)
