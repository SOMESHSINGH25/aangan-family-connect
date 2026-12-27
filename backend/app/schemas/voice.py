"""Voice API response schemas."""

from typing import Literal

from pydantic import BaseModel, ConfigDict


class TranscriptionResponse(BaseModel):
    """Successful speech-to-text response."""

    model_config = ConfigDict(extra="forbid")

    request_id: str
    transcript: str
    language_code: str | None
    language_probability: float | None = None
    status: Literal["completed"]
