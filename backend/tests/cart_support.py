"""Helpers for the Phase 6 cart tests (they use the Phase 5 test catalogue,
tests/catalog_support.py, through the ``cat`` fixture: clock at 13:00 IST).

Useful facts about that catalogue, seen from the Bengaluru reference point:
R801 "Spice Route" is 5.071 km away (16 min, delivery fee Rs 46), open
10:00-23:00. R802 is open 18:00-02:00, R803 has is_open=false and R804 is
13.663 km away (fee Rs 102).
"""

from typing import Any

from fastapi.testclient import TestClient
from httpx2 import Response

from tests.api_support import bearer, eval_token

MASALA_DOSA = "D8001"  # R801, veg, dairy, Rs 120, prep 12
PEANUT_DOSA = "D8002"  # R801, veg, peanut, Rs 150
JAIN_THALI = "D8003"  # R801, jain, no allergens, Rs 250, prep 20
EGG_DOSA = "D8004"  # R801, egg, Rs 140
CHICKEN = "D8005"  # R801, nonveg, Rs 320, prep 25
IDLI_UNAVAILABLE = "D8006"  # R801, is_available=false
EXPRESS_THALI = "D8007"  # R801, veg, Rs 400, prep 5
NIGHT_BIRYANI = "D8011"  # R802 (18:00-02:00), veg, Rs 220
CLOSED_KITCHEN_DISH = "D8021"  # R803, is_open=false
DAL_TADKA = "D8031"  # R804 (13.663 km), veg, Rs 150
MYSTERY_CURRY = "D8032"  # R804, unknown veg type AND unknown allergens
CHOLE_BHATURE = "D8101"  # Delhi
VADA_PAV = "D8201"  # Mumbai


def shopper(client: TestClient, **profile: Any) -> str:
    """An eval user in Bengaluru: nonveg, no allergies, no budget unless given."""
    body: dict[str, Any] = {"diet": "nonveg", "allergens": [], "city": "Bengaluru", "budget": None}
    body.update(profile)
    return eval_token(client, **body)


def _headers(token: str, key: str | None) -> dict[str, str]:
    headers = bearer(token)
    if key is not None:
        headers["Idempotency-Key"] = key
    return headers


def add(
    client: TestClient, token: str, dish_id: str, quantity: int = 1, key: str | None = None
) -> Response:
    return client.post(
        "/api/cart/items",
        json={"dish_id": dish_id, "quantity": quantity},
        headers=_headers(token, key),
    )


def patch(
    client: TestClient, token: str, item_id: int, key: str | None = None, **body: Any
) -> Response:
    return client.patch(f"/api/cart/items/{item_id}", json=body, headers=_headers(token, key))


def remove(client: TestClient, token: str, item_id: int, key: str | None = None) -> Response:
    return client.delete(f"/api/cart/items/{item_id}", headers=_headers(token, key))


def clear(client: TestClient, token: str, key: str | None = None) -> Response:
    return client.delete("/api/cart", headers=_headers(token, key))


def view(client: TestClient, token: str) -> dict:
    response = client.get("/api/cart", headers=bearer(token))
    assert response.status_code == 200, response.text
    return response.json()


def ok(response: Response) -> dict:
    assert response.status_code == 200, response.text
    return response.json()


def lines(cart: dict) -> dict[str, int]:
    """{dish_id: quantity}"""
    return {item["dish_id"]: item["quantity"] for item in cart["items"]}


def item_id(cart: dict, dish_id: str) -> int:
    return next(item["id"] for item in cart["items"] if item["dish_id"] == dish_id)
