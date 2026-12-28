"""Track translated-audio synthesis independently from text translation.

Revision ID: 0005_voice_translation_audio_state
Revises: 0004_create_voice_messages
"""

from alembic import op
import sqlalchemy as sa


revision = "0005_voice_translation_audio_state"
down_revision = "0004_create_voice_messages"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "voice_message_translations",
        sa.Column(
            "translated_audio_status",
            sa.String(length=20),
            nullable=False,
            server_default="pending",
        ),
    )
    op.add_column(
        "voice_message_translations",
        sa.Column("translated_audio_error", sa.Text(), nullable=True),
    )
    with op.batch_alter_table("voice_message_translations") as batch_op:
        batch_op.create_check_constraint(
            "ck_voice_message_translations_audio_status",
            "translated_audio_status IN ('pending', 'processing', 'completed', 'failed')",
        )
        batch_op.create_check_constraint(
            "ck_voice_message_translations_audio_completed_metadata",
            "translated_audio_status != 'completed' OR "
            "(translated_audio_path IS NOT NULL AND translated_audio_mime_type = 'audio/wav')",
        )


def downgrade() -> None:
    with op.batch_alter_table("voice_message_translations") as batch_op:
        batch_op.drop_constraint(
            "ck_voice_message_translations_audio_completed_metadata",
            type_="check",
        )
        batch_op.drop_constraint("ck_voice_message_translations_audio_status", type_="check")
        batch_op.drop_column("translated_audio_error")
        batch_op.drop_column("translated_audio_status")
