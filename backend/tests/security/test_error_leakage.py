"""Unexpected errors must not reveal internal details to the client."""

from fastapi.testclient import TestClient


def test_unhandled_exception_returns_generic_500(client_with_test_routes: TestClient) -> None:
    response = client_with_test_routes.get("/_test/crash")

    assert response.status_code == 500
    error = response.json()["error"]
    assert error["code"] == "internal_error"
    assert error["message"] == "Something went wrong on our side. Please try again."
    # The request id lets support find the full error in the server log.
    assert error["request_id"] == response.headers["X-Request-ID"]


def test_500_response_hides_exception_text_and_paths(client_with_test_routes: TestClient) -> None:
    body = client_with_test_routes.get("/_test/crash").text

    assert "hunter2" not in body
    assert "C:/secret" not in body
    assert "RuntimeError" not in body
    assert "Traceback" not in body


def test_validation_errors_do_not_echo_submitted_values(
    client_with_test_routes: TestClient,
) -> None:
    secret_looking_value = "tok_live_SHOULD_NOT_BE_ECHOED"
    response = client_with_test_routes.get(f"/_test/items/{secret_looking_value}")

    assert response.status_code == 422
    assert secret_looking_value not in response.text
