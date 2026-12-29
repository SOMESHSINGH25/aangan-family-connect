"""Alembic migration tests using a temporary SQLite database."""

from datetime import datetime, timezone
import uuid

from alembic import command
from alembic.config import Config
import sqlalchemy as sa
from sqlalchemy import create_engine, inspect


def test_alembic_upgrade_creates_users_table(tmp_path, monkeypatch) -> None:
    database_url = f"sqlite:///{tmp_path / 'migration.db'}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config("alembic.ini")

    command.upgrade(config, "head")

    engine = create_engine(database_url)
    try:
        inspector = inspect(engine)
        assert {"users", "families", "family_memberships"} <= set(inspector.get_table_names())
        columns = {column["name"] for column in inspector.get_columns("users")}
        assert {"id", "email", "password_hash", "preferred_language", "interface_language", "created_at", "updated_at"} <= columns
        family_columns = {column["name"] for column in inspector.get_columns("families")}
        assert {"id", "name", "description", "created_by", "is_active", "created_at", "updated_at"} <= family_columns
        membership_columns = {column["name"] for column in inspector.get_columns("family_memberships")}
        assert {"id", "family_id", "user_id", "role", "status", "joined_at"} <= membership_columns
        invitation_columns = {column["name"] for column in inspector.get_columns("family_invitations")}
        assert {
            "id",
            "family_id",
            "invited_by",
            "email",
            "token_hash",
            "role",
            "status",
            "expires_at",
            "accepted_at",
            "created_at",
        } <= invitation_columns
        invitation_status_check = next(
            constraint["sqltext"]
            for constraint in inspector.get_check_constraints("family_invitations")
            if constraint["name"] == "ck_family_invitations_status"
        )
        assert "'declined'" in invitation_status_check
        voice_message_columns = {
            column["name"] for column in inspector.get_columns("voice_messages")
        }
        assert {
            "id",
            "family_id",
            "sender_id",
            "original_language",
            "original_audio_path",
            "original_audio_mime_type",
            "original_audio_size",
            "original_audio_duration",
            "transcript",
            "processing_status",
            "processing_error",
            "created_at",
            "updated_at",
            "processed_at",
        } <= voice_message_columns
        assert "conversation_message_id" in voice_message_columns
        assert {
            "conversations",
            "conversation_participants",
            "conversation_messages",
        } <= set(inspector.get_table_names())
        conversation_columns = {
            column["name"] for column in inspector.get_columns("conversations")
        }
        assert {
            "id",
            "family_id",
            "kind",
            "created_by",
            "created_at",
            "updated_at",
            "direct_key",
        } <= conversation_columns
        participant_columns = {
            column["name"] for column in inspector.get_columns("conversation_participants")
        }
        assert {"id", "conversation_id", "user_id", "joined_at"} <= participant_columns
        message_columns = {
            column["name"] for column in inspector.get_columns("conversation_messages")
        }
        assert {
            "id",
            "conversation_id",
            "sender_id",
            "kind",
            "body",
            "created_at",
        } <= message_columns
        translation_columns = {
            column["name"] for column in inspector.get_columns("voice_message_translations")
        }
        assert {
            "id",
            "voice_message_id",
            "recipient_id",
            "target_language",
            "translated_text",
            "translated_audio_path",
            "translated_audio_mime_type",
            "translated_audio_status",
            "translated_audio_error",
            "processing_status",
            "processing_error",
            "created_at",
            "updated_at",
            "processed_at",
        } <= translation_columns
        assert {
            "ix_voice_messages_family_created_at",
            "ix_voice_messages_sender_id",
        } <= {index["name"] for index in inspector.get_indexes("voice_messages")}
        assert "ix_voice_message_translations_recipient_message" in {
            index["name"] for index in inspector.get_indexes("voice_message_translations")
        }
        assert "uq_voice_messages_conversation_message" in {
            index["name"] for index in inspector.get_indexes("voice_messages")
        }
        assert "uq_conversations_family_chat" in {
            index["name"] for index in inspector.get_indexes("conversations")
        }
    finally:
        engine.dispose()


