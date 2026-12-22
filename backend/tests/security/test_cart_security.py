"""Cart attacks: other users' carts, smuggled fields, forged ids and tokens."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api_support import bearer, error_code, register_token
from tests.cart_support import (
    JAIN_THALI,
    MASALA_DOSA,
    PEANUT_DOSA,
    add,
    clear,
    item_id,
    lines,
    ok,
    patch,
    remove,
    shopper,
    view,
)

# --- isolation ------------------------------------------------------------------


def test_users_cannot_touch_each_others_items(cat: TestClient) -> None:
    alice, bob = shopper(cat), shopper(cat)
    alice_cart = ok(add(cat, alice, MASALA_DOSA, 2))
    ok(add(cat, bob, JAIN_THALI, 1))  # Bob has a cart of his own, too
    alice_line = item_id(alice_cart, MASALA_DOSA)
    for response in (
        patch(cat, bob, alice_line, quantity=50),
        patch(cat, bob, alice_line, delta=-1),
        patch(cat, bob, alice_line, dish_id=JAIN_THALI),
        remove(cat, bob, alice_line),
    ):
        assert response.status_code == 404
        assert error_code(response) == "cart_item_not_found"  # same as a missing id
    after = view(cat, alice)
    assert after["items"] == alice_cart["items"]
    assert after["version"] == alice_cart["version"]


def test_users_see_and_clear_only_their_own_cart(cat: TestClient) -> None:
    alice, bob = shopper(cat), shopper(cat)
    alice_cart = ok(add(cat, alice, MASALA_DOSA, 2))
    bob_cart = view(cat, bob)
    assert bob_cart["id"] != alice_cart["id"]
    assert bob_cart["items"] == []
    ok(clear(cat, bob))
    assert lines(view(cat, alice)) == {MASALA_DOSA: 2}


def test_each_users_own_rules_apply(cat: TestClient) -> None:
    allergic, other = shopper(cat, allergens=["peanuts"]), shopper(cat)
    assert error_code(add(cat, allergic, PEANUT_DOSA)) == "allergen_not_allowed"
    assert lines(ok(add(cat, other, PEANUT_DOSA))) == {PEANUT_DOSA: 1}


def test_password_users_and_eval_users_both_work(cat: TestClient) -> None:
    token = register_token(cat)
    response = add(cat, token, MASALA_DOSA)
    # A new account has no address yet, so it cannot have food delivered.
    assert response.status_code == 422
    assert error_code(response) == "delivery_address_required"
    assert view(cat, token)["items"] == []
    assert (
        cat.patch("/api/profile", json={"city": "Bengaluru"}, headers=bearer(token)).status_code
        == 200
    )
    assert lines(ok(add(cat, token, MASALA_DOSA))) == {MASALA_DOSA: 1}


def test_responses_do_not_reveal_owner_details(cat: TestClient) -> None:
    cart = ok(add(cat, shopper(cat), MASALA_DOSA))
    text = str(cart)
    for secret in ("user_id", "added_by", "email", "token", "password", "lat", "lng"):
        assert secret not in text, secret


# --- smuggled fields ---------------------------------------------------------------


@pytest.mark.parametrize(
    "extra",
    [
        {"user_id": "00000000-0000-0000-0000-000000000000"},
        {"cart_id": "00000000-0000-0000-0000-000000000000"},
        {"restaurant_id": "R804"},
        {"price": 1},
        {"unit_price_paise": 1},
        {"total_paise": 1},
        {"budget": 100_000},
        {"allow_over_budget": True},
        {"confirmed": True},
        {"version": 1},
        {"ignore_allergens": True},
        {"diet": "nonveg"},
    ],
)
def test_unknown_fields_are_refused(cat: TestClient, extra: dict[str, Any]) -> None:
    token = shopper(cat, diet="veg", allergens=["peanuts"], budget=300)
    cart = ok(add(cat, token, MASALA_DOSA))
    for response in (
        cat.post("/api/cart/items", json={"dish_id": MASALA_DOSA, **extra}, headers=bearer(token)),
        patch(cat, token, item_id(cart, MASALA_DOSA), quantity=2, **extra),
    ):
        assert response.status_code == 422
        assert error_code(response) == "validation_error"
    assert view(cat, token)["version"] == cart["version"]


def test_prices_always_come_from_the_menu(cat: TestClient) -> None:
    cart = ok(add(cat, shopper(cat), MASALA_DOSA, 2))
    assert cart["items"][0]["unit_price_paise"] == 12_000  # tests/catalog_support.py


# --- forged ids and tokens ------------------------------------------------------------


@pytest.mark.parametrize(
    "path_id", ["abc", "0", "-1", "1.5", "1%20OR%201=1", "99999999999999999999", "%00"]
)
def test_malformed_item_ids(cat: TestClient, path_id: str) -> None:
    token = shopper(cat)
    ok(add(cat, token, MASALA_DOSA))
    for method in ("PATCH", "DELETE"):
        response = cat.request(
            method, f"/api/cart/items/{path_id}", json={"quantity": 2}, headers=bearer(token)
        )
        assert response.status_code in (404, 422), (method, path_id, response.text)
    assert lines(view(cat, token)) == {MASALA_DOSA: 1}


@pytest.mark.parametrize(
    "dish_id",
    ["D8001' OR '1'='1", "../D8001", "D8001\x00", "<script>", "D8001; DELETE FROM carts", "R801"],
)
def test_malformed_dish_ids(cat: TestClient, dish_id: str) -> None:
    token = shopper(cat)
    response = cat.post("/api/cart/items", json={"dish_id": dish_id}, headers=bearer(token))
    assert response.status_code in (404, 422), response.text
    assert view(cat, token)["items"] == []


def test_bad_and_revoked_tokens(cat: TestClient) -> None:
    for header in ("Bearer nonsense", "Basic dXNlcjpwYXNz", "Bearer "):
        response = cat.get("/api/cart", headers={"Authorization": header})
        assert response.status_code == 401
    token = shopper(cat)
    ok(add(cat, token, MASALA_DOSA))
    assert cat.post("/api/auth/logout", headers=bearer(token)).status_code == 204
    assert add(cat, token, MASALA_DOSA).status_code == 401
    assert cat.get("/api/cart", headers=bearer(token)).status_code == 401
