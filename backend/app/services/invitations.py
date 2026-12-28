"""Secure family invitation creation, listing, and acceptance services."""

from __future__ import annotations

from datetime import datetime, timedelta
import hashlib
import hmac
from urllib.parse import quote
import secrets
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.base import utc_now
from app.models.family import Family
from app.models.invitation import FamilyInvitation
from app.models.membership import FamilyMembership
from app.models.user import User
from app.schemas.invitation import (
    InvitationAcceptResponse,
    InvitationCreateRequest,
    InvitationCreateResponse,
    InvitationInboxResponse,
    InvitationResponse,
)
from app.services.auth import normalize_email
from app.services.families import FamilyNotFoundError, FamilyPermissionError, member_response


class InvitationError(ValueError):
    """Base class for expected invitation failures."""


class InvitationConflictError(InvitationError):
    """Raised when an invitation or membership conflicts with the request."""


class InvalidInvitationError(InvitationError):
    """Raised when a token is invalid or cannot be used."""


class ExpiredInvitationError(InvalidInvitationError):
    """Raised after an expired invitation has been durably marked expired."""


class InvitationEmailMismatchError(PermissionError):
    """Raised when the authenticated email differs from the invitation email."""


def hash_invitation_token(token: str) -> str:
    """Return the deterministic SHA-256 digest stored for an invitation token."""

    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _invitation_response(invitation: FamilyInvitation) -> InvitationResponse:
    return InvitationResponse(
        id=invitation.id,
        family_id=invitation.family_id,
        email=invitation.email,
        role=invitation.role,
        status=invitation.status,
        expires_at=invitation.expires_at,
        accepted_at=invitation.accepted_at,
        created_at=invitation.created_at,
    )


def _recipient_response(
    invitation: FamilyInvitation, family: Family, inviter: User
) -> InvitationInboxResponse:
    return InvitationInboxResponse(
        **_invitation_response(invitation).model_dump(),
        family_name=family.name,
        invited_by_name=inviter.display_name,
        invited_by_email=inviter.email,
    )


def _lock_active_family(db: Session, family_id: UUID) -> Family:
    """Lock and return an active family before invitation or membership work."""

    family = db.scalar(
        select(Family)
        .where(Family.id == family_id, Family.is_active.is_(True))
        .with_for_update()
    )
    if family is None:
        raise FamilyNotFoundError
    return family


def _lock_active_actor_membership(db: Session, family_id: UUID, actor_id: UUID) -> FamilyMembership:
    """Lock the caller's active membership after the family row is locked."""

    membership = db.scalar(
        select(FamilyMembership)
        .where(
            FamilyMembership.family_id == family_id,
            FamilyMembership.user_id == actor_id,
            FamilyMembership.status == "active",
        )
        .with_for_update()
    )
    if membership is None:
        raise FamilyNotFoundError
    return membership


def _persist_expired_and_raise(db: Session, invitation: FamilyInvitation) -> None:
    """Commit expiration before raising so rejection cannot roll it back."""

    invitation.status = "expired"
    db.commit()
    raise ExpiredInvitationError


def _transition_pending_invitation(
    db: Session,
    invitation: FamilyInvitation,
    *,
    status: str,
    now: datetime,
    accepted_at: datetime | None = None,
) -> None:
    """Atomically claim a pending invitation before creating dependent records."""

    try:
        result = db.execute(
            update(FamilyInvitation)
            .where(
                FamilyInvitation.id == invitation.id,
                FamilyInvitation.status == "pending",
                FamilyInvitation.expires_at > now,
            )
            .values(status=status, accepted_at=accepted_at)
            .execution_options(synchronize_session=False)
        )
    except OperationalError as exc:
        error_code = getattr(exc.orig, "sqlite_errorcode", None)
        if error_code is not None and error_code & 0xFF in {5, 6}:
            db.rollback()
            raise InvitationConflictError("The invitation is no longer pending.") from exc
        raise

    if result.rowcount != 1:
        raise InvitationConflictError("The invitation is no longer pending.")

    invitation.status = status
    invitation.accepted_at = accepted_at