def test_upgrade_from_0007_backfills_and_downgrade_preserves_voice_data(
    tmp_path, monkeypatch
) -> None:
    database_url = f"sqlite:///{tmp_path / 'conversation_backfill.db'}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config("alembic.ini")
    command.upgrade(config, "0007_add_declined_invitation_status")

    owner_id = uuid.uuid4().hex
    recipient_id = uuid.uuid4().hex
    family_ids = [uuid.uuid4().hex, uuid.uuid4().hex]
    voice_message_id = uuid.uuid4().hex
    translation_id = uuid.uuid4().hex
    voice_created_at = datetime(2024, 5, 6, 7, 8, 9, tzinfo=timezone.utc)
    family_created_at = datetime(2020, 1, 2, 3, 4, 5, tzinfo=timezone.utc)

    engine = create_engine(database_url)
    try:
        metadata = sa.MetaData()
        metadata.reflect(bind=engine)
        with engine.begin() as connection:
            connection.execute(
                metadata.tables["users"].insert(),
                [
                    {
                        "id": owner_id,
                        "email": "migration-owner@example.com",
                        "display_name": "Owner",
                        "password_hash": "not-a-real-password-hash",
                    },
                    {
                        "id": recipient_id,
                        "email": "migration-recipient@example.com",
                        "display_name": "Recipient",
                        "password_hash": "not-a-real-password-hash",
                    },
                ],
            )
            connection.execute(
                metadata.tables["families"].insert(),
                [
                    {
                        "id": family_id,
                        "name": f"Family {index}",
                        "created_by": owner_id,
                        "created_at": family_created_at,
                        "updated_at": family_created_at,
                    }
                    for index, family_id in enumerate(family_ids)
                ],
            )
            connection.execute(
                metadata.tables["voice_messages"].insert(),
                {
                    "id": voice_message_id,
                    "family_id": family_ids[0],
                    "sender_id": owner_id,
                    "original_language": "hi-IN",
                    "original_audio_path": "private/audio/existing.wav",
                    "original_audio_mime_type": "audio/wav",
                    "original_audio_size": 2048,
                    "original_audio_duration": 3.5,
                    "transcript": "नमस्ते",
                    "processing_status": "completed",
                    "processing_error": None,
                    "created_at": voice_created_at,
                    "updated_at": voice_created_at,
                    "processed_at": voice_created_at,
                },
            )
            connection.execute(
                metadata.tables["voice_message_translations"].insert(),
                {
                    "id": translation_id,
                    "voice_message_id": voice_message_id,
                    "recipient_id": recipient_id,
                    "target_language": "en-IN",
                    "translated_text": "Hello",
                    "translated_audio_path": "private/audio/existing-en.wav",
                    "translated_audio_mime_type": "audio/wav",
                    "translated_audio_status": "completed",
                    "translated_audio_error": None,
                    "processing_status": "completed",
                    "processing_error": None,
                    "created_at": voice_created_at,
                    "updated_at": voice_created_at,
                    "processed_at": voice_created_at,
                },
            )
    finally:
        engine.dispose()

    command.upgrade(config, "head")

    engine = create_engine(database_url)
    try:
        metadata = sa.MetaData()
        metadata.reflect(bind=engine)
        with engine.connect() as connection:
            conversations = connection.execute(
                sa.select(metadata.tables["conversations"])
            ).mappings().all()
            assert len(conversations) == 2
            assert {row["kind"] for row in conversations} == {"family"}
            assert {row["family_id"] for row in conversations} == set(family_ids)

            voice_row = connection.execute(
                sa.select(metadata.tables["voice_messages"]).where(
                    metadata.tables["voice_messages"].c.id == voice_message_id
                )
            ).mappings().one()
            assert voice_row["conversation_message_id"] is not None
            assert voice_row["family_id"] == family_ids[0]
            assert voice_row["sender_id"] == owner_id
            assert voice_row["original_audio_path"] == "private/audio/existing.wav"
            assert voice_row["processing_status"] == "completed"
            assert voice_row["transcript"] == "नमस्ते"
            assert voice_row["created_at"].replace(tzinfo=timezone.utc) == voice_created_at
            assert voice_row["updated_at"].replace(tzinfo=timezone.utc) == voice_created_at
            assert voice_row["processed_at"].replace(tzinfo=timezone.utc) == voice_created_at

            conversation_message = connection.execute(
                sa.select(metadata.tables["conversation_messages"]).where(
                    metadata.tables["conversation_messages"].c.id
                    == voice_row["conversation_message_id"]
                )
            ).mappings().one()
            assert conversation_message["conversation_id"] == next(
                row["id"] for row in conversations if row["family_id"] == family_ids[0]
            )
            assert conversation_message["sender_id"] == owner_id
            assert conversation_message["kind"] == "voice"
            assert conversation_message["created_at"].replace(tzinfo=timezone.utc) == voice_created_at

            translation = connection.execute(
                sa.select(metadata.tables["voice_message_translations"]).where(
                    metadata.tables["voice_message_translations"].c.id == translation_id
                )
            ).mappings().one()
            assert translation["voice_message_id"] == voice_message_id
            assert translation["translated_text"] == "Hello"
            assert translation["translated_audio_path"] == "private/audio/existing-en.wav"
            assert translation["translated_audio_status"] == "completed"
            assert translation["created_at"].replace(tzinfo=timezone.utc) == voice_created_at
            assert translation["updated_at"].replace(tzinfo=timezone.utc) == voice_created_at
            assert translation["processed_at"].replace(tzinfo=timezone.utc) == voice_created_at
    finally:
        engine.dispose()

    command.downgrade(config, "0007_add_declined_invitation_status")

    engine = create_engine(database_url)
    try:
        inspector = inspect(engine)
        assert {
            "conversations",
            "conversation_participants",
            "conversation_messages",
        }.isdisjoint(inspector.get_table_names())
        assert "conversation_message_id" not in {
            column["name"] for column in inspector.get_columns("voice_messages")
        }
        metadata = sa.MetaData()
        metadata.reflect(bind=engine)
        with engine.connect() as connection:
            voice_row = connection.execute(
                sa.select(metadata.tables["voice_messages"]).where(
                    metadata.tables["voice_messages"].c.id == voice_message_id
                )
            ).mappings().one()
            translation = connection.execute(
                sa.select(metadata.tables["voice_message_translations"]).where(
                    metadata.tables["voice_message_translations"].c.id == translation_id
                )
            ).mappings().one()
            assert voice_row["original_audio_path"] == "private/audio/existing.wav"
            assert voice_row["processing_status"] == "completed"
            assert translation["translated_text"] == "Hello"
            assert translation["translated_audio_path"] == "private/audio/existing-en.wav"
    finally:
        engine.dispose()


