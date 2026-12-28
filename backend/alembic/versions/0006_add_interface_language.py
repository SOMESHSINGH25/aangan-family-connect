"""Store the user's separate interface language preference.

Revision ID: 0006_add_interface_language
Revises: 0005_voice_translation_audio_state
"""

from alembic import op
import sqlalchemy as sa


revision = "0006_add_interface_language"
down_revision = "0005_voice_translation_audio_state"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("interface_language", sa.String(length=10), nullable=False, server_default="en-IN"),
    )


def downgrade() -> None:
    op.drop_column("users", "interface_language")
