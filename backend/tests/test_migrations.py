"""Alembic migration tests using a temporary SQLite database."""

from alembic import command
from alembic.config import Config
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
