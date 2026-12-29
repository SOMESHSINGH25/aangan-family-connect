"""Voice-related API routes."""

from __future__ import annotations

import asyncio
import base64
import binascii
import io
import wave
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile, status
from sarvamai.core.api_error import ApiError

from app.core.config import get_settings
from app.schemas.tts import SynthesisRequest
from app.schemas.translation import TranslationRequest, TranslationResponse
from app.schemas.voice import TranscriptionResponse
from app.services.sarvam.client import SarvamConfigurationError
from app.services.sarvam.translation import translate_text
from app.services.sarvam.tts import synthesize_speech
from app.services.audio_upload import MAX_DURATION_SECONDS
from app.services.sarvam.transcription import transcribe_audio


router = APIRouter(prefix="/voice", tags=["voice"])

SUPPORTED_EXTENSIONS = {
    ".wav",
    ".mp3",
    ".aac",
    ".flac",
    ".ogg",
    ".opus",
    ".m4a",
    ".mp4",
    ".aiff",
    ".aif",
    ".amr",
    ".wma",
    ".webm",
}
SUPPORTED_CONTENT_TYPES = {
    "audio/wav",
    "audio/x-wav",
    "audio/mpeg",
    "audio/aac",
    "audio/flac",
    "audio/ogg",
    "audio/opus",
    "audio/mp4",
    "video/mp4",
    "audio/x-m4a",
    "audio/aiff",
    "audio/x-aiff",
    "audio/amr",
    "audio/x-ms-wma",
    "audio/webm",
}


def _is_supported_audio(file: UploadFile) -> bool:
    extension = Path(file.filename or "").suffix.lower()
    content_type = (file.content_type or "").lower().split(";", 1)[0].strip()
    return extension in SUPPORTED_EXTENSIONS or content_type in SUPPORTED_CONTENT_TYPES


def _wav_duration_seconds(audio: bytes, filename: str, content_type: str | None) -> float | None:
    """Return WAV duration when it can be measured, otherwise leave it unknown."""

    extension = Path(filename).suffix.lower()
    normalized_type = (content_type or "").lower().split(";", 1)[0].strip()
    if extension not in {".wav", ".wave"} and normalized_type not in {"audio/wav", "audio/x-wav"}:
        return None
    try:
        with wave.open(io.BytesIO(audio), "rb") as wav_file:
            frame_rate = wav_file.getframerate()
            if frame_rate <= 0:
                return None
            return wav_file.getnframes() / frame_rate
    except (wave.Error, EOFError):
        return None


def _provider_http_exception(error: ApiError, service_name: str = "Speech transcription") -> HTTPException:
    """Map provider errors to safe, non-sensitive API responses."""

    if error.status_code == 400:
        return HTTPException(status_code=400, detail=f"Sarvam rejected the {service_name.lower()} request.")
    if error.status_code == 403:
        return HTTPException(status_code=503, detail=f"{service_name} service is not configured correctly.")
    if error.status_code == 429:
        return HTTPException(status_code=503, detail=f"{service_name} service is temporarily rate-limited.")
    return HTTPException(status_code=502, detail=f"{service_name} service is unavailable.")


def _decode_wav_audio(response: Any) -> bytes:
    """Decode and minimally validate the provider's base64 WAV payload."""

    audios = getattr(response, "audios", None)
    if not isinstance(audios, list) or not audios or not isinstance(audios[0], str):
        raise ValueError("provider response did not contain audio")
    audio = base64.b64decode(audios[0], validate=True)
    if len(audio) < 12 or audio[:4] != b"RIFF" or audio[8:12] != b"WAVE":
        raise ValueError("provider response was not a WAV file")
    return audio


