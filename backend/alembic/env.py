"""Alembic migration environment.

This file runs every time an alembic command runs. It decides:
  1. which database to connect to (from the app settings, never alembic.ini);
  2. which models Alembic compares against (``Base.metadata``) when you run
     ``alembic revision --autogenerate``.
"""

from logging.config import fileConfig
from typing import Any

from alembic import context
from sqlalchemy import pool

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


def run_migrations_online() -> None:
    """Connect to the database and apply migrations."""
    # NullPool: open one connection for this command and close it afterwards.
    engine = create_db_engine(_database_url(), poolclass=pool.NullPool)
    try:
        with engine.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                # SQLite cannot ALTER most columns in place. "Batch mode" makes
                # Alembic rebuild the table instead, so the same migration
                # works on SQLite (local dev) and PostgreSQL (production).
                render_as_batch=connection.dialect.name == "sqlite",
                compare_type=True,
                render_item=_render_item,
            )
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
