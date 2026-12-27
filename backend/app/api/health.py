"""Health-check endpoint."""

from fastapi import APIRouter

from app.core.config import get_settings


router = APIRouter(tags=["health"])


@router.get("/health")
def health_check() -> dict[str, str]:
    """Return the current application health and environment."""

    settings = get_settings()
    return {
        "application": settings.application_name,
        "status": "healthy",
        "environment": settings.environment,
    }
