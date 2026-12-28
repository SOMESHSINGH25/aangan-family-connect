"""Allow family invitations to be declined.

Revision ID: 0007_add_declined_invitation_status
Revises: 0006_add_interface_language
"""

from alembic import op
import sqlalchemy as sa


revision = "0007_add_declined_invitation_status"
down_revision = "0006_add_interface_language"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("family_invitations") as batch_op:
        batch_op.drop_constraint("ck_family_invitations_status", type_="check")
        batch_op.create_check_constraint(
            "ck_family_invitations_status",
            "status IN ('pending', 'accepted', 'declined', 'expired', 'revoked')",
        )


def downgrade() -> None:
    op.execute(
        sa.text("UPDATE family_invitations SET status = 'revoked' WHERE status = 'declined'")
    )
    with op.batch_alter_table("family_invitations") as batch_op:
        batch_op.drop_constraint("ck_family_invitations_status", type_="check")
        batch_op.create_check_constraint(
            "ck_family_invitations_status",
            "status IN ('pending', 'accepted', 'expired', 'revoked')",
        )
