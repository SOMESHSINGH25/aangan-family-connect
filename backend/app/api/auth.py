"""Authentication routes."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.core.security import SecurityConfigurationError, validate_auth_configuration
from app.db.session import get_db
from app.models.user import User
from app.schemas.auth import AuthResponse, LoginRequest, RegisterRequest
from app.schemas.user import UserResponse
from app.services.auth import (
    DuplicateEmailError,
    InvalidCredentialsError,
    authenticate_user,
    issue_access_token,
    register_user,
)


router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(request: RegisterRequest, db: Session = Depends(get_db)) -> AuthResponse:
    """Register a new individual user account."""

    try:
        validate_auth_configuration()
        user = register_user(db, request)
        token = issue_access_token(user)
    except DuplicateEmailError as exc:
        raise HTTPException(status_code=409, detail="An account with this email already exists.") from exc
    except SecurityConfigurationError as exc:
        raise HTTPException(status_code=503, detail="Authentication is not configured.") from exc
    return AuthResponse(user=UserResponse.model_validate(user), access_token=token)


@router.post("/login", response_model=AuthResponse)
def login(request: LoginRequest, db: Session = Depends(get_db)) -> AuthResponse:
    """Authenticate a user and issue a short-lived access token."""

    try:
        validate_auth_configuration()
        user = authenticate_user(db, str(request.email), request.password.get_secret_value())
        token = issue_access_token(user)
    except InvalidCredentialsError as exc:
        raise HTTPException(status_code=401, detail="Invalid email or password.", headers={"WWW-Authenticate": "Bearer"}) from exc
    except SecurityConfigurationError as exc:
        raise HTTPException(status_code=503, detail="Authentication is not configured.") from exc
    return AuthResponse(user=UserResponse.model_validate(user), access_token=token)


@router.get("/me", response_model=UserResponse)
def current_user(user: User = Depends(get_current_user)) -> User:
    """Return the authenticated user's profile."""

    return user
