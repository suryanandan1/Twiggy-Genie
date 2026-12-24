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

# Every table the migrations create at head, written out so that adding or
# dropping a table is a deliberate, reviewed change to this list.
EXPECTED_TABLES = {
    # accounts (Phase 3 schema, Phase 4 columns)
    "users",
    "user_profiles",
    "user_allergens",
    "delivery_addresses",
    # catalogue
    "restaurants",
    "dishes",
    "dish_allergens",
    # carts
    "carts",
    "cart_items",
    # Idempotency-Key results of retryable writes (migration c4d7d33d632a, D-046)
    "idempotency_records",
    # orders
    "orders",
    "order_items",
    "order_status_events",
    "order_confirmations",
    # agent
    "conversations",
    "conversation_messages",
}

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


def _load_migration(pattern: str) -> ModuleType:
    [path] = (BACKEND_DIR / "alembic" / "versions").glob(pattern)
    spec = importlib.util.spec_from_file_location(Path(path).stem, Path(path))
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_initial_migration() -> ModuleType:
    return _load_migration("*_initial_schema.py")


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
        assert _tables(engine) == set(Base.metadata.tables)  # models and migrations agree
        assert _tables(engine) == EXPECTED_TABLES
        assert len(_tables(engine)) == 16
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


def test_the_phase_6b_migration_recreates_exactly_the_original_triggers() -> None:
    """Migration 629ce2d60047 rebuilds orders and order_status_events on
    SQLite and must re-create the triggers with the very same SQL inputs."""
    initial = _load_initial_migration()
    phase_6b = _load_migration("*_629ce2d60047_*.py")
    assert phase_6b.ORDER_SNAPSHOT_COLUMNS == initial.ORDER_SNAPSHOT_COLUMNS
    assert phase_6b._REJECT_TRIGGERS == initial._REJECT_TRIGGERS
    assert set(phase_6b._ALL_TRIGGERS) == EXPECTED_TRIGGERS


PHASE_3_REVISION = "e8e96910069f"


def _counts(engine: Engine, user_id: str) -> tuple[int, ...]:
    with engine.connect() as connection:
        return tuple(
            connection.execute(
                text(f"SELECT count(*) FROM {table} WHERE user_id = :u"),  # noqa: S608 - fixed names
                {"u": user_id},
            ).scalar_one()
            for table in ("user_profiles", "user_allergens", "delivery_addresses")
        )


def test_accounts_migration_keeps_existing_rows_both_ways(test_database_url: str) -> None:
    """Downgrading and re-upgrading the Phase 4 migration must not lose data.

    Regression test: on SQLite, batch mode rebuilds ``users``; with foreign
    keys enforced, that DROP TABLE cascade-deleted every profile, allergen
    and address. alembic/env.py now turns enforcement off during migrations.
    """
    from sqlalchemy.orm import Session

    from app.models import UserAllergen
    from app.models.enums import Allergen
    from tests.db_factory import add_address, add_profile, add_user

    config = alembic_config(test_database_url)
    command.upgrade(config, "head")
    engine = create_db_engine(test_database_url)
    try:
        with Session(engine) as session:
            user = add_user(session)
            add_profile(session, user)
            session.add(UserAllergen(user_id=user.id, allergen=Allergen.PEANUT))
            add_address(session, user)
            session.commit()
            # How each database stores the Uuid type, for the raw SQL below.
            user_key = user.id.hex if engine.dialect.name == "sqlite" else str(user.id)

        command.downgrade(config, PHASE_3_REVISION)
        assert _counts(engine, user_key) == (1, 1, 1)
        with engine.connect() as connection:
            assert connection.execute(text("SELECT count(*) FROM users")).scalar_one() == 1

        command.upgrade(config, "head")
        assert _counts(engine, user_key) == (1, 1, 1)
        with engine.connect() as connection:
            version = connection.execute(text("SELECT token_version FROM users")).scalar_one()
            untracked = connection.execute(
                text("SELECT untracked_allergens FROM user_profiles")
            ).scalar_one()
        assert version == 1  # server default filled in for the existing row
        assert untracked in ("[]", [])
    finally:
        command.upgrade(config, "head")
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM users"))
        engine.dispose()


