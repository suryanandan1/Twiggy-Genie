"""Alembic migrations apply cleanly and match the SQLAlchemy models.

Runs against the test database (SQLite locally, PostgreSQL in CI), so a
migration that only works on one of them is caught. Every test leaves the
database at head, as the other tests expect.
"""

import importlib.util
from pathlib import Path
from types import ModuleType

from alembic import command
from sqlalchemy import Engine, inspect, text

from app.core.config import BACKEND_DIR
from app.db.base import Base
from app.db.migrations import alembic_config, current_revision, head_revision, is_at_head
from app.db.session import create_db_engine
from app.models import MUTABLE_ORDER_COLUMNS, Order

EXPECTED_TRIGGERS = {
    "trg_orders_no_delete",
    "trg_orders_snapshot_immutable",
    "trg_order_items_no_update",
    "trg_order_items_no_delete",
    "trg_order_status_events_no_update",
    "trg_order_status_events_no_delete",
}


def _triggers(engine: Engine) -> set[str]:
    with engine.connect() as connection:
        if engine.dialect.name == "sqlite":
            sql = "SELECT name FROM sqlite_master WHERE type = 'trigger'"
        else:
            sql = "SELECT DISTINCT trigger_name FROM information_schema.triggers"
        return set(connection.exec_driver_sql(sql).scalars())


def _trigger_functions(engine: Engine) -> set[str]:
    if engine.dialect.name != "postgresql":
        return set()
    with engine.connect() as connection:
        sql = text("SELECT proname FROM pg_proc WHERE proname LIKE 'twiggy_%'")
        return set(connection.execute(sql).scalars())


def _tables(engine: Engine) -> set[str]:
    return set(inspect(engine).get_table_names()) - {"alembic_version"}


def _load_initial_migration() -> ModuleType:
    [path] = (BACKEND_DIR / "alembic" / "versions").glob("*_initial_schema.py")
    spec = importlib.util.spec_from_file_location("initial_schema", Path(path))
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_upgrade_downgrade_and_models_match_migrations(test_database_url: str) -> None:
    config = alembic_config(test_database_url)

    command.upgrade(config, "head")
    # Fails if a model was changed without writing a migration for it.
    command.check(config)
    command.downgrade(config, "base")
    command.upgrade(config, "head")


def test_head_creates_every_model_table_and_the_triggers(test_database_url: str) -> None:
    command.upgrade(alembic_config(test_database_url), "head")
    engine = create_db_engine(test_database_url)
    try:
        assert _tables(engine) == set(Base.metadata.tables)
        assert len(_tables(engine)) == 15
        assert _triggers(engine) >= EXPECTED_TRIGGERS
        assert is_at_head(engine)
        assert current_revision(engine) == head_revision()
    finally:
        engine.dispose()


def test_downgrade_removes_tables_triggers_and_functions(test_database_url: str) -> None:
    config = alembic_config(test_database_url)
    engine = create_db_engine(test_database_url)
    try:
        command.upgrade(config, "head")
        command.downgrade(config, "base")
        assert _tables(engine) == set()
        assert _triggers(engine) == set()
        assert _trigger_functions(engine) == set()
        assert current_revision(engine) is None
        assert not is_at_head(engine)
    finally:
        command.upgrade(config, "head")  # leave the database as the other tests expect
        engine.dispose()


def test_trigger_column_list_matches_the_order_model() -> None:
    """The migration hardcodes the frozen order columns (migrations must not
    import app code). If someone adds a column to Order, this test fails
    until the trigger is updated in a new migration."""
    migration = _load_initial_migration()
    model_columns = set(Order.__table__.columns.keys())
    assert set(migration.ORDER_SNAPSHOT_COLUMNS) == model_columns - MUTABLE_ORDER_COLUMNS
    assert model_columns >= MUTABLE_ORDER_COLUMNS
