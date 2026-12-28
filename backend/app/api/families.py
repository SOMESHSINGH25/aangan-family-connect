"""Family creation and membership-scoped family routes."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.family import (
    FamilyCreateRequest,
    FamilyMemberResponse,
    FamilyResponse,
    FamilyUpdateRequest,
    MemberRoleUpdateRequest,
)
from app.schemas.invitation import InvitationCreateRequest, InvitationCreateResponse, InvitationResponse
from app.services.families import (
    FamilyNotFoundError,
    FamilyPermissionError,
    create_family,
    get_user_family,
    list_family_members,
    list_user_families,
    remove_family_member,
    update_family,
    update_member_role,
)
from app.services.invitations import (
    InvitationConflictError,
    create_invitation,
    list_invitations,
)


router = APIRouter(prefix="/families", tags=["families"])


@router.post("", response_model=FamilyResponse, status_code=status.HTTP_201_CREATED)
def create(
    request: FamilyCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FamilyResponse:
    """Create a family and make the authenticated user its active owner."""

    return create_family(db, user, request)


@router.get("", response_model=list[FamilyResponse])
def list_families(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[FamilyResponse]:
    """List active families available through the authenticated user's memberships."""

    return list_user_families(db, user.id)


@router.get("/{family_id}", response_model=FamilyResponse)
def get_family(
    family_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FamilyResponse:
    """Return an active family only when the user has active membership access."""

    family = get_user_family(db, user.id, family_id)
    if family is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Family not found.")
    return family


@router.patch("/{family_id}", response_model=FamilyResponse)
def rename_family(
    family_id: UUID,
    request: FamilyUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FamilyResponse:
    """Rename an active family using owner-only authorization."""

    try:
        return update_family(db, user.id, family_id, request)
    except FamilyNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Family not found.") from exc
    except FamilyPermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient family permissions.") from exc


@router.get("/{family_id}/members", response_model=list[FamilyMemberResponse])
def list_members(
    family_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[FamilyMemberResponse]:
    """List active members for an accessible active family."""

    try:
        return list_family_members(db, user.id, family_id)
    except FamilyNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Family not found.") from exc


@router.patch("/{family_id}/members/{user_id}", response_model=FamilyMemberResponse)
def update_member(
    family_id: UUID,
    user_id: UUID,
    request: MemberRoleUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FamilyMemberResponse:
    """Update a member role using owner-only authorization."""

    try:
        return update_member_role(db, user.id, family_id, user_id, request)
    except FamilyNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Family or member not found.") from exc
    except FamilyPermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient family permissions.") from exc


@router.delete("/{family_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(
    family_id: UUID,
    user_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """Mark an authorized active member as removed."""

    try:
        remove_family_member(db, user.id, family_id, user_id)
    except FamilyNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Family or member not found.") from exc
    except FamilyPermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient family permissions.") from exc


@router.post("/{family_id}/invitations", response_model=InvitationCreateResponse, status_code=status.HTTP_201_CREATED)
def create_family_invitation(
    family_id: UUID,
    request: InvitationCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> InvitationCreateResponse:
    """Create an invitation under owner/admin family permissions."""

    try:
        return create_invitation(db, user.id, family_id, request)
    except FamilyNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Family not found.") from exc
    except FamilyPermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient family permissions.") from exc
    except InvitationConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.get("/{family_id}/invitations", response_model=list[InvitationResponse])
def list_family_invitations(
    family_id: UUID,
    limit: int = Query(default=50, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[InvitationResponse]:
    """List invitations for an active family owner or admin."""

    try:
        return list_invitations(db, user.id, family_id, limit=limit)
    except FamilyNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Family not found.") from exc
    except FamilyPermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient family permissions.") from exc
