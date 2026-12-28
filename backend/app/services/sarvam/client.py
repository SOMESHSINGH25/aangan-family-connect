"""Sarvam AI client initialization."""

from __future__ import annotations

from sarvamai import SarvamAI

from app.core.config import get_settings


class SarvamConfigurationError(RuntimeError):
    """Raised when Sarvam cannot be initialized from the current configuration."""


def create_sarvam_client(*, timeout: float | None = None) -> SarvamAI:
    """Validate configuration and initialize a Sarvam SDK client without making a request."""

    api_key = get_settings().sarvam_api_key
    if not api_key:
        raise SarvamConfigurationError(
            "SARVAM_API_KEY is not configured. Set it in the environment or backend/.env."
        )

    try:
        if timeout is not None:
            return SarvamAI(api_subscription_key=api_key, timeout=timeout)
        return SarvamAI(api_subscription_key=api_key)
    except Exception as exc:
        raise SarvamConfigurationError("Unable to initialize the Sarvam AI client.") from exc
