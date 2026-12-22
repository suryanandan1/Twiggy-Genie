"""Alembic migration environment.

This file runs every time an alembic command runs. It decides:
  1. which database to connect to (from the app settings, never alembic.ini);
  2. which models Alembic compares against (``Base.metadata``) when you run
     ``alembic revision --autogenerate``.
"""

from logging.config import fileConfig
from typing import Any

from alembic import context
from sqlalchemy import Connection, pool

# Importing the models package registers every table on Base.metadata.
import app.models  # noqa: F401  (imported for its side effect)
from app.core.config import get_settings
from app.db.base import Base
from app.db.session import create_db_engine
from app.db.types import UTCDateTime

config = context.config

# Use alembic.ini's logging setup only when run from the command line. When the
# test-suite calls Alembic programmatically it sets "configure_logger" to False
# so the app's own logging is left untouched.
if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _render_item(type_: str, obj: Any, _autogen_context: Any) -> str | bool:
    """Write app-specific column types as plain SQLAlchemy types.

    Migration files must not import app code: a migration has to keep
    working even after the app's code changes. UTCDateTime only adds Python
    conversion on top of DateTime(timezone=True), which is all the database
    sees.
    """
    if type_ == "type" and isinstance(obj, UTCDateTime):
        return "sa.DateTime(timezone=True)"
    return False  # default rendering


def _database_url() -> str:
    """Tests may pass a URL directly; otherwise use the app settings."""
    override = config.attributes.get("database_url")
    if override:
        return override
    return get_settings().database_url.get_secret_value()


def run_migrations_offline() -> None:
    """Generate SQL without connecting (``alembic upgrade head --sql``)."""
    url = _database_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=url.startswith("sqlite"),
        render_item=_render_item,
    )
    with context.begin_transaction():
        context.run_migrations()


def _set_sqlite_foreign_keys(connection: Connection, enabled: bool) -> None:
    """Turn SQLite foreign-key enforcement on or off for this connection.

    Why off during migrations: to change a column, SQLite "batch mode"
    rebuilds the table (create a copy, DROP the old one, rename). With foreign
    keys ON, that DROP TABLE first deletes every row, which fires ON DELETE
    CASCADE in other tables: rebuilding ``users`` would silently delete all
    profiles, carts and addresses. This was observed, and is covered by
    tests/integration/test_migrations.py. With enforcement off the rebuild is
    safe; ``_check_sqlite_foreign_keys`` then verifies nothing was broken.

    PRAGMA foreign_keys is ignored inside a transaction, so it runs in
    autocommit mode on the raw sqlite3 connection.
    """
    raw = connection.connection.dbapi_connection
    if raw is None:  # pragma: no cover - only if the connection was invalidated
        raise RuntimeError("no open SQLite connection")
    raw.commit()
    raw.autocommit = True  # type: ignore[attr-defined]
    raw.execute(f"PRAGMA foreign_keys = {'ON' if enabled else 'OFF'}")
    raw.autocommit = False  # type: ignore[attr-defined]


def _check_sqlite_foreign_keys(connection: Connection) -> None:
    """Fail (and roll the migration back) if any foreign key is broken."""
    problems = connection.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
    if problems:
        raise RuntimeError(f"migration left {len(problems)} broken foreign key(s): {problems[:5]}")


def run_migrations_online() -> None:
    """Connect to the database and apply migrations."""
    # NullPool: open one connection for this command and close it afterwards.
    engine = create_db_engine(_database_url(), poolclass=pool.NullPool)
    try:
        with engine.connect() as connection:
            is_sqlite = connection.dialect.name == "sqlite"
            if is_sqlite:
                _set_sqlite_foreign_keys(connection, enabled=False)
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                # SQLite cannot ALTER most columns in place. "Batch mode" makes
                # Alembic rebuild the table instead, so the same migration
                # works on SQLite (local dev) and PostgreSQL (production).
                render_as_batch=is_sqlite,
                compare_type=True,
                render_item=_render_item,
                # One transaction for the whole run, on both databases (SQLite
                # DDL is transactional with Python 3.12's sqlite3), so the
                # foreign-key check below can still undo everything.
                transactional_ddl=True,
            )
            with context.begin_transaction():
                context.run_migrations()
                if is_sqlite:
                    _check_sqlite_foreign_keys(connection)
    finally:
        engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
