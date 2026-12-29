"""Database URL configuration tests."""

from alembic.config import Config

from app.core.config import DEFAULT_DATABASE_URL, get_database_url, get_settings, normalize_database_url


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
