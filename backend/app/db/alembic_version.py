"""Compatibility bootstrap for Alembic's revision tracking table."""

from __future__ import annotations

from sqlalchemy import Column, MetaData, PrimaryKeyConstraint, String, Table, inspect, text
from sqlalchemy.engine import Connection


ALEMBIC_VERSION_TABLE = "alembic_version"
ALEMBIC_VERSION_COLUMN = "version_num"
ALEMBIC_VERSION_MAX_LENGTH = 128


def ensure_alembic_version_table(connection: Connection) -> None:
    """Ensure Alembic can store all current and future Aangan revision IDs."""

    inspector = inspect(connection)
    if ALEMBIC_VERSION_TABLE not in inspector.get_table_names():
        metadata = MetaData()
        Table(
            ALEMBIC_VERSION_TABLE,
            metadata,
            Column(ALEMBIC_VERSION_COLUMN, String(ALEMBIC_VERSION_MAX_LENGTH), nullable=False),
            PrimaryKeyConstraint(ALEMBIC_VERSION_COLUMN),
        ).create(connection)
        return

    if connection.dialect.name != "postgresql":
        return

    columns = inspector.get_columns(ALEMBIC_VERSION_TABLE)
    version_column = next(
        (column for column in columns if column["name"] == ALEMBIC_VERSION_COLUMN),
        None,
    )
    if version_column is None:
        raise RuntimeError("The alembic_version table is missing its version_num column.")

    current_length = getattr(version_column["type"], "length", None)
    if current_length is not None and current_length < ALEMBIC_VERSION_MAX_LENGTH:
        connection.execute(
            text(
                'ALTER TABLE "alembic_version" '
                'ALTER COLUMN "version_num" TYPE VARCHAR(128)'
            )
        )
