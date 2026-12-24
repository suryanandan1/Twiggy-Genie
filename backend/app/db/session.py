"""Database engine and session management.

Vocabulary:
- **engine**: owns the pool of connections to the database. One per app.
- **session**: a unit of work. One per request; it tracks the objects you load
  and change, and writes them in a single transaction on ``commit()``.

The engine is created by ``init_db()`` when the app starts (see the lifespan
in app/main.py) and closed by ``dispose_db()`` when it stops.

The same code supports two databases:
- **SQLite** for local development (no install needed);
- **PostgreSQL** for production and CI.
"""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

logger = logging.getLogger(__name__)

_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def _configure_sqlite_connection(dbapi_connection: Any, _connection_record: Any) -> None:
    """Runs once for every new SQLite connection."""
    cursor = dbapi_connection.cursor()
    # SQLite ignores foreign keys unless asked, which would let orphan rows in.
    cursor.execute("PRAGMA foreign_keys = ON")
    # Write-ahead logging: readers don't block the writer, and vice versa.
    cursor.execute("PRAGMA journal_mode = WAL")
    # Wait up to 5 s for a lock instead of failing at once with "database is locked".
    cursor.execute("PRAGMA busy_timeout = 5000")
    cursor.close()
    # Proper transactions: by default Python's sqlite3 does not start a
    # transaction before a SELECT, so "read, check, then write" would not be
    # atomic. autocommit=False (Python 3.12+) makes every statement run inside
    # a real transaction, as on PostgreSQL. This must come AFTER the PRAGMAs
    # because the foreign_keys PRAGMA does nothing inside a transaction.
    dbapi_connection.autocommit = False


def create_db_engine(database_url: str, **engine_options: Any) -> Engine:
    """Create an engine with sensible settings for SQLite or PostgreSQL."""
    url = make_url(database_url)
    if url.get_backend_name() == "sqlite":
        engine = create_engine(
            url,
            # FastAPI runs sync endpoints in worker threads; allow that.
            connect_args={"check_same_thread": False},
            **engine_options,
        )
        event.listen(engine, "connect", _configure_sqlite_connection)
        return engine

    return create_engine(
        url,
        pool_pre_ping=True,  # replace connections the server has closed
        connect_args={"connect_timeout": 5},
        **engine_options,
    )


def init_db(database_url: str) -> None:
    """Create the app's engine and session factory (called at startup)."""
    global _engine, _session_factory
    dispose_db()
    _engine = create_db_engine(database_url)
    # expire_on_commit=False: objects stay readable after commit, which is
    # what you expect when returning them from an API endpoint.
    _session_factory = sessionmaker(bind=_engine, expire_on_commit=False)


def dispose_db() -> None:
    """Close every pooled connection (called at shutdown)."""
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None


def get_engine() -> Engine:
    if _engine is None:
        raise RuntimeError("Database is not initialised; call init_db() first")
    return _engine


def get_db_session() -> Iterator[Session]:
    """FastAPI dependency: one session per request, always closed afterwards.

    Services decide when to ``commit()``. If a request fails before that,
    closing the session rolls back anything that was not committed.
    """
    if _session_factory is None:
        raise RuntimeError("Database is not initialised; call init_db() first")
    session = _session_factory()
    try:
        yield session
    finally:
        session.close()


# The same session outside FastAPI routes: ``with session_scope() as session:``
session_scope = contextmanager(get_db_session)


def begin_change(session: Session) -> None:
    """Start the transaction of a change. Call it before adding or editing objects.

    Only SQLite needs this. There, a transaction that has already read something
    (the login check reads the user) cannot start to write once somebody else has
    written: it fails at once with "database is locked", and the user would see a
    500. Taking the write lock first makes the writers queue instead, for up to
    ``busy_timeout``. PostgreSQL handles this case itself.
    """
    if session.get_bind().dialect.name != "sqlite":
        return
    session.commit()  # ends the transaction that has only read
    session.execute(text("UPDATE users SET id = id WHERE 0"))  # no row; takes the write lock
    session.expire_all()  # read again what may have changed while waiting


def check_database_connection() -> bool:
    """Return True if a trivial query succeeds. Never raises."""
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
    except (SQLAlchemyError, RuntimeError):
        # The full reason goes to the log; callers only need yes or no.
        logger.warning("database connectivity check failed", exc_info=True)
        return False
    return True
