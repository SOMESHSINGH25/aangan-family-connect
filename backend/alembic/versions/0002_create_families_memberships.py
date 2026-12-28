"""Create families and family memberships tables.

Revision ID: 0002_create_families_memberships
Revises: 0001_create_users
"""

from alembic import op
import sqlalchemy as sa


revision = "0002_create_families_memberships"
down_revision = "0001_create_users"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "families",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.String(length=2000), nullable=True),
        sa.Column("created_by", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.CheckConstraint("length(trim(name)) > 0", name="ck_families_name_not_empty"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_families_created_by", "families", ["created_by"], unique=False)

    op.create_table(
        "family_memberships",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("family_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False, server_default="member"),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="active"),
        sa.Column("joined_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.CheckConstraint("role IN ('owner', 'admin', 'member')", name="ck_family_memberships_role"),
        sa.CheckConstraint(
            "status IN ('active', 'suspended', 'removed')",
            name="ck_family_memberships_status",
        ),
        sa.ForeignKeyConstraint(["family_id"], ["families.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("family_id", "user_id", name="uq_family_memberships_family_user"),
    )
    op.create_index("ix_family_memberships_family_id", "family_memberships", ["family_id"], unique=False)
    op.create_index("ix_family_memberships_user_id", "family_memberships", ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_family_memberships_user_id", table_name="family_memberships")
    op.drop_index("ix_family_memberships_family_id", table_name="family_memberships")
    op.drop_table("family_memberships")
    op.drop_index("ix_families_created_by", table_name="families")
    op.drop_table("families")
