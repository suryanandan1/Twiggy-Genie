from collections.abc import Callable
from pathlib import Path

from fastapi.testclient import TestClient

from app import __version__
from app.core.config import Settings
from app.main import create_app


def test_health_returns_ok(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "twiggy-genie-backend",
        "version": __version__,
    }


def test_ready_reports_database_ok(client: TestClient) -> None:
    response = client.get("/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "checks": {"database": "ok"}}


def test_ready_returns_503_when_database_is_unreachable(
    make_settings: Callable[..., Settings], tmp_path: Path
) -> None:
    # A SQLite file inside a folder that does not exist cannot be opened.
    unreachable = (tmp_path / "missing-folder" / "db.sqlite").as_posix()
    app = create_app(make_settings(database_url=f"sqlite:///{unreachable}"))

    with TestClient(app) as client:
        ready = client.get("/ready")
        health = client.get("/health")

    assert ready.status_code == 503
    assert ready.json() == {"status": "not_ready", "checks": {"database": "unavailable"}}
    # Liveness must not depend on the database.
    assert health.status_code == 200


def test_every_response_has_a_request_id(client: TestClient) -> None:
    response = client.get("/health")
    request_id = response.headers.get("X-Request-ID")
    assert request_id is not None
    assert len(request_id) == 32  # uuid4 hex


def test_openapi_schema_lists_health_endpoints(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    assert "/health" in paths
    assert "/ready" in paths
