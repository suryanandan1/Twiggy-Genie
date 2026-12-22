"""Client-supplied request ids are accepted only when they are safe to log."""

import re

import pytest
from fastapi.testclient import TestClient

GENERATED_ID = re.compile(r"^[0-9a-f]{32}$")


def test_safe_client_request_id_is_echoed(client: TestClient) -> None:
    response = client.get("/health", headers={"X-Request-ID": "trace-abc_123.v2"})
    assert response.headers["X-Request-ID"] == "trace-abc_123.v2"


@pytest.mark.parametrize(
    "unsafe_id",
    [
        "a" * 65,  # too long
        "<script>alert(1)</script>",  # markup
        "id with spaces",
        "id;rm -rf /",
    ],
)
def test_unsafe_client_request_id_is_replaced(client: TestClient, unsafe_id: str) -> None:
    response = client.get("/health", headers={"X-Request-ID": unsafe_id})
    returned = response.headers["X-Request-ID"]
    assert returned != unsafe_id
    assert GENERATED_ID.fullmatch(returned)
