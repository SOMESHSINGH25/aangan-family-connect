"""Family creation and membership-scoped family queries."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.models.conversation import Conversation
from app.models.family import Family
from app.models.membership import FamilyMembership
from app.models.user import User
from app.schemas.family import (
    FamilyCreateRequest,
    FamilyMemberResponse,
    FamilyResponse,
    FamilyUpdateRequest,
    MemberRoleUpdateRequest,
)


class FamilyNotFoundError(LookupError):
    """Raised when a family is missing or inaccessible to the caller."""


class FamilyPermissionError(PermissionError):
    """Raised when the caller lacks permission for an accessible family."""


def _to_response(family: Family, role: str) -> FamilyResponse:
    """Build a family response with the caller's membership role."""

    return FamilyResponse(
        id=family.id,
        name=family.name,
        description=family.description,
        created_by=family.created_by,
        is_active=family.is_active,
        created_at=family.created_at,
        updated_at=family.updated_at,
        current_user_role=role,
    )


def create_family(db: Session, user: User, request: FamilyCreateRequest) -> FamilyResponse:
    """Create a family and its active owner membership atomically."""

    try:
        family = Family(
            name=request.name,
            description=request.description,
            created_by=user.id,
        )
        db.add(family)
        db.flush()

        db.add(
            FamilyMembership(
                family_id=family.id,
                user_id=user.id,
                role="owner",
                status="active",
            )
        )
        db.add(
            Conversation(
                family_id=family.id,
                kind="family",
                created_by=user.id,
            )
        )
        db.commit()
        db.refresh(family)
    except Exception:
        db.rollback()
        raise

    return _to_response(family, "owner")


def update_family(
    db: Session, actor_id: UUID, family_id: UUID, request: FamilyUpdateRequest
) -> FamilyResponse:
    """Rename an active family when requested by its active owner."""

    family, actor_membership = get_active_family_membership(db, actor_id, family_id, lock=True)
    if actor_membership.role != "owner":
        raise FamilyPermissionError

    try:
        family.name = request.name
        db.commit()
        db.refresh(family)
    except Exception:
        db.rollback()
        raise

    return _to_response(family, actor_membership.role)


def list_user_families(db: Session, user_id: UUID) -> list[FamilyResponse]:
    """Return active families for which the user has an active membership."""

    statement = (
        select(Family, FamilyMembership.role)
        .join(
            FamilyMembership,
            and_(
                FamilyMembership.family_id == Family.id,
                FamilyMembership.user_id == user_id,
                FamilyMembership.status == "active",
            ),
        )
        .where(Family.is_active.is_(True))
        .order_by(Family.created_at.desc(), Family.id.desc())
    )
    rows = db.execute(statement).all()
    return [_to_response(family, role) for family, role in rows]


def get_user_family(db: Session, user_id: UUID, family_id: UUID) -> FamilyResponse | None:
    """Return one accessible active family, or ``None`` for all inaccessible cases."""

    statement = (
        select(Family, FamilyMembership.role)
        .join(
            FamilyMembership,
            and_(
                FamilyMembership.family_id == Family.id,
                FamilyMembership.user_id == user_id,
                FamilyMembership.status == "active",
            ),
        )
        .where(Family.id == family_id, Family.is_active.is_(True))
    )
    row = db.execute(statement).one_or_none()
    if row is None:
        return None
    family, role = row
    return _to_response(family, role)


def get_active_family_membership(
    db: Session, user_id: UUID, family_id: UUID, *, lock: bool = False
) -> tuple[Family, FamilyMembership]:
    """Load an active family and caller membership, optionally locking rows."""

    statement = (
        select(Family, FamilyMembership)
        .join(
            FamilyMembership,
            and_(
                FamilyMembership.family_id == Family.id,
                FamilyMembership.user_id == user_id,
                FamilyMembership.status == "active",
            ),
        )
        .where(Family.id == family_id, Family.is_active.is_(True))
    )
    if lock:
        statement = statement.with_for_update()
    row = db.execute(statement).one_or_none()
    if row is None:
        raise FamilyNotFoundError
    return row


