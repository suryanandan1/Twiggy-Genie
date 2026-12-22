"""Database helpers: the UTC datetime type and SQLite connection settings.

These tests use their own tables on a private metadata object, so they never
touch the app's real models or migrations.
"""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import Column, ForeignKey, Integer, MetaData, Table, insert, select, text
from sqlalchemy.exc import IntegrityError, StatementError

from app.db.base import Base
from app.db.session import create_db_engine, dispose_db, get_db_session, init_db
from app.db.types import UTCDateTime
from app.utils.time import IST


@pytest.fixture
def sqlite_engine(tmp_path: Path):
    engine = create_db_engine(f"sqlite:///{(tmp_path / 'unit.db').as_posix()}")
    yield engine
    engine.dispose()


def test_base_maps_datetime_annotations_to_utc_type() -> None:
    assert Base.type_annotation_map[datetime] is UTCDateTime


def test_utc_datetime_round_trip_returns_aware_utc(sqlite_engine) -> None:
    metadata = MetaData()
    events = Table(
        "events", metadata, Column("id", Integer, primary_key=True), Column("at", UTCDateTime)
    )
    metadata.create_all(sqlite_engine)

    written = datetime(2026, 12, 22, 17, 30, tzinfo=IST)  # 12:00 UTC
    with sqlite_engine.begin() as connection:
        connection.execute(insert(events).values(id=1, at=written))
    with sqlite_engine.connect() as connection:
        read_back = connection.execute(select(events.c.at)).scalar_one()

    assert read_back == written
    assert read_back.utcoffset() == timedelta(0)
    assert read_back == datetime(2026, 12, 22, 12, 0, tzinfo=UTC)


def test_utc_datetime_rejects_naive_values(sqlite_engine) -> None:
    metadata = MetaData()
    events = Table(
        "events", metadata, Column("id", Integer, primary_key=True), Column("at", UTCDateTime)
    )
    metadata.create_all(sqlite_engine)

    naive = datetime(2026, 12, 22, 12, 0)  # noqa: DTZ001  (naive on purpose)
    with pytest.raises(StatementError, match="Naive datetimes"), sqlite_engine.begin() as conn:
        conn.execute(insert(events).values(id=1, at=naive))


def test_sqlite_connections_enforce_foreign_keys(sqlite_engine) -> None:
    metadata = MetaData()
    Table("parents", metadata, Column("id", Integer, primary_key=True))
    children = Table(
        "children",
        metadata,
        Column("id", Integer, primary_key=True),
        Column("parent_id", Integer, ForeignKey("parents.id"), nullable=False),
    )
    metadata.create_all(sqlite_engine)

    with sqlite_engine.connect() as connection:
        assert connection.execute(text("PRAGMA foreign_keys")).scalar_one() == 1

    with pytest.raises(IntegrityError), sqlite_engine.begin() as connection:
        connection.execute(insert(children).values(id=1, parent_id=999))


def test_sqlite_connections_use_wal_and_real_transactions(sqlite_engine) -> None:
    with sqlite_engine.connect() as connection:
        assert connection.execute(text("PRAGMA journal_mode")).scalar_one() == "wal"
        assert connection.connection.dbapi_connection.autocommit is False


def test_get_db_session_yields_a_working_session_and_closes_it(tmp_path: Path) -> None:
    init_db(f"sqlite:///{(tmp_path / 'session.db').as_posix()}")
    try:
        dependency = get_db_session()
        session = next(dependency)
        assert session.execute(text("SELECT 1")).scalar_one() == 1
        assert session.in_transaction()

        # FastAPI finishes the generator after the response: the session closes.
        with pytest.raises(StopIteration):
            next(dependency)
        assert not session.in_transaction()
    finally:
        dispose_db()


def test_get_db_session_fails_clearly_before_init() -> None:
    dispose_db()
    with pytest.raises(RuntimeError, match="not initialised"):
        next(get_db_session())
