"""Authenticated user profile routes."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.core.languages import MAYURA_LANGUAGE_CODES
from app.core.security import SecurityConfigurationError
from app.db.base import utc_now
from app.db.session import get_db
from app.models.user import User
from app.schemas.user import ProfileUpdateRequest, UserResponse


router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me", response_model=UserResponse)
def current_user(user: User = Depends(get_current_user)) -> User:
    """Return the authenticated user's profile."""

    return user


@router.patch("/me", response_model=UserResponse)
def update_current_user(
    request: ProfileUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> User:
    """Update only permitted profile fields."""

    updates = request.model_dump(exclude_unset=True)
    if "display_name" in updates:
        user.display_name = updates["display_name"].strip()
    if "preferred_language" in updates:
        user.preferred_language = updates["preferred_language"]
    if "interface_language" in updates:
        user.interface_language = updates["interface_language"]
    user.updated_at = utc_now()
    db.commit()
    db.refresh(user)
    return user
