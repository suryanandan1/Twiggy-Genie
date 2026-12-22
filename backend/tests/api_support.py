"""Helpers for API tests (used with the ``api`` / ``served_catalog`` fixtures)."""

import itertools
from statistics import fmean
from typing import Any

from fastapi.testclient import TestClient
from httpx2 import Response

from app.domain.geography import City

# (id, city, lat, lng). Two restaurants in Bengaluru so the reference point is
# a real mean; none in Pune (a valid city with no restaurants).
API_TEST_RESTAURANTS: list[tuple[str, City, float, float]] = [
    ("T001", City.BENGALURU, 12.97000, 77.59000),
    ("T002", City.BENGALURU, 12.99001, 77.61003),
    ("T003", City.DELHI, 28.61000, 77.21000),
    ("T004", City.MUMBAI, 19.07000, 72.88000),
    ("T005", City.CHENNAI, 13.08000, 80.27000),
    ("T006", City.HYDERABAD, 17.39000, 78.49000),
]

# A password that passes every rule; tests that need a different one say so.
GOOD_PASSWORD = "correct horse battery staple"

_counter = itertools.count(1)


def expected_reference_points() -> dict[str, tuple[float, float]]:
    by_city: dict[str, list[tuple[float, float]]] = {}
    for _, city, lat, lng in API_TEST_RESTAURANTS:
        by_city.setdefault(city.value, []).append((lat, lng))
    return {
        city: (round(fmean(p[0] for p in points), 5), round(fmean(p[1] for p in points), 5))
        for city, points in by_city.items()
    }


def unique_email() -> str:
    return f"user{next(_counter)}@example.com"


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def register(client: TestClient, **overrides: Any) -> Response:
    body: dict[str, Any] = {
        "name": "Asha Rao",
        "email": unique_email(),
        "password": GOOD_PASSWORD,
    }
    body.update(overrides)
    return client.post("/api/auth/register", json=body)


def register_token(client: TestClient, **overrides: Any) -> str:
    response = register(client, **overrides)
    assert response.status_code == 201, response.text
    return response.json()["access_token"]


def eval_token(client: TestClient, **overrides: Any) -> str:
    body: dict[str, Any] = {
        "diet": "veg",
        "allergens": ["peanuts"],
        "city": "Gurugram",
        "budget": 500,
    }
    body.update(overrides)
    response = client.post("/api/eval/token", json=body)
    assert response.status_code == 200, response.text
    return response.json()["token"]


def error_code(response: Response) -> str:
    return response.json()["error"]["code"]