PHASE_4_REVISION = "82750b543ae4"


def test_cart_migration_keeps_confirmations_and_orders_both_ways(test_database_url: str) -> None:
    """Downgrading and re-upgrading the Phase 6 cart migration keeps every
    confirmation and the order that points at one, and the re-added CHECKs
    work again.

    On SQLite, adding the CHECKs rebuilds ``order_confirmations`` (batch
    mode: copy, DROP, rename) while ``orders`` references it. This only
    keeps the rows because alembic/env.py migrates with foreign keys off
    (D-035). The test leaves an empty database at head, since placed
    orders can never be deleted (D-025).
    """
    from sqlalchemy.exc import IntegrityError
    from sqlalchemy.orm import Session

    from app.models import OrderConfirmation
    from app.utils.time import utc_now
    from tests.db_factory import add_cart, add_confirmation, add_dish, add_order, add_restaurant
    from tests.db_factory import add_user as make_user

    config = alembic_config(test_database_url)
    command.upgrade(config, "head")
    engine = create_db_engine(test_database_url)
    try:
        with Session(engine) as session:
            add_restaurant(session, "R990")
            dish = add_dish(session, "D9901", "R990")
            user = make_user(session)
            add_order(session, user, [(dish, 2)])  # its confirmation is consumed
            open_confirmation = add_confirmation(session, user, add_cart(session, user, "R990"))
            open_id = open_confirmation.id
            session.commit()

        def counts() -> tuple[int, int, int]:
            with engine.connect() as connection:
                return tuple(  # type: ignore[return-value]
                    connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()  # noqa: S608 - fixed names
                    for table in ("order_confirmations", "orders", "order_items")
                )

        assert counts() == (2, 1, 1)
        command.downgrade(config, PHASE_4_REVISION)
        assert counts() == (2, 1, 1)
        command.upgrade(config, "head")
        assert counts() == (2, 1, 1)
        assert _triggers(engine) >= EXPECTED_TRIGGERS  # the rebuild did not drop them

        with Session(engine) as session:
            confirmation = session.get(OrderConfirmation, open_id)
            assert confirmation is not None and confirmation.invalidated_at is None
            # The re-created CHECK still refuses "consumed AND invalidated".
            confirmation.consumed_at = confirmation.invalidated_at = utc_now()
            try:
                session.commit()
                raise AssertionError("consumed_or_invalidated CHECK is missing")
            except IntegrityError as error:
                assert "consumed_or_invalidated" in str(error.orig)
                session.rollback()
    finally:
        command.downgrade(config, "base")  # the only way to remove a placed order
        command.upgrade(config, "head")
        engine.dispose()


PHASE_6A_REVISION = "c4d7d33d632a"


def _scalar(engine: Engine, sql: str) -> object:
    with engine.connect() as connection:
        return connection.execute(text(sql)).scalar_one()


def _execute(engine: Engine, sql: str, order_id: object = None) -> None:
    """Raw SQL (no Python-side check runs); ``:id`` is bound as a UUID."""
    from sqlalchemy import Uuid, bindparam

    statement = text(sql)
    params = {}
    if order_id is not None:
        statement = statement.bindparams(bindparam("id", type_=Uuid))
        params = {"id": order_id}
    with engine.connect() as connection:
        connection.execute(statement, params)
        connection.commit()


def _refuses(engine: Engine, sql: str, why: str, order_id: object = None) -> None:
    """The database must reject ``sql``; ``why`` is a regex for the message."""
    import re

    from sqlalchemy.exc import IntegrityError

    try:
        _execute(engine, sql, order_id)
    except IntegrityError as error:
        assert re.search(why, str(error.orig), re.IGNORECASE), error.orig
    else:  # pragma: no cover - only reached when a rule is missing
        raise AssertionError(f"not refused: {sql}")


