"""Create family invitations table.

Revision ID: 0003_create_family_invitations
Revises: 0002_create_families_memberships
"""

from alembic import op
import sqlalchemy as sa


revision = "0003_create_family_invitations"
down_revision = "0002_create_families_memberships"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "family_invitations",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("family_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("invited_by", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.CheckConstraint("role IN ('admin', 'member')", name="ck_family_invitations_role"),
        sa.CheckConstraint(
            "status IN ('pending', 'accepted', 'expired', 'revoked')",
            name="ck_family_invitations_status",
        ),
        sa.ForeignKeyConstraint(["family_id"], ["families.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["invited_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash", name="uq_family_invitations_token_hash"),
    )
    op.create_index("ix_family_invitations_family_id", "family_invitations", ["family_id"], unique=False)
    op.create_index("ix_family_invitations_invited_by", "family_invitations", ["invited_by"], unique=False)
    op.create_index("ix_family_invitations_family_status", "family_invitations", ["family_id", "status"], unique=False)
    op.create_index("ix_family_invitations_email", "family_invitations", ["email"], unique=False)
    op.create_index(
        "uq_family_invitations_pending_family_email",
        "family_invitations",
        ["family_id", "email"],
        unique=True,
        sqlite_where=sa.text("status = 'pending'"),
        postgresql_where=sa.text("status = 'pending'"),
    )


def downgrade() -> None:
    op.drop_index("uq_family_invitations_pending_family_email", table_name="family_invitations")
    op.drop_index("ix_family_invitations_email", table_name="family_invitations")
    op.drop_index("ix_family_invitations_family_status", table_name="family_invitations")
    op.drop_index("ix_family_invitations_invited_by", table_name="family_invitations")
    op.drop_index("ix_family_invitations_family_id", table_name="family_invitations")
    op.drop_table("family_invitations")
