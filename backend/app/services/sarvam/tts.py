"""Bulbul v4 Flash text-to-speech service."""

from __future__ import annotations

from sarvamai.types.text_to_speech_response import TextToSpeechResponse

from app.schemas.tts import DEFAULT_V3_SPEAKER, DEFAULT_V4_SPEAKER
from app.services.sarvam.client import create_sarvam_client


DEFAULT_MODEL = "bulbul:v4-flash"
OUTPUT_AUDIO_CODEC = "wav"


def synthesize_speech(
    text: str,
    *,
    target_language_code: str,
    speaker: str | None = None,
    model: str = DEFAULT_MODEL,
    pace: float | None = None,
    speech_sample_rate: int | None = None,
    timeout_seconds: float | None = None,
) -> TextToSpeechResponse:
    """Generate WAV audio using the synchronous Bulbul SDK operation."""

    client = create_sarvam_client(timeout=timeout_seconds)
    selected_speaker = speaker or (DEFAULT_V3_SPEAKER if model == "bulbul:v3" else DEFAULT_V4_SPEAKER)
    request: dict[str, object] = {
        "text": text,
        "language_code": target_language_code,
        "speaker": selected_speaker,
        "model": model,
        "output_audio_codec": OUTPUT_AUDIO_CODEC,
    }
    if pace is not None:
        request["pace"] = pace
    if speech_sample_rate is not None:
        request["speech_sample_rate"] = speech_sample_rate
    return client.text_to_speech.convert(**request)
