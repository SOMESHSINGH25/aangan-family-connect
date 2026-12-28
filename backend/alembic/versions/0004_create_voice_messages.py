"""Create voice messages and recipient-specific translations.

Revision ID: 0004_create_voice_messages
Revises: 0003_create_family_invitations
"""

from alembic import op
import sqlalchemy as sa


revision = "0004_create_voice_messages"
down_revision = "0003_create_family_invitations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "voice_messages",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("family_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("sender_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("original_language", sa.String(length=10), nullable=False),
        sa.Column("original_audio_path", sa.String(length=1024), nullable=False),
        sa.Column("original_audio_mime_type", sa.String(length=100), nullable=False),
        sa.Column("original_audio_size", sa.Integer(), nullable=False),
        sa.Column("original_audio_duration", sa.Float(), nullable=True),
        sa.Column("transcript", sa.Text(), nullable=True),
        sa.Column("processing_status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("processing_error", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("length(trim(original_language)) > 0", name="ck_voice_messages_language"),
        sa.CheckConstraint("length(trim(original_audio_path)) > 0", name="ck_voice_messages_audio_path"),
        sa.CheckConstraint(
            "length(trim(original_audio_mime_type)) > 0", name="ck_voice_messages_audio_mime"
        ),
        sa.CheckConstraint("original_audio_size > 0", name="ck_voice_messages_audio_size"),
        sa.CheckConstraint(
            "original_audio_duration IS NULL OR original_audio_duration > 0",
            name="ck_voice_messages_audio_duration",
        ),
        sa.CheckConstraint(
            "processing_status IN ('pending', 'processing', 'completed', 'failed')",
            name="ck_voice_messages_processing_status",
        ),
        sa.ForeignKeyConstraint(["family_id"], ["families.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["sender_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_voice_messages_family_created_at",
        "voice_messages",
        ["family_id", "created_at"],
        unique=False,
    )
    op.create_index("ix_voice_messages_sender_id", "voice_messages", ["sender_id"], unique=False)

    op.create_table(
        "voice_message_translations",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("voice_message_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("recipient_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("target_language", sa.String(length=10), nullable=False),
        sa.Column("translated_text", sa.Text(), nullable=True),
        sa.Column("translated_audio_path", sa.String(length=1024), nullable=True),
        sa.Column("translated_audio_mime_type", sa.String(length=100), nullable=True),
        sa.Column("processing_status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("processing_error", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "length(trim(target_language)) > 0", name="ck_voice_message_translations_language"
        ),
        sa.CheckConstraint(
            "processing_status IN ('pending', 'processing', 'completed', 'failed')",
            name="ck_voice_message_translations_processing_status",
        ),
        sa.CheckConstraint(
            "(translated_audio_path IS NULL AND translated_audio_mime_type IS NULL) OR "
            "(translated_audio_path IS NOT NULL AND translated_audio_mime_type IS NOT NULL)",
            name="ck_voice_message_translations_audio_metadata_pair",
        ),
        sa.CheckConstraint(
            "translated_audio_path IS NULL OR length(trim(translated_audio_path)) > 0",
            name="ck_voice_message_translations_audio_path",
        ),
        sa.CheckConstraint(
            "translated_audio_mime_type IS NULL OR length(trim(translated_audio_mime_type)) > 0",
            name="ck_voice_message_translations_audio_mime",
        ),
        sa.ForeignKeyConstraint(["voice_message_id"], ["voice_messages.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["recipient_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "voice_message_id",
            "recipient_id",
            "target_language",
            name="uq_voice_message_translations_message_recipient_language",
        ),
    )
    op.create_index(
        "ix_voice_message_translations_recipient_message",
        "voice_message_translations",
        ["recipient_id", "voice_message_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_voice_message_translations_recipient_message",
        table_name="voice_message_translations",
    )
    op.drop_table("voice_message_translations")
    op.drop_index("ix_voice_messages_sender_id", table_name="voice_messages")
    op.drop_index("ix_voice_messages_family_created_at", table_name="voice_messages")
    op.drop_table("voice_messages")
