"""Text-to-speech request validation schemas."""

from __future__ import annotations

from typing import Literal, get_args, get_origin

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sarvamai.types.text_to_speech_speaker import TextToSpeechSpeaker


BULBUL_LANGUAGE_CODES = (
    "bn-IN",
    "en-IN",
    "gu-IN",
    "hi-IN",
    "kn-IN",
    "ml-IN",
    "mr-IN",
    "od-IN",
    "pa-IN",
    "ta-IN",
    "te-IN",
)
BULBUL_MODELS = ("bulbul:v4-flash", "bulbul:v3")
SUPPORTED_SAMPLE_RATES = (8000, 16000, 22050, 24000, 32000, 44100, 48000)

_BULBUL_V3_SPEAKERS = frozenset(
    {
        "shubh",
        "aditya",
        "ritu",
        "priya",
        "neha",
        "rahul",
        "pooja",
        "rohan",
        "simran",
        "kavya",
        "amit",
        "dev",
        "ishita",
        "shreya",
        "ratan",
        "varun",
        "manan",
        "sumit",
        "roopa",
        "kabir",
        "aayan",
        "ashutosh",
        "advait",
        "anand",
        "tanya",
        "tarun",
        "sunny",
        "mani",
        "gokul",
        "vijay",
        "shruti",
        "suhani",
        "mohit",
        "kavitha",
        "rehan",
        "soham",
        "rupali",
    }
)


def _sdk_literal_values(alias: object) -> frozenset[str]:
    """Read literal speaker values from the installed SDK type alias."""

    values: set[str] = set()
    for argument in get_args(alias):
        if get_origin(argument) is Literal:
            values.update(value for value in get_args(argument) if isinstance(value, str))
    return frozenset(values)


_ALL_SPEAKERS = _sdk_literal_values(TextToSpeechSpeaker)
_BULBUL_V4_SPEAKERS = _ALL_SPEAKERS - _BULBUL_V3_SPEAKERS
DEFAULT_V4_SPEAKER = "shubh_enhi_ads"
DEFAULT_V3_SPEAKER = "shubh"


class SynthesisRequest(BaseModel):
    """Validated request for Bulbul text-to-speech synthesis."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(max_length=2500)
    target_language_code: Literal[BULBUL_LANGUAGE_CODES]
    speaker: str | None = None
    model: Literal[BULBUL_MODELS] = "bulbul:v4-flash"
    pace: float | None = Field(default=None, ge=0.5, le=2.0)
    speech_sample_rate: Literal[SUPPORTED_SAMPLE_RATES] | None = None

    @field_validator("text")
    @classmethod
    def text_must_contain_content(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("text must not be empty or whitespace-only")
        return value

    @model_validator(mode="after")
    def speaker_must_match_model(self) -> SynthesisRequest:
        if self.speaker is None:
            return self
        valid_speakers = _BULBUL_V3_SPEAKERS if self.model == "bulbul:v3" else _BULBUL_V4_SPEAKERS
        if self.speaker not in valid_speakers:
            raise ValueError("speaker is not supported by the selected Bulbul model")
        return self