def member_response(membership: FamilyMembership, user: User) -> FamilyMemberResponse:
    """Build a response for an active family membership."""

    return FamilyMemberResponse(
        membership_id=membership.id,
        user_id=user.id,
        display_name=user.display_name,
        email=user.email,
        preferred_language=user.preferred_language,
        role=membership.role,
        status="active",
        joined_at=membership.joined_at,
    )


def _ensure_active_owner(db: Session, family_id: UUID) -> None:
    """Verify and lock an active owner before changing another membership."""

    statement = (
        select(FamilyMembership.id)
        .where(
            FamilyMembership.family_id == family_id,
            FamilyMembership.role == "owner",
            FamilyMembership.status == "active",
        )
        .with_for_update()
    )
    if db.scalar(statement) is None:
        raise FamilyPermissionError


def list_family_members(db: Session, user_id: UUID, family_id: UUID) -> list[FamilyMemberResponse]:
    """List active members after verifying the caller has active family access."""

    get_active_family_membership(db, user_id, family_id)
    statement = (
        select(FamilyMembership, User)
        .join(User, User.id == FamilyMembership.user_id)
        .where(FamilyMembership.family_id == family_id, FamilyMembership.status == "active")
        .order_by(User.display_name.asc(), User.id.asc())
    )
    rows = db.execute(statement).all()
    return [member_response(membership, user) for membership, user in rows]


def update_member_role(
    db: Session, actor_id: UUID, family_id: UUID, target_user_id: UUID, request: MemberRoleUpdateRequest
) -> FamilyMemberResponse:
    """Update a non-owner member role under owner-only authorization."""

    _family, actor_membership = get_active_family_membership(db, actor_id, family_id, lock=True)
    if actor_membership.role != "owner":
        raise FamilyPermissionError
    if target_user_id == actor_id:
        raise FamilyPermissionError

    try:
        _ensure_active_owner(db, family_id)
        target_statement = (
            select(FamilyMembership)
            .where(
                FamilyMembership.family_id == family_id,
                FamilyMembership.user_id == target_user_id,
                FamilyMembership.status == "active",
            )
            .with_for_update()
        )
        target_membership = db.execute(target_statement).scalar_one_or_none()
        if target_membership is None:
            raise FamilyNotFoundError
        if target_membership.role == "owner":
            raise FamilyPermissionError

        target_membership.role = request.role
        db.commit()
        db.refresh(target_membership)
    except Exception:
        db.rollback()
        raise

    target_user = db.get(User, target_user_id)
    if target_user is None:
        raise FamilyNotFoundError
    return member_response(target_membership, target_user)


def remove_family_member(db: Session, actor_id: UUID, family_id: UUID, target_user_id: UUID) -> None:
    """Mark an authorized active member as removed without deleting history."""

    _family, actor_membership = get_active_family_membership(db, actor_id, family_id, lock=True)
    if target_user_id == actor_id:
        raise FamilyPermissionError
    if actor_membership.role not in {"owner", "admin"}:
        raise FamilyPermissionError

    try:
        _ensure_active_owner(db, family_id)
        target_statement = (
            select(FamilyMembership)
            .where(
                FamilyMembership.family_id == family_id,
                FamilyMembership.user_id == target_user_id,
                FamilyMembership.status == "active",
            )
            .with_for_update()
        )
        target_membership = db.execute(target_statement).scalar_one_or_none()
        if target_membership is None:
            raise FamilyNotFoundError
        if target_membership.role == "owner":
            raise FamilyPermissionError
        if actor_membership.role == "admin" and target_membership.role != "member":
            raise FamilyPermissionError

        target_membership.status = "removed"
        db.commit()
    except Exception:
        db.rollback()
        raise
