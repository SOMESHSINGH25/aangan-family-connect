"""User registration and login services."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import create_access_token, hash_password, verify_password
from app.db.base import utc_now
from app.models.user import User
from app.schemas.auth import RegisterRequest


class DuplicateEmailError(ValueError):
    """Raised when an account already exists for a normalized email."""


class InvalidCredentialsError(ValueError):
    """Raised for all invalid login conditions."""


def normalize_email(email: str) -> str:
    """Normalize an email consistently before persistence or lookup."""

    return email.strip().lower()


def register_user(db: Session, request: RegisterRequest) -> User:
    """Create and persist a user with an Argon2id password hash."""

    email = normalize_email(str(request.email))
    if db.scalar(select(User).where(User.email == email)) is not None:
        raise DuplicateEmailError
    user = User(
        email=email,
        display_name=request.display_name,
        password_hash=hash_password(request.password.get_secret_value()),
        preferred_language=request.preferred_language,
        interface_language=request.interface_language,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise DuplicateEmailError from exc
    db.refresh(user)
    return user


def authenticate_user(db: Session, email: str, password: str) -> User:
    """Authenticate a user, using one generic failure for all invalid cases."""

    user = db.scalar(select(User).where(User.email == normalize_email(email)))
    if user is None or not user.is_active or not verify_password(password, user.password_hash):
        raise InvalidCredentialsError
    user.last_login_at = utc_now()
    db.commit()
    db.refresh(user)
    return user


def issue_access_token(user: User) -> str:
    """Issue an access token for a persisted user."""

    return create_access_token(user.id)