def create_invitation(
    db: Session,
    actor_id: UUID,
    family_id: UUID,
    request: InvitationCreateRequest,
) -> InvitationCreateResponse:
    """Create a single-use invitation with only its raw token in this response."""

    _lock_active_family(db, family_id)
    pending = db.scalar(
        select(FamilyInvitation)
        .where(
            FamilyInvitation.family_id == family_id,
            FamilyInvitation.email == normalize_email(str(request.email)),
            FamilyInvitation.status == "pending",
        )
        .with_for_update()
    )
    actor_membership = _lock_active_actor_membership(db, family_id, actor_id)
    if actor_membership.role not in {"owner", "admin"}:
        raise FamilyPermissionError
    if actor_membership.role == "admin" and request.role == "admin":
        raise FamilyPermissionError

    email = normalize_email(str(request.email))
    recipient = db.scalar(select(User).where(User.email == email))
    if recipient is not None:
        existing_membership = db.scalar(
            select(FamilyMembership).where(
                FamilyMembership.family_id == family_id,
                FamilyMembership.user_id == recipient.id,
            ).with_for_update()
        )
        if existing_membership is not None:
            raise InvitationConflictError("The recipient already has a membership in this family.")

    now = utc_now()
    try:
        if pending is not None:
            if pending.expires_at <= now:
                pending.status = "expired"
                db.flush()
            else:
                raise InvitationConflictError("A pending invitation already exists for this email.")

        raw_token = secrets.token_urlsafe(32)
        invitation = FamilyInvitation(
            family_id=family_id,
            invited_by=actor_id,
            email=email,
            token_hash=hash_invitation_token(raw_token),
            role=request.role,
            status="pending",
            expires_at=now + timedelta(days=get_settings().invitation_expiration_days),
        )
        db.add(invitation)
        db.commit()
        db.refresh(invitation)
    except IntegrityError as exc:
        db.rollback()
        raise InvitationConflictError("A pending invitation already exists for this email.") from exc
    except Exception:
        db.rollback()
        raise

    invitation_link = (
        f"{get_settings().frontend_base_url}/invitations/accept?token={quote(raw_token, safe='')}"
    )
    return InvitationCreateResponse(
        **_invitation_response(invitation).model_dump(),
        token=raw_token,
        invitation_link=invitation_link,
    )


def list_invitations(
    db: Session, actor_id: UUID, family_id: UUID, *, limit: int = 50
) -> list[InvitationResponse]:
    """List family invitations for an owner/admin and persist newly expired states."""

    _family = _lock_active_family(db, family_id)
    statement = (
        select(FamilyInvitation)
        .where(FamilyInvitation.family_id == family_id)
        .order_by(FamilyInvitation.created_at.desc(), FamilyInvitation.id.desc())
        .limit(limit)
        .with_for_update()
    )
    invitations = list(db.scalars(statement).all())
    actor_membership = _lock_active_actor_membership(db, family_id, actor_id)
    if actor_membership.role not in {"owner", "admin"}:
        raise FamilyPermissionError

    now = utc_now()
    changed = False
    for invitation in invitations:
        if invitation.status == "pending" and invitation.expires_at <= now:
            invitation.status = "expired"
            changed = True
    if changed:
        db.commit()
    return [_invitation_response(invitation) for invitation in invitations]


def list_recipient_invitations(
    db: Session, user: User, *, limit: int = 50
) -> list[InvitationInboxResponse]:
    """List invitation history addressed to the authenticated user's email."""

    statement = (
        select(FamilyInvitation, Family, User)
        .join(Family, Family.id == FamilyInvitation.family_id)
        .join(User, User.id == FamilyInvitation.invited_by)
        .where(FamilyInvitation.email == normalize_email(user.email))
        .order_by(FamilyInvitation.created_at.desc(), FamilyInvitation.id.desc())
        .limit(limit)
        .with_for_update()
    )
    rows = list(db.execute(statement).all())
    now = utc_now()
    changed = False
    for invitation, _family, _inviter in rows:
        if invitation.status == "pending" and invitation.expires_at <= now:
            invitation.status = "expired"
            changed = True
    if changed:
        db.commit()
    return [
        _recipient_response(invitation, family, inviter)
        for invitation, family, inviter in rows
    ]


def accept_invitation(db: Session, user: User, token: str) -> InvitationAcceptResponse:
    """Accept a valid invitation and create its membership atomically."""

    token_hash = hash_invitation_token(token)
    try:
        initial_invitation = db.scalar(
            select(FamilyInvitation).where(FamilyInvitation.token_hash == token_hash)
        )
        if initial_invitation is None:
            raise InvalidInvitationError

        initial_family_id = initial_invitation.family_id
        try:
            family = _lock_active_family(db, initial_family_id)
        except FamilyNotFoundError as exc:
            raise InvalidInvitationError from exc
        invitation = db.scalar(
            select(FamilyInvitation)
            .where(FamilyInvitation.token_hash == token_hash)
            .with_for_update()
        )
        if (
            invitation is None
            or invitation.family_id != initial_family_id
            or invitation.family_id != family.id
            or not hmac.compare_digest(invitation.token_hash, token_hash)
        ):
            raise InvalidInvitationError
        if invitation.status != "pending":
            raise InvalidInvitationError

        now = utc_now()
        if invitation.expires_at <= now:
            _persist_expired_and_raise(db, invitation)
        if normalize_email(user.email) != invitation.email:
            raise InvitationEmailMismatchError

        existing_membership = db.scalar(
            select(FamilyMembership)
            .where(
                FamilyMembership.family_id == invitation.family_id,
                FamilyMembership.user_id == user.id,
            )
            .with_for_update()
        )
        if existing_membership is not None:
            raise InvitationConflictError("An existing membership prevents invitation acceptance.")

        now = utc_now()
        if invitation.expires_at <= now:
            _persist_expired_and_raise(db, invitation)

        _transition_pending_invitation(
            db,
            invitation,
            status="accepted",
            now=now,
            accepted_at=now,
        )
        membership = FamilyMembership(
            family_id=invitation.family_id,
            user_id=user.id,
            role=invitation.role,
            status="active",
        )
        db.add(membership)
        db.commit()
        db.refresh(membership)
    except ExpiredInvitationError:
        raise
    except IntegrityError as exc:
        db.rollback()
        raise InvitationConflictError("The invitation could not be accepted.") from exc
    except Exception:
        db.rollback()
        raise

    member = member_response(membership, user)
    return InvitationAcceptResponse(
        family_id=family.id,
        family_name=family.name,
        membership=member,
    )


