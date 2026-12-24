"""Shared pytest setup and fixtures.

The test environment is configured at the top of this file, BEFORE any app
code is imported:

- ``APP_ENV=test``.
- The database is ``TEST_DATABASE_URL`` when that variable is set (CI sets it
  to a PostgreSQL database). Otherwise it is a fresh SQLite file in a
  temporary folder that is deleted when the test run ends.
- Your local ``.env`` file is ignored: fixtures build ``Settings`` with
  ``_env_file=None``.
"""

import os
import shutil
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

_TEMP_DIR = Path(tempfile.mkdtemp(prefix="twiggy-tests-"))
TEST_DATABASE_URL = (
    os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{(_TEMP_DIR / 'test.db').as_posix()}"
)

os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ["LOG_LEVEL"] = "WARNING"

import pytest  # noqa: E402  (imports must come after the environment setup)
from alembic import command  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import Engine  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core.config import Settings  # noqa: E402
from app.core.errors import AppError  # noqa: E402
from app.db.migrations import alembic_config  # noqa: E402
from app.db.session import create_db_engine, dispose_db  # noqa: E402
from app.main import create_app  # noqa: E402

ALLOWED_TEST_ORIGIN = "http://localhost:5173"


@pytest.fixture
def test_database_url() -> str:
    return TEST_DATABASE_URL


@pytest.fixture
def make_settings() -> Callable[..., Settings]:
    """Build test Settings; keyword arguments override the test defaults."""

    def _make(**overrides: Any) -> Settings:
        values: dict[str, Any] = {
            "app_env": "test",
            "database_url": TEST_DATABASE_URL,
            "log_level": "WARNING",
            "cors_origins": [ALLOWED_TEST_ORIGIN],
        }
        values.update(overrides)
        return Settings(_env_file=None, **values)  # type: ignore[call-arg]

    return _make


@pytest.fixture
def settings(make_settings: Callable[..., Settings]) -> Settings:
    return make_settings()


@pytest.fixture
def app(settings: Settings) -> FastAPI:
    return create_app(settings)


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    # "with" runs the app's lifespan (startup and shutdown), like a real server.
    # raise_server_exceptions=False lets us assert on real 500 responses.
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture
def client_with_test_routes(app: FastAPI) -> Iterator[TestClient]:
    """A client whose app has extra routes that fail in controlled ways."""

    @app.get("/_test/items/{item_id}")
    def read_item(item_id: int) -> dict[str, int]:
        return {"item_id": item_id}

    @app.get("/_test/app-error")
    def raise_app_error() -> None:
        raise AppError("This restaurant is closed.", code="restaurant_closed", status_code=409)

    @app.get("/_test/crash")
    def crash() -> None:
        raise RuntimeError("internal detail: db password=hunter2 at C:/secret/path.py")

    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def migrated_engine() -> Iterator[Engine]:
    """The test database, emptied and migrated to the latest schema ONCE per
    test run (downgrade to base, then upgrade to head). Only ever points at
    the test database: TEST_DATABASE_URL or a temporary SQLite file."""
    config = alembic_config(TEST_DATABASE_URL)
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    engine = create_db_engine(TEST_DATABASE_URL)
    yield engine
    engine.dispose()


@pytest.fixture
def db_session(migrated_engine: Engine) -> Iterator[Session]:
    """A session whose work is ALWAYS rolled back after the test.

    The test runs inside an outer transaction. ``session.commit()`` and
    ``session.begin_nested()`` only create/release SAVEPOINTs inside it, so
    tests may commit, and may expect IntegrityErrors inside
    ``with session.begin_nested():``, without leaving data behind.
    """
    connection = migrated_engine.connect()
    transaction = connection.begin()
    session = Session(
        bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False
    )
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture
def served_catalog(migrated_engine: Engine) -> Iterator[dict[str, tuple[float, float]]]:
    """COMMITS a small catalogue for API tests, and removes it afterwards.

    API tests go through the real app, whose own sessions commit, so the
    rolled-back ``db_session`` trick cannot be used. This fixture inserts the
    restaurants below, yields each served city's expected reference point
    (the mean of its restaurants' coordinates, policy P05), and afterwards
    deletes every user (profiles, allergens and addresses cascade) and these
    restaurants, so other tests still see an empty database.

    Pune deliberately has NO restaurant: it is a valid city that is not served.
    """
    from sqlalchemy import delete

    from app.models import Restaurant, User
    from tests.api_support import API_TEST_RESTAURANTS, expected_reference_points
    from tests.db_factory import add_restaurant

    with Session(migrated_engine) as session:
        for restaurant_id, city, lat, lng in API_TEST_RESTAURANTS:
            add_restaurant(session, restaurant_id, city=city, lat=lat, lng=lng)
        session.commit()
    try:
        yield expected_reference_points()
    finally:
        from tests.order_support import purge_order_history

        purge_order_history(migrated_engine)  # orders block deleting their users
        with Session(migrated_engine) as session:
            session.execute(delete(User))
            ids = [row[0] for row in API_TEST_RESTAURANTS]
            session.execute(delete(Restaurant).where(Restaurant.id.in_(ids)))
            session.commit()


