"""GET and PATCH /api/profile, end to end."""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.models import DeliveryAddress, UserAllergen
from tests.api_support import bearer, error_code, register_token


@pytest.fixture
def token(api: TestClient) -> str:
    return register_token(api, name="Ravi", city="Bengaluru")


def _patch(api: TestClient, token: str, **body: Any) -> Any:
    return api.patch("/api/profile", headers=bearer(token), json=body)


def test_new_account_profile(api: TestClient, token: str, served_catalog: dict) -> None:
    response = api.get("/api/profile", headers=bearer(token))
    assert response.status_code == 200
    profile = response.json()
    assert profile["name"] == "Ravi"
    assert profile["diet"] is None  # not set means "ask", never "nonveg"
    assert profile["allergens"] == []
    assert profile["untracked_allergens"] == []
    assert profile["city"] == "Bengaluru"
    assert profile["default_budget"] is None
    address = profile["delivery_address"]
    assert (address["lat"], address["lng"]) == served_catalog["Bengaluru"]
    assert address["location_source"] == "city_reference"


def test_profile_without_city_has_no_address(api: TestClient) -> None:
    profile = api.get("/api/profile", headers=bearer(register_token(api))).json()
    assert profile["city"] is None
    assert profile["delivery_address"] is None


@pytest.mark.parametrize(
    ("given", "stored"),
    [
        ("veg", "veg"),
        ("jain", "jain"),
        ("eggetarian", "eggetarian"),
        ("nonveg", "nonveg"),
        ("Non-Vegetarian", "nonveg"),
        ("egg", "eggetarian"),
    ],
)
def test_all_four_diets_can_be_set(api: TestClient, token: str, given: str, stored: str) -> None:
    response = _patch(api, token, diet=given)
    assert response.status_code == 200
    assert response.json()["diet"] == stored


def test_allergens_are_normalised_and_replaced(
    api: TestClient, token: str, migrated_engine: Engine
) -> None:
    first = _patch(api, token, allergens=["Peanuts", "groundnut", "nuts", "fish"]).json()
    assert first["allergens"] == ["peanut", "tree_nut"]
    assert first["untracked_allergens"] == ["fish"]

    second = _patch(api, token, allergens=["peanut", "milk"]).json()
    assert second["allergens"] == ["dairy", "peanut"]
    assert second["untracked_allergens"] == []

    cleared = _patch(api, token, allergens=[]).json()
    assert cleared["allergens"] == []
    with Session(migrated_engine) as session:
        assert session.scalar(select(func.count()).select_from(UserAllergen)) == 0


def test_unknown_allergen_is_rejected_and_nothing_changes(api: TestClient, token: str) -> None:
    _patch(api, token, allergens=["peanut"])
    response = _patch(api, token, allergens=["peanut", "penauts"], diet="veg")
    assert response.status_code == 422
    profile = api.get("/api/profile", headers=bearer(token)).json()
    assert profile["allergens"] == ["peanut"]
    assert profile["diet"] is None


def test_budget_set_change_and_clear(api: TestClient, token: str) -> None:
    assert _patch(api, token, default_budget=500).json()["default_budget_paise"] == 50000
    assert _patch(api, token, default_budget=99.99).json()["default_budget"] == 99.99
    cleared = _patch(api, token, default_budget=None).json()
    assert cleared["default_budget"] is None
    assert cleared["default_budget_paise"] is None


@pytest.mark.parametrize("budget", [0, -100, 100_001, 12.345, "500", True])
def test_invalid_budget_is_rejected(api: TestClient, token: str, budget: Any) -> None:
    response = _patch(api, token, default_budget=budget)
    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["field"].endswith("default_budget")


def test_changing_city_moves_a_reference_address(
    api: TestClient, token: str, served_catalog: dict
) -> None:
    profile = _patch(api, token, city="Gurugram").json()
    assert profile["city"] == "Delhi"
    address = profile["delivery_address"]
    assert (address["city"], address["lat"], address["lng"]) == ("Delhi", *served_catalog["Delhi"])


