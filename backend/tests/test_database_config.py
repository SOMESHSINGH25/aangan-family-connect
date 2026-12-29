"""Database URL configuration tests."""

from sqlalchemy import create_engine, inspect

from alembic.config import Config

from app.core.config import DEFAULT_DATABASE_URL, get_database_url, get_settings, normalize_database_url
from app.db.alembic_version import ensure_alembic_version_table


def test_postgresql_urls_use_the_psycopg_driver() -> None:
    assert normalize_database_url("postgres://user:pass@host/db") == "postgresql+psycopg://user:pass@host/db"
    assert normalize_database_url(
        "postgresql://user:pass@host/db?sslmode=require"
    ) == "postgresql+psycopg://user:pass@host/db?sslmode=require"


def test_sqlite_urls_remain_unchanged() -> None:
    assert normalize_database_url("sqlite:///./local.db") == "sqlite:///./local.db"


def test_database_url_is_read_from_the_environment(monkeypatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgres://user:pass@host/db")
    assert get_database_url() == "postgresql+psycopg://user:pass@host/db"


def test_settings_uses_the_normalized_database_url(monkeypatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@host/db")
    get_settings.cache_clear()
    try:
        assert get_settings().database_url == "postgresql+psycopg://user:pass@host/db"
    finally:
        get_settings.cache_clear()


def test_default_database_url_remains_sqlite(monkeypatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setattr("app.core.config.load_dotenv", lambda **_: None)
    assert get_database_url() == DEFAULT_DATABASE_URL


def test_alembic_config_preserves_database_url_percent_encoding(monkeypatch) -> None:
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql://user:p%40ss@host/db?options=sslmode%3Drequire",
    )
    alembic_config = Config("alembic.ini")
    database_url = get_database_url()

    alembic_config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))

    configuration = alembic_config.get_section(alembic_config.config_ini_section, {})
    assert configuration["sqlalchemy.url"] == database_url


def test_fresh_sqlite_alembic_version_table_supports_long_revisions(tmp_path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'alembic-version.db'}")
    try:
        with engine.begin() as connection:
            ensure_alembic_version_table(connection)
        column = inspect(engine).get_columns("alembic_version")[0]
        assert column["name"] == "version_num"
        assert column["type"].length == 128
    finally:
        engine.dispose()


def test_postgresql_existing_short_alembic_version_column_is_widened(monkeypatch) -> None:
    class FakeDialect:
        name = "postgresql"

    class FakeConnection:
        dialect = FakeDialect()

        def __init__(self) -> None:
            self.statement = None

        def execute(self, statement):
            self.statement = str(statement)

    connection = FakeConnection()
    monkeypatch.setattr(
        "app.db.alembic_version.inspect",
        lambda _connection: type(
            "FakeInspector",
            (),
            {
                "get_table_names": lambda _self: ["alembic_version"],
                "get_columns": lambda _self, _table: [
                    {"name": "version_num", "type": type("FakeType", (), {"length": 32})()}
                ],
            },
        )(),
    )

    ensure_alembic_version_table(connection)

    assert connection.statement == (
        'ALTER TABLE "alembic_version" '
        'ALTER COLUMN "version_num" TYPE VARCHAR(128)'
    )
