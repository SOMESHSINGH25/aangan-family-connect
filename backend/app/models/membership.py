"""Family membership model."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from app.db.base import Base, UTCDateTime, utc_now

if TYPE_CHECKING:
    from app.models.family import Family
    from app.models.user import User


FAMILY_ROLES = ("owner", "admin", "member")
MEMBERSHIP_STATUSES = ("active", "suspended", "removed")


class FamilyMembership(Base):
    """A user's role and status within one family."""

    __tablename__ = "family_memberships"
    __table_args__ = (
        UniqueConstraint("family_id", "user_id", name="uq_family_memberships_family_user"),
        CheckConstraint("role IN ('owner', 'admin', 'member')", name="ck_family_memberships_role"),
        CheckConstraint(
            "status IN ('active', 'suspended', 'removed')",
            name="ck_family_memberships_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    family_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("families.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="member", server_default="member")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active", server_default="active")
    joined_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now, onupdate=utc_now)

    family: Mapped["Family"] = relationship("Family", back_populates="memberships")
    user: Mapped["User"] = relationship("User", back_populates="family_memberships")

    @validates("role")
    def validate_role(self, _key: str, value: str) -> str:
        if value not in FAMILY_ROLES:
            raise ValueError("family membership role is invalid")
        return value

    @validates("status")
    def validate_status(self, _key: str, value: str) -> str:
        if value not in MEMBERSHIP_STATUSES:
            raise ValueError("family membership status is invalid")
        return value
