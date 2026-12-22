"""Small helpers around Alembic, used by scripts and tests."""

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine

from app.core.config import BACKEND_DIR


def alembic_config(database_url: str | None = None) -> Config:
    """Alembic configuration for programmatic use.

    ``database_url`` overrides the app settings (tests use their own
    database). The app's logging setup is left untouched.
    """
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    if database_url:
        config.attributes["database_url"] = database_url
    config.attributes["configure_logger"] = False
    return config


def head_revision() -> str | None:
    """The newest migration in alembic/versions."""
    return ScriptDirectory.from_config(alembic_config()).get_current_head()


def current_revision(engine: Engine) -> str | None:
    """The migration the database is at (None = no migrations applied)."""
    with engine.connect() as connection:
        return MigrationContext.configure(connection).get_current_revision()


def is_at_head(engine: Engine) -> bool:
    return current_revision(engine) == head_revision()