def accept_invitation_by_id(
    db: Session, user: User, invitation_id: UUID
) -> InvitationAcceptResponse:
    """Accept an inbox invitation by ID without exposing its stored token hash."""

    try:
        initial_invitation = db.get(FamilyInvitation, invitation_id)
        if (
            initial_invitation is None
            or normalize_email(user.email) != initial_invitation.email
        ):
            raise InvalidInvitationError

        initial_family_id = initial_invitation.family_id
        try:
            family = _lock_active_family(db, initial_family_id)
        except FamilyNotFoundError as exc:
            raise InvalidInvitationError from exc

        invitation = db.scalar(
            select(FamilyInvitation)
            .where(FamilyInvitation.id == invitation_id)
            .with_for_update()
        )
        if (
            invitation is None
            or invitation.family_id != initial_family_id
            or invitation.family_id != family.id
            or normalize_email(user.email) != invitation.email
        ):
            raise InvalidInvitationError
        if invitation.status != "pending":
            raise InvitationConflictError("The invitation is no longer pending.")

        now = utc_now()
        if invitation.expires_at <= now:
            _persist_expired_and_raise(db, invitation)

        existing_membership = db.scalar(
            select(FamilyMembership)
            .where(
                FamilyMembership.family_id == invitation.family_id,
                FamilyMembership.user_id == user.id,
            )
            .with_for_update()
        )
        if existing_membership is not None:
            raise InvitationConflictError("An existing membership prevents invitation acceptance.")

        _transition_pending_invitation(
            db,
            invitation,
            status="accepted",
            now=now,
            accepted_at=now,
        )
        membership = FamilyMembership(
            family_id=invitation.family_id,
            user_id=user.id,
            role=invitation.role,
            status="active",
        )
        db.add(membership)
        db.commit()
        db.refresh(membership)
    except ExpiredInvitationError:
        raise
    except IntegrityError as exc:
        db.rollback()
        raise InvitationConflictError("The invitation could not be accepted.") from exc
    except Exception:
        db.rollback()
        raise

    member = member_response(membership, user)
    return InvitationAcceptResponse(
        family_id=family.id,
        family_name=family.name,
        membership=member,
    )


def decline_invitation_by_id(
    db: Session, user: User, invitation_id: UUID
) -> InvitationInboxResponse:
    """Decline a pending invitation for its authenticated recipient only."""

    try:
        initial_invitation = db.get(FamilyInvitation, invitation_id)
        if (
            initial_invitation is None
            or normalize_email(user.email) != initial_invitation.email
        ):
            raise InvalidInvitationError

        initial_family_id = initial_invitation.family_id
        family = db.scalar(
            select(Family)
            .where(Family.id == initial_family_id)
            .with_for_update()
        )
        if family is None:
            raise InvalidInvitationError

        invitation = db.scalar(
            select(FamilyInvitation)
            .where(FamilyInvitation.id == invitation_id)
            .with_for_update()
        )
        if (
            invitation is None
            or invitation.family_id != initial_family_id
            or normalize_email(user.email) != invitation.email
        ):
            raise InvalidInvitationError
        if invitation.status != "pending":
            raise InvitationConflictError("The invitation is no longer pending.")
        if invitation.expires_at <= utc_now():
            _persist_expired_and_raise(db, invitation)

        _transition_pending_invitation(
            db,
            invitation,
            status="declined",
            now=utc_now(),
        )
        db.commit()
        db.refresh(invitation)
    except ExpiredInvitationError:
        raise
    except Exception:
        db.rollback()
        raise

    inviter = db.get(User, invitation.invited_by)
    if inviter is None:
        raise InvalidInvitationError
    return _recipient_response(invitation, family, inviter)
