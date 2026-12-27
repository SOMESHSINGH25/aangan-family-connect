"""Sarvam AI client initialization.

This module intentionally does not make any Sarvam API calls.
"""

from __future__ import annotations

from sarvamai import SarvamAI

from app.core.config import get_settings


class SarvamConfigurationError(RuntimeError):
    """Raised when Sarvam cannot be initialized from the current configuration."""


def create_sarvam_client() -> SarvamAI:
    """Validate configuration and initialize a Sarvam SDK client without making a request."""

    api_key = get_settings().sarvam_api_key
    if not api_key:
        raise SarvamConfigurationError(
            "SARVAM_API_KEY is not configured. Set it in the environment or backend/.env."
        )

    try:
        return SarvamAI(api_subscription_key=api_key)
    except Exception as exc:
        raise SarvamConfigurationError("Unable to initialize the Sarvam AI client.") from exc
