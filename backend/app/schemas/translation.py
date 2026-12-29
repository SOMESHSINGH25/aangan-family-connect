"""Text translation request and response schemas."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.config import SARVAM_TRANSLATION_MODES


MAYURA_LANGUAGE_CODES = (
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
MAYURA_SOURCE_LANGUAGE_CODES = (*MAYURA_LANGUAGE_CODES, "auto")
TRANSLATION_MODES = SARVAM_TRANSLATION_MODES
OUTPUT_SCRIPTS = ("roman", "fully-native", "spoken-form-in-native")
MAX_TRANSLATION_INPUT_LENGTH = 1000


class TranslationRequest(BaseModel):
    """Validated request for Mayura v1 text translation."""

    model_config = ConfigDict(extra="forbid")

    input: str = Field(max_length=MAX_TRANSLATION_INPUT_LENGTH)
    source_language_code: Literal[MAYURA_SOURCE_LANGUAGE_CODES]
    target_language_code: Literal[MAYURA_LANGUAGE_CODES]
    mode: Literal[TRANSLATION_MODES] | None = None
    output_script: Literal[OUTPUT_SCRIPTS] | None = None

    @field_validator("input")
    @classmethod
    def input_must_contain_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("input must not be empty or whitespace-only")
        return value


class TranslationResponse(BaseModel):
    """Successful Mayura v1 translation response."""

    model_config = ConfigDict(extra="forbid")

    request_id: str
    translated_text: str
    source_language_code: str
    status: Literal["completed"]
