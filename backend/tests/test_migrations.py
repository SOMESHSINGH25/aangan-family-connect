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
        assert "users" in inspector.get_table_names()
        columns = {column["name"] for column in inspector.get_columns("users")}
        assert {"id", "email", "password_hash", "preferred_language", "created_at", "updated_at"} <= columns
    finally:
        engine.dispose()
