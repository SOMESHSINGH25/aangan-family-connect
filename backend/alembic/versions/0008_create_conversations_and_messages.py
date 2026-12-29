"""Create persistent family and personal conversations."""

from __future__ import annotations

import uuid

from alembic import op
import sqlalchemy as sa


revision = "0008_create_conversations_and_messages"
down_revision = "0007_add_declined_invitation_status"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "conversations",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("family_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("created_by", sa.Uuid(as_uuid=True), nullable=False),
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
        sa.Column("direct_key", sa.String(length=73), nullable=True),
        sa.CheckConstraint("kind IN ('family', 'direct')", name="ck_conversations_kind"),
        sa.CheckConstraint(
            "(kind = 'family' AND direct_key IS NULL) OR "
            "(kind = 'direct' AND direct_key IS NOT NULL AND length(trim(direct_key)) > 0)",
            name="ck_conversations_direct_key",
        ),
        sa.ForeignKeyConstraint(["family_id"], ["families.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("family_id", "direct_key", name="uq_conversations_family_direct_key"),
    )
    op.create_index("ix_conversations_family_id", "conversations", ["family_id"], unique=False)
    op.create_index("ix_conversations_created_by", "conversations", ["created_by"], unique=False)
    op.create_index(
        "ix_conversations_family_kind", "conversations", ["family_id", "kind"], unique=False
    )
    op.create_index(
        "uq_conversations_family_chat",
        "conversations",
        ["family_id"],
        unique=True,
        sqlite_where=sa.text("kind = 'family'"),
        postgresql_where=sa.text("kind = 'family'"),
    )

    op.create_table(
        "conversation_participants",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("conversation_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column(
            "joined_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "conversation_id", "user_id", name="uq_conversation_participants_conversation_user"
        ),
    )
    op.create_index(
        "ix_conversation_participants_conversation_id",
        "conversation_participants",
        ["conversation_id"],
        unique=False,
    )
    op.create_index(
        "ix_conversation_participants_user_id",
        "conversation_participants",
        ["user_id"],
        unique=False,
    )

    op.create_table(
        "conversation_messages",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("conversation_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("sender_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.CheckConstraint("kind IN ('text', 'voice')", name="ck_conversation_messages_kind"),
        sa.CheckConstraint(
            "kind = 'voice' OR (body IS NOT NULL AND length(trim(body)) > 0)",
            name="ck_conversation_messages_text_body",
        ),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["sender_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_conversation_messages_conversation_id",
        "conversation_messages",
        ["conversation_id"],
        unique=False,
    )
    op.create_index(
        "ix_conversation_messages_sender_id",
        "conversation_messages",
        ["sender_id"],
        unique=False,
    )
    op.create_index(
        "ix_conversation_messages_conversation_created_at",
        "conversation_messages",
        ["conversation_id", "created_at"],
        unique=False,
    )

    connection = op.get_bind()
    if connection.dialect.name == "sqlite":
        with op.batch_alter_table("voice_messages", recreate="always") as batch_op:
            batch_op.add_column(
                sa.Column("conversation_message_id", sa.Uuid(as_uuid=True), nullable=True)
            )
            batch_op.create_foreign_key(
                "fk_voice_messages_conversation_message",
                "conversation_messages",
                ["conversation_message_id"],
                ["id"],
                ondelete="RESTRICT",
            )
            batch_op.create_index(
                "uq_voice_messages_conversation_message",
                ["conversation_message_id"],
                unique=True,
            )
    else:
        op.add_column(
            "voice_messages",
            sa.Column("conversation_message_id", sa.Uuid(as_uuid=True), nullable=True),
        )
        op.create_foreign_key(
            "fk_voice_messages_conversation_message",
            "voice_messages",
            "conversation_messages",
            ["conversation_message_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        op.create_index(
            "uq_voice_messages_conversation_message",
            "voice_messages",
            ["conversation_message_id"],
            unique=True,
        )

    families = sa.table(
        "families",
        sa.column("id", sa.Uuid(as_uuid=True)),
        sa.column("created_by", sa.Uuid(as_uuid=True)),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    conversations = sa.table(
        "conversations",
        sa.column("id", sa.Uuid(as_uuid=True)),
        sa.column("family_id", sa.Uuid(as_uuid=True)),
        sa.column("kind", sa.String(length=20)),
        sa.column("created_by", sa.Uuid(as_uuid=True)),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
        sa.column("direct_key", sa.String(length=73)),
    )
    family_conversation_ids: dict[uuid.UUID, uuid.UUID] = {}
    family_rows = connection.execute(
        sa.select(
            families.c.id,
            families.c.created_by,
            families.c.created_at,
            families.c.updated_at,
        )
    ).mappings()
    for family in family_rows:
        conversation_id = uuid.uuid4()
        family_conversation_ids[family["id"]] = conversation_id
        connection.execute(
            conversations.insert().values(
                id=conversation_id,
                family_id=family["id"],
                kind="family",
                created_by=family["created_by"],
                created_at=family["created_at"],
                updated_at=family["updated_at"],
                direct_key=None,
            )
        )

    voice_messages = sa.table(
        "voice_messages",
        sa.column("id", sa.Uuid(as_uuid=True)),
        sa.column("family_id", sa.Uuid(as_uuid=True)),
        sa.column("sender_id", sa.Uuid(as_uuid=True)),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("conversation_message_id", sa.Uuid(as_uuid=True)),
    )
    conversation_messages = sa.table(
        "conversation_messages",
        sa.column("id", sa.Uuid(as_uuid=True)),
        sa.column("conversation_id", sa.Uuid(as_uuid=True)),
        sa.column("sender_id", sa.Uuid(as_uuid=True)),
        sa.column("kind", sa.String(length=20)),
        sa.column("body", sa.Text()),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    voice_rows = connection.execute(
        sa.select(
            voice_messages.c.id,
            voice_messages.c.family_id,
            voice_messages.c.sender_id,
            voice_messages.c.created_at,
        )
    ).mappings()
    for voice_message in voice_rows:
        conversation_message_id = uuid.uuid4()
        connection.execute(
            conversation_messages.insert().values(
                id=conversation_message_id,
                conversation_id=family_conversation_ids[voice_message["family_id"]],
                sender_id=voice_message["sender_id"],
                kind="voice",
                body=None,
                created_at=voice_message["created_at"],
            )
        )
        connection.execute(
            voice_messages.update()
            .where(voice_messages.c.id == voice_message["id"])
            .values(conversation_message_id=conversation_message_id)
        )


def downgrade() -> None:
    connection = op.get_bind()
    if connection.dialect.name == "sqlite":
        with op.batch_alter_table("voice_messages", recreate="always") as batch_op:
            batch_op.drop_index("uq_voice_messages_conversation_message")
            batch_op.drop_constraint(
                "fk_voice_messages_conversation_message",
                type_="foreignkey",
            )
            batch_op.drop_column("conversation_message_id")
    else:
        op.drop_index(
            "uq_voice_messages_conversation_message",
            table_name="voice_messages",
        )
        op.drop_constraint(
            "fk_voice_messages_conversation_message",
            "voice_messages",
            type_="foreignkey",
        )
        op.drop_column("voice_messages", "conversation_message_id")

    op.drop_index(
        "ix_conversation_messages_conversation_created_at",
        table_name="conversation_messages",
    )
    op.drop_index("ix_conversation_messages_sender_id", table_name="conversation_messages")
    op.drop_index("ix_conversation_messages_conversation_id", table_name="conversation_messages")
    op.drop_table("conversation_messages")

    op.drop_index("ix_conversation_participants_user_id", table_name="conversation_participants")
    op.drop_index(
        "ix_conversation_participants_conversation_id",
        table_name="conversation_participants",
    )
    op.drop_table("conversation_participants")

    op.drop_index("uq_conversations_family_chat", table_name="conversations")
    op.drop_index("ix_conversations_family_kind", table_name="conversations")
    op.drop_index("ix_conversations_created_by", table_name="conversations")
    op.drop_index("ix_conversations_family_id", table_name="conversations")
    op.drop_table("conversations")
