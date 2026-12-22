"""Every error uses the same JSON shape: {"error": {"code", "message", ...}}."""

from fastapi.testclient import TestClient


def test_unknown_route_returns_not_found_error(client: TestClient) -> None:
    response = client.get("/no-such-route")

    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "not_found"
    assert error["request_id"] == response.headers["X-Request-ID"]


def test_wrong_method_returns_method_not_allowed(client: TestClient) -> None:
    response = client.post("/health")

    assert response.status_code == 405
    assert response.json()["error"]["code"] == "method_not_allowed"


def test_validation_error_lists_the_failing_field(client_with_test_routes: TestClient) -> None:
    response = client_with_test_routes.get("/_test/items/not-a-number")

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert error["details"][0]["field"] == "path.item_id"
    assert set(error["details"][0]) == {"field", "message", "type"}


def test_app_error_uses_its_own_code_and_status(client_with_test_routes: TestClient) -> None:
    response = client_with_test_routes.get("/_test/app-error")

    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "restaurant_closed"
    assert error["message"] == "This restaurant is closed."


def test_successful_test_route_still_works(client_with_test_routes: TestClient) -> None:
    response = client_with_test_routes.get("/_test/items/7")
    assert response.status_code == 200
    assert response.json() == {"item_id": 7}