@router.post("/transcribe", response_model=TranscriptionResponse)
async def transcribe_voice(
    file: UploadFile = File(...),
    language_code: str | None = Form(default=None),
) -> TranscriptionResponse:
    """Transcribe a short audio recording using Saaras v4."""

    if not _is_supported_audio(file):
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Unsupported audio format. Use a supported audio file type.",
        )

    settings = get_settings()
    audio = await file.read(settings.max_audio_file_size_bytes + 1)
    if not audio:
        raise HTTPException(status_code=400, detail="The audio file is empty.")
    if len(audio) > settings.max_audio_file_size_bytes:
        raise HTTPException(status_code=413, detail="The audio file is too large.")

    duration = _wav_duration_seconds(audio, file.filename or "", file.content_type)
    if duration is not None and duration > MAX_DURATION_SECONDS:
        raise HTTPException(status_code=400, detail="Audio duration must not exceed 30 seconds.")

    normalized_language = language_code.strip() if language_code else None
    if normalized_language == "":
        normalized_language = None

    try:
        response: Any = await asyncio.to_thread(
            transcribe_audio,
            audio,
            filename=file.filename or "audio",
            content_type=file.content_type,
            language_code=normalized_language,
        )
    except SarvamConfigurationError as exc:
        raise HTTPException(status_code=503, detail="Speech transcription service is not configured.") from exc
    except ApiError as exc:
        raise _provider_http_exception(exc) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Speech transcription service is unavailable.") from exc

    request_id = getattr(response, "request_id", None)
    transcript = getattr(response, "transcript", None)
    if not request_id or transcript is None:
        raise HTTPException(status_code=502, detail="Speech transcription service returned an invalid response.")

    return TranscriptionResponse(
        request_id=request_id,
        transcript=transcript,
        language_code=getattr(response, "language_code", None),
        language_probability=getattr(response, "language_probability", None),
        status="completed",
    )


@router.post("/translate", response_model=TranslationResponse)
async def translate_voice(request: TranslationRequest) -> TranslationResponse:
    """Translate text using Mayura v1 without changing the original input."""

    try:
        response: Any = await asyncio.to_thread(
            translate_text,
            request.input,
            source_language_code=request.source_language_code,
            target_language_code=request.target_language_code,
            mode=request.mode,
            output_script=request.output_script,
        )
    except SarvamConfigurationError as exc:
        raise HTTPException(status_code=503, detail="Text translation service is not configured.") from exc
    except ApiError as exc:
        raise _provider_http_exception(exc, "Text translation") from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Text translation service is unavailable.") from exc

    request_id = getattr(response, "request_id", None)
    translated_text = getattr(response, "translated_text", None)
    source_language_code = getattr(response, "source_language_code", None)
    if not request_id or translated_text is None or not source_language_code:
        raise HTTPException(status_code=502, detail="Text translation service returned an invalid response.")

    return TranslationResponse(
        request_id=request_id,
        translated_text=translated_text,
        source_language_code=source_language_code,
        status="completed",
    )


@router.post("/synthesize", response_class=Response)
async def synthesize_voice(request: SynthesisRequest) -> Response:
    """Synthesize text to browser-playable WAV audio using Bulbul v4 Flash."""

    try:
        response: Any = await asyncio.to_thread(
            synthesize_speech,
            request.text,
            target_language_code=request.target_language_code,
            speaker=request.speaker,
            model=request.model,
            pace=request.pace,
            speech_sample_rate=request.speech_sample_rate,
        )
        audio = _decode_wav_audio(response)
    except SarvamConfigurationError as exc:
        raise HTTPException(status_code=503, detail="Text-to-speech service is not configured.") from exc
    except ApiError as exc:
        raise _provider_http_exception(exc, "Text-to-speech") from exc
    except (ValueError, binascii.Error) as exc:
        raise HTTPException(status_code=502, detail="Text-to-speech service returned invalid audio.") from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Text-to-speech service is unavailable.") from exc

    request_id = getattr(response, "request_id", None)
    if not request_id:
        raise HTTPException(status_code=502, detail="Text-to-speech service returned an invalid response.")
    sample_rate = request.speech_sample_rate or 22050
    return Response(
        content=audio,
        media_type="audio/wav",
        headers={
            "X-Request-ID": request_id,
            "X-Audio-Codec": "wav",
            "X-Speech-Sample-Rate": str(sample_rate),
        },
    )
