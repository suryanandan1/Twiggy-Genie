"""Only explicitly configured origins may call the API from a browser."""

from fastapi.testclient import TestClient

ALLOWED_TEST_ORIGIN = "http://localhost:5173"  # same origin the conftest fixtures allow

EVIL_ORIGIN = "https://evil.example.com"


def test_allowed_origin_receives_cors_header(client: TestClient) -> None:
    response = client.get("/health", headers={"Origin": ALLOWED_TEST_ORIGIN})
    assert response.headers["access-control-allow-origin"] == ALLOWED_TEST_ORIGIN


def test_unknown_origin_receives_no_cors_header(client: TestClient) -> None:
    response = client.get("/health", headers={"Origin": EVIL_ORIGIN})
    assert "access-control-allow-origin" not in response.headers


def test_preflight_from_allowed_origin_succeeds(client: TestClient) -> None:
    response = client.options(
        "/health",
        headers={"Origin": ALLOWED_TEST_ORIGIN, "Access-Control-Request-Method": "GET"},
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == ALLOWED_TEST_ORIGIN


def test_preflight_from_unknown_origin_is_rejected(client: TestClient) -> None:
    response = client.options(
        "/health",
        headers={"Origin": EVIL_ORIGIN, "Access-Control-Request-Method": "GET"},
    )
    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers


def test_credentialed_cors_is_disabled(client: TestClient) -> None:
    response = client.get("/health", headers={"Origin": ALLOWED_TEST_ORIGIN})
    assert "access-control-allow-credentials" not in response.headers


def test_browser_mcp_clients_on_an_allowed_origin_pass_the_preflight(client: TestClient) -> None:
    response = client.options(
        "/mcp",
        headers={
            "Origin": ALLOWED_TEST_ORIGIN,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type,mcp-protocol-version",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == ALLOWED_TEST_ORIGIN