def test_unknown_city_and_city_without_restaurants(api: TestClient, token: str) -> None:
    unknown = _patch(api, token, city="Kolkata")
    assert unknown.status_code == 422
    assert error_code(unknown) == "validation_error"
    not_served = _patch(api, token, city="Pune")
    assert not_served.status_code == 422
    assert error_code(not_served) == "city_not_served"
    assert api.get("/api/profile", headers=bearer(token)).json()["city"] == "Bengaluru"


def test_address_with_coordinates_in_the_city(api: TestClient, token: str) -> None:
    profile = _patch(
        api,
        token,
        address={"line1": "12 Brigade Road", "pincode": "560025", "lat": 12.9716, "lng": 77.6070},
    ).json()
    address = profile["delivery_address"]
    assert address["line1"] == "12 Brigade Road"
    assert address["location_source"] == "user_provided"
    assert (address["lat"], address["lng"]) == (12.9716, 77.607)


def test_address_far_from_the_city_is_rejected(api: TestClient, token: str) -> None:
    response = _patch(api, token, address={"line1": "Gateway", "lat": 18.92, "lng": 72.83})
    assert response.status_code == 422
    assert error_code(response) == "address_outside_city"


def test_address_without_coordinates_uses_the_reference_point(
    api: TestClient, token: str, served_catalog: dict
) -> None:
    address = _patch(api, token, address={"line1": "Flat 4, Indiranagar"}).json()[
        "delivery_address"
    ]
    assert address["line1"] == "Flat 4, Indiranagar"
    assert (address["lat"], address["lng"]) == served_catalog["Bengaluru"]
    assert address["location_source"] == "city_reference"


def test_city_change_with_a_hand_entered_address_needs_a_new_address(
    api: TestClient, token: str, served_catalog: dict
) -> None:
    _patch(api, token, address={"line1": "MG Road", "lat": 12.975, "lng": 77.605})
    refused = _patch(api, token, city="Mumbai")
    assert refused.status_code == 422
    assert error_code(refused) == "address_city_mismatch"

    reset = _patch(api, token, city="Mumbai", address=None).json()
    assert reset["city"] == "Mumbai"
    assert reset["delivery_address"]["location_source"] == "city_reference"
    assert (reset["delivery_address"]["lat"], reset["delivery_address"]["lng"]) == served_catalog[
        "Mumbai"
    ]

    moved = _patch(
        api, token, city="Chennai", address={"line1": "Marina", "lat": 13.05, "lng": 80.28}
    ).json()
    assert (moved["city"], moved["delivery_address"]["city"]) == ("Chennai", "Chennai")


def test_address_needs_a_city(api: TestClient) -> None:
    token = register_token(api)
    response = _patch(api, token, address={"line1": "Somewhere"})
    assert response.status_code == 422
    assert error_code(response) == "address_needs_city"


def test_exactly_one_address_per_user_is_kept(
    api: TestClient, token: str, migrated_engine: Engine
) -> None:
    _patch(api, token, address={"line1": "A"})
    _patch(api, token, address={"line1": "B"})
    _patch(api, token, city="Delhi", address=None)
    with Session(migrated_engine) as session:
        assert session.scalar(select(func.count()).select_from(DeliveryAddress)) == 1


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"name": None},
        {"diet": None},
        {"user_id": "00000000-0000-0000-0000-000000000000"},
        {"email": "other@example.com"},
        {"account_type": "registered"},
        {"diet": "vegan"},
        {"address": {"line1": "x", "lat": 12.9}},
    ],
)
def test_invalid_profile_modifications_are_rejected(
    api: TestClient, token: str, body: dict[str, Any]
) -> None:
    response = _patch(api, token, **body)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_profile_requires_authentication(api: TestClient) -> None:
    assert api.get("/api/profile").status_code == 401
    assert api.patch("/api/profile", json={"diet": "veg"}).status_code == 401


@pytest.fixture
def empty_catalog_client(client: TestClient, migrated_engine: Engine) -> Iterator[TestClient]:
    yield client
    from sqlalchemy import delete

    from app.models import User

    with Session(migrated_engine) as session:
        session.execute(delete(User))
        session.commit()


def test_city_cannot_be_checked_without_a_catalogue(empty_catalog_client: TestClient) -> None:
    token = register_token(empty_catalog_client)
    response = _patch(empty_catalog_client, token, city="Delhi")
    assert response.status_code == 503
    assert error_code(response) == "catalog_unavailable"