def test_order_lifecycle_migration_keeps_rows_triggers_and_checks_both_ways(
    test_database_url: str,
) -> None:
    """Migration 629ce2d60047 (ACCEPTED, budget authorization, request
    limits) down and up again with a placed order in the database.

    On SQLite both directions REBUILD orders and order_status_events, which
    drops their triggers; the migration re-creates them. Afterwards every
    row is still there and every rule (old and new) still holds.
    """
    from sqlalchemy.orm import Session

    from tests.db_factory import add_cart, add_confirmation, add_dish, add_order, add_restaurant
    from tests.db_factory import add_user as make_user
    from tests.order_support import purge_order_history

    config = alembic_config(test_database_url)
    command.upgrade(config, "head")
    engine = create_db_engine(test_database_url)
    try:
        with Session(engine) as session:
            add_restaurant(session, "R990")
            dish = add_dish(session, "D9901", "R990")
            user = make_user(session)
            order_id = add_order(session, user, [(dish, 2)]).id
            add_confirmation(session, user, add_cart(session, user, "R990"))
            session.commit()

        def counts() -> tuple[object, ...]:
            return tuple(
                _scalar(engine, f"SELECT count(*) FROM {table}")  # noqa: S608 - fixed names
                for table in ("orders", "order_items", "order_status_events", "order_confirmations")
            )

        set_accepted = "UPDATE orders SET status = 'accepted' WHERE id = :id"
        assert counts() == (1, 1, 1, 2)

        command.downgrade(config, PHASE_6A_REVISION)
        assert counts() == (1, 1, 1, 2)
        assert _triggers(engine) >= EXPECTED_TRIGGERS
        _refuses(engine, set_accepted, "ck_orders_status", order_id)  # the old rule is back

        command.upgrade(config, "head")
        assert counts() == (1, 1, 1, 2)
        assert _triggers(engine) >= EXPECTED_TRIGGERS
        assert is_at_head(engine)
        # The new UNIQUE rule works: the "placed" event cannot be copied.
        copy_events = (
            "INSERT INTO order_status_events (order_id, status, source, occurred_at) "
            "SELECT order_id, status, source, occurred_at FROM order_status_events"
        )
        _refuses(engine, copy_events, "unique")
        # The immutability triggers survived both rebuilds.
        snapshot_change = "UPDATE orders SET total_paise = 1 WHERE id = :id"
        _refuses(engine, snapshot_change, "immutable", order_id)
        _refuses(engine, "DELETE FROM order_status_events", "append-only|immutable")
        _refuses(engine, "DELETE FROM orders WHERE id = :id", "cannot be deleted|immutable",
                 order_id)  # fmt: skip
        _execute(engine, set_accepted, order_id)  # and the new status is allowed
        assert _scalar(engine, "SELECT status FROM orders") == "accepted"
    finally:
        purge_order_history(engine)  # 'accepted' rows would block the downgrade
        command.downgrade(config, "base")
        command.upgrade(config, "head")
        engine.dispose()


def test_downgrade_refuses_to_lose_accepted_history(test_database_url: str) -> None:
    from sqlalchemy.orm import Session

    from app.models import OrderStatusEvent
    from app.models.enums import OrderEventSource, OrderStatus
    from tests.db_factory import add_dish, add_order, add_restaurant
    from tests.db_factory import add_user as make_user
    from tests.order_support import purge_order_history

    config = alembic_config(test_database_url)
    command.upgrade(config, "head")
    engine = create_db_engine(test_database_url)
    try:
        with Session(engine) as session:
            add_restaurant(session, "R990")
            dish = add_dish(session, "D9901", "R990")
            order = add_order(session, make_user(session), [(dish, 1)])
            order.status = OrderStatus.ACCEPTED
            order.events.append(
                OrderStatusEvent(status=OrderStatus.ACCEPTED, source=OrderEventSource.SIMULATION)
            )
            session.commit()

        try:
            command.downgrade(config, PHASE_6A_REVISION)
            raise AssertionError("the downgrade should have been refused")
        except RuntimeError as error:
            assert "accepted" in str(error) and "2 order or status-event row(s)" in str(error)
        assert is_at_head(engine)  # rolled back: nothing changed
        assert _scalar(engine, "SELECT count(*) FROM order_status_events") == 2
        assert _triggers(engine) >= EXPECTED_TRIGGERS
    finally:
        purge_order_history(engine)
        command.downgrade(config, "base")
        command.upgrade(config, "head")
        engine.dispose()