@pytest.fixture
def api(served_catalog: dict[str, tuple[float, float]], client: TestClient) -> TestClient:
    """A test client for the real app, with the test catalogue committed."""
    return client


@pytest.fixture
def catalog(migrated_engine: Engine) -> Iterator[None]:
    """COMMITS the Phase 5 test catalogue (tests/catalog_support.py) and
    removes it, and every user, afterwards."""
    from sqlalchemy import delete

    from app.models import Dish, Restaurant, User
    from tests.catalog_support import DISH_IDS, RESTAURANT_IDS, add_test_catalog

    with Session(migrated_engine) as session:
        add_test_catalog(session)
        session.commit()
    try:
        yield
    finally:
        from tests.order_support import purge_order_history

        purge_order_history(migrated_engine)  # orders block deleting their users
        with Session(migrated_engine) as session:
            session.execute(delete(User))
            session.execute(delete(Dish).where(Dish.id.in_(DISH_IDS)))  # allergens cascade
            session.execute(delete(Restaurant).where(Restaurant.id.in_(RESTAURANT_IDS)))
            session.commit()


@pytest.fixture
def set_now(app: FastAPI) -> Callable[[Any], None]:
    """Freeze the app's clock: ``set_now(ist(23, 30))``. Starts at 13:00 IST."""
    from app.api.deps import get_now
    from tests.catalog_support import AT_LUNCH

    def _set(moment: Any) -> None:
        app.dependency_overrides[get_now] = lambda: moment

    _set(AT_LUNCH)
    return _set


@pytest.fixture
def cat(catalog: None, set_now: Callable[[Any], None], client: TestClient) -> TestClient:
    """A client with the Phase 5 catalogue committed and the clock at 13:00 IST."""
    return client


@pytest.fixture
def mcp_url(catalog: None, set_now: Callable[[Any], None], app: FastAPI) -> Iterator[str]:
    """The real app on a real local port (Phase 7), with the Phase 5 catalogue
    and the clock at 13:00 IST. Do not combine it with ``client``."""
    from tests.mcp_support import live_server

    with live_server(app) as url:
        yield url


@pytest.fixture
def rest(mcp_url: str) -> Iterator[Any]:
    """REST calls to the same live server; works with the tests/*_support helpers."""
    import httpx2

    from tests.mcp_support import NO_TLS

    with httpx2.Client(base_url=mcp_url, timeout=30, verify=NO_TLS) as http:
        yield http


@pytest.fixture
def agent(
    catalog: None, make_settings: Callable[..., Settings], monkeypatch: pytest.MonkeyPatch
) -> Iterator[Any]:
    """The ordering agent on a live server with a SCRIPTED model (Phase 8).

    Only the language model is replaced. The agent still reaches /mcp over real HTTP with
    the official MCP client and the user's own token. Clock: 13:00 IST.
    """
    import httpx2

    from tests.agent_support import AgentLab, free_port
    from tests.mcp_support import NO_TLS, live_server

    # Loading the TLS trust store costs 0.35 s per client; these use plain http.
    real_client = httpx2.AsyncClient
    monkeypatch.setattr(
        "app.agent.mcp_gateway.httpx2.AsyncClient",
        lambda **options: real_client(**{"verify": NO_TLS, **options}),
    )
    port = free_port()
    lab = AgentLab(make_settings(mcp_internal_url=f"http://127.0.0.1:{port}/mcp"))
    with (
        live_server(lab.app, port) as url,
        httpx2.Client(base_url=url, timeout=60, verify=NO_TLS) as http,
    ):
        lab.http = http
        yield lab


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    dispose_db()
    shutil.rmtree(_TEMP_DIR, ignore_errors=True)