def test_alembic_downgrade_removes_phase_2a_tables(tmp_path, monkeypatch) -> None:
    database_url = f"sqlite:///{tmp_path / 'migration_downgrade.db'}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config("alembic.ini")

    command.upgrade(config, "head")
    command.downgrade(config, "0001_create_users")

    engine = create_engine(database_url)
    try:
        assert {"families", "family_memberships"}.isdisjoint(inspect(engine).get_table_names())
        assert "users" in inspect(engine).get_table_names()
    finally:
        engine.dispose()


def test_alembic_downgrade_removes_only_phase_2d_table(tmp_path, monkeypatch) -> None:
    database_url = f"sqlite:///{tmp_path / 'migration_invitation_downgrade.db'}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config("alembic.ini")

    command.upgrade(config, "head")
    command.downgrade(config, "0002_create_families_memberships")

    engine = create_engine(database_url)
    try:
        tables = set(inspect(engine).get_table_names())
        assert "family_invitations" not in tables
        assert {"users", "families", "family_memberships"} <= tables
    finally:
        engine.dispose()


def test_alembic_downgrade_removes_voice_message_tables(tmp_path, monkeypatch) -> None:
    database_url = f"sqlite:///{tmp_path / 'migration_voice_message_downgrade.db'}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config("alembic.ini")

    command.upgrade(config, "head")
    command.downgrade(config, "0003_create_family_invitations")

    engine = create_engine(database_url)
    try:
        tables = set(inspect(engine).get_table_names())
        assert {"voice_messages", "voice_message_translations"}.isdisjoint(tables)
        assert {
            "users",
            "families",
            "family_memberships",
            "family_invitations",
        } <= tables
    finally:
        engine.dispose()
