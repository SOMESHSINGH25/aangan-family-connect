"""Secure family invitation model."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UTCDateTime, utc_now

if TYPE_CHECKING:
    from app.models.family import Family


INVITATION_ROLES = ("admin", "member")
INVITATION_STATUSES = ("pending", "accepted", "declined", "expired", "revoked")


class FamilyInvitation(Base):
    """A single-use invitation to join a family."""

    __tablename__ = "family_invitations"
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_family_invitations_token_hash"),
        CheckConstraint("role IN ('admin', 'member')", name="ck_family_invitations_role"),
        CheckConstraint(
            "status IN ('pending', 'accepted', 'declined', 'expired', 'revoked')",
            name="ck_family_invitations_status",
        ),
        Index("ix_family_invitations_family_status", "family_id", "status"),
        Index("ix_family_invitations_email", "email"),
        Index(
            "uq_family_invitations_pending_family_email",
            "family_id",
            "email",
            unique=True,
            sqlite_where=text("status = 'pending'"),
            postgresql_where=text("status = 'pending'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    family_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("families.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    invited_by: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending", server_default="pending")
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)

    family: Mapped["Family"] = relationship("Family", back_populates="invitations")
