"""Invitation acceptance routes."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.invitation import (
    InvitationAcceptRequest,
    InvitationAcceptResponse,
    InvitationInboxResponse,
)
from app.services.invitations import (
    ExpiredInvitationError,
    InvitationConflictError,
    InvitationEmailMismatchError,
    InvalidInvitationError,
    accept_invitation,
    accept_invitation_by_id,
    decline_invitation_by_id,
    list_recipient_invitations,
)


router = APIRouter(prefix="/invitations", tags=["invitations"])


@router.get("", response_model=list[InvitationInboxResponse])
def inbox(
    limit: int = Query(default=50, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[InvitationInboxResponse]:
    """List invitation history addressed to the authenticated user's email."""

    return list_recipient_invitations(db, user, limit=limit)


@router.post("/accept", response_model=InvitationAcceptResponse)
def accept(
    request: InvitationAcceptRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> InvitationAcceptResponse:
    """Accept an invitation for the authenticated user's normalized email."""

    try:
        return accept_invitation(db, user, request.token)
    except InvalidInvitationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invitation is invalid or no longer usable.",
        ) from exc
    except InvitationEmailMismatchError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invitation email does not match the authenticated user.",
        ) from exc
    except InvitationConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/{invitation_id}/accept", response_model=InvitationAcceptResponse)
def accept_from_inbox(
    invitation_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> InvitationAcceptResponse:
    """Accept an invitation addressed to the authenticated user's email."""

    try:
        return accept_invitation_by_id(db, user, invitation_id)
    except ExpiredInvitationError as exc:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="Invitation has expired.",
        ) from exc
    except InvalidInvitationError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invitation not found.",
        ) from exc
    except InvitationConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/{invitation_id}/decline", response_model=InvitationInboxResponse)
def decline_from_inbox(
    invitation_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> InvitationInboxResponse:
    """Decline a pending invitation addressed to the authenticated user."""

    try:
        return decline_invitation_by_id(db, user, invitation_id)
    except ExpiredInvitationError as exc:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="Invitation has expired.",
        ) from exc
    except InvalidInvitationError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invitation not found.",
        ) from exc
    except InvitationConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
