"""The cart endpoints (/api/cart) against a real database.

Catalogue and clock: tests/catalog_support.py through ``cat`` (13:00 IST).
Shopper: an eval user in Bengaluru (tests/cart_support.py).
"""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api_support import bearer, error_code
from tests.cart_support import (
    CHICKEN,
    CHOLE_BHATURE,
    CLOSED_KITCHEN_DISH,
    DAL_TADKA,
    EGG_DOSA,
    EXPRESS_THALI,
    IDLI_UNAVAILABLE,
    JAIN_THALI,
    MASALA_DOSA,
    MYSTERY_CURRY,
    NIGHT_BIRYANI,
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
from tests.catalog_support import ist

# --- reading and creating the cart ---------------------------------------------


def test_cart_needs_a_login(cat: TestClient) -> None:
    for method, path in (
        ("GET", "/api/cart"),
        ("POST", "/api/cart/items"),
        ("PATCH", "/api/cart/items/1"),
        ("DELETE", "/api/cart/items/1"),
        ("DELETE", "/api/cart"),
    ):
        response = cat.request(method, path, json={"dish_id": MASALA_DOSA})
        assert response.status_code == 401, (method, path)


def test_first_read_creates_one_empty_cart(cat: TestClient) -> None:
    token = shopper(cat)
    first = view(cat, token)
    assert first["items"] == []
    assert first["restaurant"] is None
    assert first["version"] == 1
    assert first["pricing"]["total_paise"] == 0
    assert first["pricing"]["delivery_fee_paise"] == 0
    assert first["eta"] is None
    assert first["ready_for_checkout"] is False
    assert first["issues"] == []
    second = view(cat, token)
    assert second["id"] == first["id"]
    assert second["version"] == 1  # reading never changes the version


# --- add, increase, set, decrease, remove, clear ---------------------------------


def test_add_a_dish(cat: TestClient) -> None:
    token = shopper(cat)
    cart = ok(add(cat, token, MASALA_DOSA, 2))
    assert lines(cart) == {MASALA_DOSA: 2}
    assert cart["restaurant"]["id"] == "R801"
    assert cart["restaurant"]["availability"]["accepting_orders"] is True
    item = cart["items"][0]
    assert item["name"] == "Masala Dosa"
    assert (item["unit_price"], item["unit_price_paise"]) == (120.0, 12_000)
    assert (item["line_total"], item["line_total_paise"]) == (240.0, 24_000)
    assert item["allergens"] == ["dairy"]
    assert item["issues"] == []
    assert cart["line_count"] == 1
    assert cart["item_count"] == 2
    assert cart["ready_for_checkout"] is True


def test_adding_the_same_dish_increases_its_quantity(cat: TestClient) -> None:
    token = shopper(cat)
    ok(add(cat, token, MASALA_DOSA, 2))
    cart = ok(add(cat, token, "d8001", 3))  # lower-case id accepted
    assert lines(cart) == {MASALA_DOSA: 5}
    assert cart["line_count"] == 1


def test_set_increase_and_decrease_quantity(cat: TestClient) -> None:
    token = shopper(cat)
    line = item_id(ok(add(cat, token, MASALA_DOSA, 2)), MASALA_DOSA)
    assert lines(ok(patch(cat, token, line, quantity=7))) == {MASALA_DOSA: 7}
    assert lines(ok(patch(cat, token, line, delta=2))) == {MASALA_DOSA: 9}
    assert lines(ok(patch(cat, token, line, delta=-4))) == {MASALA_DOSA: 5}
    assert lines(ok(patch(cat, token, line, quantity=1))) == {MASALA_DOSA: 1}


def test_decreasing_to_zero_removes_the_line(cat: TestClient) -> None:
    token = shopper(cat)
    ok(add(cat, token, JAIN_THALI))
    cart = ok(add(cat, token, MASALA_DOSA, 2))
    cart = ok(patch(cat, token, item_id(cart, MASALA_DOSA), delta=-2))
    assert lines(cart) == {JAIN_THALI: 1}


def test_remove_an_item(cat: TestClient) -> None:
    token = shopper(cat)
    ok(add(cat, token, MASALA_DOSA))
    cart = ok(add(cat, token, JAIN_THALI))
    cart = ok(remove(cat, token, item_id(cart, MASALA_DOSA)))
    assert lines(cart) == {JAIN_THALI: 1}
    assert cart["restaurant"]["id"] == "R801"
    cart = ok(remove(cat, token, item_id(cart, JAIN_THALI)))
    assert cart["items"] == []
    assert cart["restaurant"] is None  # an empty cart belongs to no restaurant
    assert cart["pricing"]["total_paise"] == 0


def test_clear_the_cart(cat: TestClient) -> None:
    token = shopper(cat)
    ok(add(cat, token, MASALA_DOSA, 3))
    before = ok(add(cat, token, CHICKEN))
    cart = ok(clear(cat, token))
    assert cart["id"] == before["id"]  # the same cart, emptied
    assert cart["items"] == []
    assert cart["restaurant"] is None
    assert cart["version"] == before["version"] + 1
    # A new restaurant can be chosen after clearing.
    assert ok(add(cat, token, DAL_TADKA))["restaurant"]["id"] == "R804"


def test_unknown_item_and_dish(cat: TestClient) -> None:
    token = shopper(cat)
    ok(add(cat, token, MASALA_DOSA))
    for response, code in (
        (patch(cat, token, 999_999, quantity=2), "cart_item_not_found"),
        (remove(cat, token, 999_999), "cart_item_not_found"),
        (add(cat, token, "D9999"), "dish_not_found"),
    ):
        assert response.status_code == 404
        assert error_code(response) == code


# --- replace -----------------------------------------------------------------------


def test_replace_keeps_the_line_and_its_quantity(cat: TestClient) -> None:
    token = shopper(cat)
    cart = ok(add(cat, token, MASALA_DOSA, 2))
    line = item_id(cart, MASALA_DOSA)
    cart = ok(patch(cat, token, line, dish_id=EGG_DOSA))
    assert lines(cart) == {EGG_DOSA: 2}
    assert cart["items"][0]["id"] == line  # same line, new dish
    cart = ok(patch(cat, token, line, dish_id=JAIN_THALI, quantity=1))
    assert lines(cart) == {JAIN_THALI: 1}


def test_replace_with_a_dish_already_in_the_cart_merges_the_lines(cat: TestClient) -> None:
    token = shopper(cat)
    ok(add(cat, token, MASALA_DOSA, 2))
    cart = ok(add(cat, token, EXPRESS_THALI))
    cart = ok(patch(cat, token, item_id(cart, EXPRESS_THALI), dish_id=MASALA_DOSA))
    assert lines(cart) == {MASALA_DOSA: 3}


def test_replacing_the_only_line_can_switch_restaurant(cat: TestClient) -> None:
    token = shopper(cat)
    cart = ok(add(cat, token, MASALA_DOSA, 2))
    cart = ok(patch(cat, token, item_id(cart, MASALA_DOSA), dish_id=DAL_TADKA))
    assert lines(cart) == {DAL_TADKA: 2}
    assert cart["restaurant"]["id"] == "R804"


def test_replace_cannot_mix_restaurants(cat: TestClient) -> None:
    token = shopper(cat)
    ok(add(cat, token, MASALA_DOSA))
    cart = ok(add(cat, token, JAIN_THALI))
    response = patch(cat, token, item_id(cart, JAIN_THALI), dish_id=DAL_TADKA)
    assert response.status_code == 409
    assert error_code(response) == "cart_has_other_restaurant"
    assert lines(view(cat, token)) == {MASALA_DOSA: 1, JAIN_THALI: 1}


@pytest.mark.parametrize(
    ("profile", "new_dish", "status", "code"),
    [
        ({"allergens": ["peanuts"]}, PEANUT_DOSA, 422, "allergen_not_allowed"),
        ({"diet": "veg"}, CHICKEN, 422, "diet_not_allowed"),
        ({}, NIGHT_BIRYANI, 409, "restaurant_closed"),  # also another restaurant
        ({}, IDLI_UNAVAILABLE, 409, "dish_unavailable"),
        ({}, CHOLE_BHATURE, 422, "outside_delivery_city"),
        ({"budget": 300}, EXPRESS_THALI, 422, "budget_exceeded"),
        ({}, "D9999", 404, "dish_not_found"),
    ],
)
def test_invalid_replacement_keeps_the_original_item(
    cat: TestClient, profile: dict, new_dish: str, status: int, code: str
) -> None:
    token = shopper(cat, **profile)
    before = ok(add(cat, token, MASALA_DOSA, 2))
    response = patch(cat, token, item_id(before, MASALA_DOSA), dish_id=new_dish)
    assert response.status_code == status, response.text
    assert error_code(response) == code
    after = view(cat, token)
    assert after["items"] == before["items"]  # same line id, dish and quantity
    assert after["version"] == before["version"]
    assert after["pricing"] == before["pricing"]


# --- quantity bounds -----------------------------------------------------------------


@pytest.mark.parametrize("quantity", [0, -1, 51, "2", 2.5, True, None])
def test_invalid_requested_quantity(cat: TestClient, quantity: Any) -> None:
    token = shopper(cat)
    response = cat.post(
        "/api/cart/items", json={"dish_id": MASALA_DOSA, "quantity": quantity},
        headers=bearer(token),
    )  # fmt: skip
    assert response.status_code == 422
    assert error_code(response) == "validation_error"


def test_line_quantity_cannot_pass_fifty(cat: TestClient) -> None:
    token = shopper(cat)
    cart = ok(add(cat, token, MASALA_DOSA, 30))
    for response in (
        add(cat, token, MASALA_DOSA, 21),
        patch(cat, token, item_id(cart, MASALA_DOSA), delta=21),
    ):
        assert response.status_code == 422
        assert error_code(response) == "quantity_out_of_range"
    assert lines(ok(add(cat, token, MASALA_DOSA, 20))) == {MASALA_DOSA: 50}


def test_decrease_below_zero_is_refused(cat: TestClient) -> None:
    token = shopper(cat)
    cart = ok(add(cat, token, MASALA_DOSA, 2))
    response = patch(cat, token, item_id(cart, MASALA_DOSA), delta=-3)
    assert response.status_code == 422
    assert error_code(response) == "quantity_out_of_range"
    assert lines(view(cat, token)) == {MASALA_DOSA: 2}


@pytest.mark.parametrize(
    "body",
    [{}, {"delta": 0}, {"quantity": 2, "delta": 1}, {"quantity": 0}, {"price": 1}],
)
def test_invalid_update_bodies(cat: TestClient, body: dict) -> None:
    token = shopper(cat)
    cart = ok(add(cat, token, MASALA_DOSA))
    response = patch(cat, token, item_id(cart, MASALA_DOSA), **body)
    assert response.status_code == 422
    assert error_code(response) == "validation_error"


# --- diet and allergens --------------------------------------------------------------


@pytest.mark.parametrize(
    ("profile", "dish", "allowed"),
    [
        ({"diet": "veg"}, MASALA_DOSA, True),
        ({"diet": "veg"}, EGG_DOSA, False),
        ({"diet": "veg"}, CHICKEN, False),
        ({"diet": "jain"}, JAIN_THALI, True),
        ({"diet": "jain"}, MASALA_DOSA, False),
        ({"diet": "eggetarian"}, EGG_DOSA, True),
        ({"diet": "eggetarian"}, CHICKEN, False),
        ({"diet": "nonveg"}, CHICKEN, True),
        ({"diet": "nonveg"}, MYSTERY_CURRY, True),  # unknown veg type: nonveg only
        ({"diet": "veg"}, MYSTERY_CURRY, False),
    ],
)
def test_diet_rules(cat: TestClient, profile: dict, dish: str, allowed: bool) -> None:
    token = shopper(cat, **profile)
    response = add(cat, token, dish)
    if allowed:
        assert response.status_code == 200, response.text
    else:
        assert response.status_code == 422
        assert error_code(response) == "diet_not_allowed"
        assert view(cat, token)["items"] == []


@pytest.mark.parametrize(
    ("allergens", "dish", "message"),
    [
        (
            ["peanuts"],
            PEANUT_DOSA,
            "Peanut Chutney Dosa contains peanut, which your profile excludes.",
        ),
        (["milk"], MASALA_DOSA, "Masala Dosa contains dairy, which your profile excludes."),
        (["egg"], MYSTERY_CURRY, "Mystery Curry has no declared allergen information"),
        (["fish"], JAIN_THALI, "Your profile lists fish, which the menu data does not track"),
    ],
)
def test_allergen_rules(cat: TestClient, allergens: list, dish: str, message: str) -> None:
    token = shopper(cat, allergens=allergens)
    response = add(cat, token, dish)
    assert response.status_code == 422
    assert error_code(response) == "allergen_not_allowed"
    assert response.json()["error"]["message"].startswith(message)
    assert view(cat, token)["items"] == []


def test_dish_without_the_allergen_is_fine(cat: TestClient) -> None:
    token = shopper(cat, allergens=["peanuts"])
    assert lines(ok(add(cat, token, MASALA_DOSA))) == {MASALA_DOSA: 1}


def test_a_new_allergy_flags_the_cart_but_removal_still_works(cat: TestClient) -> None:
    token = shopper(cat)
    cart = ok(add(cat, token, MASALA_DOSA, 2))
    assert (
        cat.patch("/api/profile", json={"allergens": ["dairy"]}, headers=bearer(token)).status_code
        == 200
    )
    cart = view(cat, token)
    assert cart["ready_for_checkout"] is False
    assert [(i["code"], i["dish_id"]) for i in cart["issues"]] == [
        ("allergen_not_allowed", MASALA_DOSA)
    ]
    assert cart["items"][0]["issues"] == ["allergen_not_allowed"]
    line = item_id(cart, MASALA_DOSA)
    assert error_code(patch(cat, token, line, delta=1)) == "allergen_not_allowed"  # no more
    assert lines(ok(patch(cat, token, line, delta=-1))) == {MASALA_DOSA: 1}  # less is fine
    assert ok(remove(cat, token, line))["items"] == []


# --- restaurant open, dish available, city --------------------------------------------


def test_closed_restaurants_are_refused(cat: TestClient) -> None:
    token = shopper(cat)
    response = add(cat, token, NIGHT_BIRYANI)  # opens at 18:00
    assert response.status_code == 409
    assert error_code(response) == "restaurant_closed"
    assert response.json()["error"]["message"] == (
        "Night Owl Biryani is closed now; it opens at 18:00 IST."
    )
    response = add(cat, token, CLOSED_KITCHEN_DISH)  # is_open=false
    assert error_code(response) == "restaurant_closed"
    assert response.json()["error"]["message"] == "Closed Kitchen is not accepting orders."


def test_overnight_restaurant_after_it_opens(
    cat: TestClient, set_now: Callable[[Any], None]
) -> None:
    token = shopper(cat)
    set_now(ist(20, 0))
    cart = ok(add(cat, token, NIGHT_BIRYANI, 2))
    set_now(ist(1, 30, day=23))
    assert ok(patch(cat, token, item_id(cart, NIGHT_BIRYANI), delta=1))["ready_for_checkout"]
    set_now(ist(3, 0, day=23))  # closed again
    cart = view(cat, token)
    assert cart["ready_for_checkout"] is False
    assert cart["issues"][0]["code"] == "restaurant_closed"
    assert cart["restaurant"]["availability"]["status"] == "outside_opening_hours"
    line = item_id(cart, NIGHT_BIRYANI)
    assert error_code(patch(cat, token, line, delta=1)) == "restaurant_closed"
    assert lines(ok(patch(cat, token, line, delta=-1))) == {NIGHT_BIRYANI: 2}


def test_unavailable_dish_is_refused(cat: TestClient) -> None:
    response = add(cat, shopper(cat), IDLI_UNAVAILABLE)
    assert response.status_code == 409
    assert error_code(response) == "dish_unavailable"


def test_only_restaurants_in_the_delivery_city(cat: TestClient) -> None:
    token = shopper(cat)
    response = add(cat, token, CHOLE_BHATURE)
    assert response.status_code == 422
    assert error_code(response) == "outside_delivery_city"
    assert response.json()["error"]["message"] == (
        "Delhi Darbar is in Delhi, but your delivery address is in Bengaluru."
    )
    delhi = shopper(cat, city="Gurugram")
    assert error_code(add(cat, delhi, MASALA_DOSA)) == "outside_delivery_city"
    assert lines(ok(add(cat, delhi, CHOLE_BHATURE))) == {CHOLE_BHATURE: 1}


def test_moving_city_flags_the_cart(cat: TestClient) -> None:
    token = shopper(cat)
    ok(add(cat, token, MASALA_DOSA))
    assert (
        cat.patch("/api/profile", json={"city": "Mumbai"}, headers=bearer(token)).status_code == 200
    )
    cart = view(cat, token)
    assert [i["code"] for i in cart["issues"]] == ["outside_delivery_city"]
    assert cart["eta"] is None
    assert cart["pricing"]["delivery_fee_paise"] == 0
    assert cart["restaurant"]["delivery"]["in_your_city"] is False


def test_one_restaurant_per_cart(cat: TestClient) -> None:
    token = shopper(cat)
    ok(add(cat, token, MASALA_DOSA))
    response = add(cat, token, DAL_TADKA)
    assert response.status_code == 409
    assert error_code(response) == "cart_has_other_restaurant"
    assert "Spice Route" in response.json()["error"]["message"]
    assert lines(view(cat, token)) == {MASALA_DOSA: 1}


def test_checks_run_in_the_documented_order(cat: TestClient) -> None:
    # Closed AND unsuitable AND elsewhere: the restaurant check comes first.
    token = shopper(cat, diet="jain", allergens=["peanuts"], city="Gurugram")
    assert error_code(add(cat, token, NIGHT_BIRYANI)) == "restaurant_closed"
    # Unsuitable diet AND allergen AND other city: diet first.
    assert error_code(add(cat, token, PEANUT_DOSA)) == "diet_not_allowed"
    # Allowed food, wrong city.
    assert error_code(add(cat, token, JAIN_THALI)) == "outside_delivery_city"


# --- money -------------------------------------------------------------------------------


def test_money_is_exact(cat: TestClient) -> None:
    cart = ok(add(cat, shopper(cat), MASALA_DOSA, 2))
    pricing = cart["pricing"]
    assert pricing == {
        "currency": "INR",
        "subtotal": 240.0, "subtotal_paise": 24_000,
        "taxes": 12.0, "taxes_paise": 1_200,
        "delivery_fee": 46.0, "delivery_fee_paise": 4_600,
        "total": 298.0, "total_paise": 29_800,
        "fee_policy": {
            "tax": "5% GST on the food subtotal, rounded to the nearest paisa",
            "delivery": "₹25 for the first 3 km, then ₹7 for every started km",
            "tax_rate_percent": 5.0,
            "delivery_distance_km": 5.071,
        },
    }  # fmt: skip


def test_money_with_several_lines_and_rounding(cat: TestClient) -> None:
    token = shopper(cat)
    ok(add(cat, token, MASALA_DOSA, 3))  # 36,000
    ok(add(cat, token, EGG_DOSA, 1))  # 14,000
    cart = ok(add(cat, token, CHICKEN, 1))  # 32,000
    subtotal = 36_000 + 14_000 + 32_000
    assert cart["pricing"]["subtotal_paise"] == subtotal
    assert cart["pricing"]["taxes_paise"] == 4_100
    assert cart["pricing"]["total_paise"] == subtotal + 4_100 + 4_600
    assert sum(i["line_total_paise"] for i in cart["items"]) == subtotal


def test_delivery_fee_grows_with_distance(cat: TestClient) -> None:
    cart = ok(add(cat, shopper(cat), DAL_TADKA))  # 13.663 km
    assert cart["pricing"]["delivery_fee_paise"] == 10_200
    assert cart["pricing"]["total_paise"] == 15_000 + 750 + 10_200


def test_fee_policy_is_configurable(catalog: None, make_settings: Callable[..., Any]) -> None:
    from app.api.deps import get_now
    from app.main import create_app
    from tests.catalog_support import AT_LUNCH

    app = create_app(make_settings(tax_rate_basis_points=0, delivery_fee_base_paise=1_000,
                                   delivery_fee_per_km_paise=0))  # fmt: skip
    app.dependency_overrides[get_now] = lambda: AT_LUNCH
    with TestClient(app) as client:
        cart = ok(add(client, shopper(client), MASALA_DOSA))
    assert (cart["pricing"]["taxes_paise"], cart["pricing"]["delivery_fee_paise"]) == (0, 1_000)
    assert cart["pricing"]["total_paise"] == 13_000


def test_high_value_cart_is_flagged(cat: TestClient) -> None:
    token = shopper(cat)
    cart = ok(add(cat, token, EXPRESS_THALI, 4))  # 1,600 + 80 + 46 = 1,726
    assert cart["requires_high_value_confirmation"] is False
    cart = ok(add(cat, token, EXPRESS_THALI, 1))  # 2,000 + 100 + 46 = 2,146
    assert cart["pricing"]["total_paise"] == 214_600
    assert cart["requires_high_value_confirmation"] is True


# --- ETA ---------------------------------------------------------------------------------


def test_cart_eta(cat: TestClient) -> None:
    token = shopper(cat)
    cart = ok(add(cat, token, MASALA_DOSA, 2))
    assert cart["eta"] == {
        "prep_minutes": 12, "travel_minutes": 16, "distance_km": 5.071, "eta_minutes": 28,
        "estimated_delivery_at": "2026-12-22T13:28:00+05:30", "speed_kmh": 20.0,
        "portions_per_batch": 4,
    }  # fmt: skip
    cart = ok(add(cat, token, MASALA_DOSA, 4))  # 6 portions: 2 batches of 12 min
    assert (cart["eta"]["prep_minutes"], cart["eta"]["eta_minutes"]) == (24, 40)
    cart = ok(add(cat, token, CHICKEN, 1))  # parallel: max(24, 25)
    assert (cart["eta"]["prep_minutes"], cart["eta"]["eta_minutes"]) == (25, 41)


# --- budget ------------------------------------------------------------------------------


def test_budget_uses_the_complete_payable_total(cat: TestClient) -> None:
    token = shopper(cat, budget=300)
    cart = ok(add(cat, token, MASALA_DOSA, 2))  # 298.00 including GST and delivery
    assert cart["budget"] == {
        "limit": 300.0, "limit_paise": 30_000, "source": "profile_default_budget",
        "remaining": 2.0, "within_budget": True, "authorization_expires_at": None,
    }  # fmt: skip
    response = add(cat, token, MASALA_DOSA, 1)  # food 360 is over, and so is the total
    assert response.status_code == 422
    assert error_code(response) == "budget_exceeded"
    assert response.json()["error"]["message"] == (
        "The total would be ₹424.00 (food ₹360.00 + GST ₹18.00 + delivery ₹46.00), above "
        "your budget of ₹300.00. To spend more, raise your default budget in your profile, "
        "or explicitly authorize a budget for this order (PUT /api/cart/budget-authorization)."
    )
    after = view(cat, token)
    assert (lines(after), after["version"]) == ({MASALA_DOSA: 2}, cart["version"])


def test_food_under_budget_but_total_over_is_refused(cat: TestClient) -> None:
    # Rs 280 of food fits a Rs 300 budget, but with GST and delivery it is Rs 340.
    token = shopper(cat, budget=300)
    ok(add(cat, token, MASALA_DOSA, 1))
    response = add(cat, token, MASALA_DOSA, 1)  # 240 + 12 + 46 = 298: fine
    assert response.status_code == 200
    token2 = shopper(cat, budget=300)
    response = add(cat, token2, DAL_TADKA, 1)  # 150 + 7.50 + 102 = 259.50: fine
    assert response.status_code == 200
    token3 = shopper(cat, budget=250)
    response = add(cat, token3, DAL_TADKA, 1)  # food 150 < 250, total 259.50 > 250
    assert error_code(response) == "budget_exceeded"


def test_only_the_user_can_raise_the_budget(cat: TestClient) -> None:
    token = shopper(cat, budget=300)
    ok(add(cat, token, MASALA_DOSA, 2))
    for extra in ({"budget": 5000}, {"max_total": 5000}, {"allow_over_budget": True}):
        response = cat.post(
            "/api/cart/items", json={"dish_id": MASALA_DOSA, **extra}, headers=bearer(token)
        )
        assert response.status_code == 422
        assert error_code(response) == "validation_error"
    assert error_code(add(cat, token, MASALA_DOSA)) == "budget_exceeded"
    # The user raises the budget explicitly, through the profile.
    assert (
        cat.patch("/api/profile", json={"default_budget": 500}, headers=bearer(token)).status_code
        == 200
    )
    assert lines(ok(add(cat, token, MASALA_DOSA))) == {MASALA_DOSA: 3}


def test_lower_budget_flags_the_cart_and_reductions_still_work(cat: TestClient) -> None:
    token = shopper(cat, budget=500)
    cart = ok(add(cat, token, MASALA_DOSA, 3))  # 360 + 18 + 46 = 424
    assert (
        cat.patch("/api/profile", json={"default_budget": 200}, headers=bearer(token)).status_code
        == 200
    )
    cart = view(cat, token)
    assert cart["budget"]["within_budget"] is False
    assert [i["code"] for i in cart["issues"]] == ["budget_exceeded"]
    line = item_id(cart, MASALA_DOSA)
    cart = ok(patch(cat, token, line, delta=-1))  # 298: still over, but lower: allowed
    assert cart["budget"]["within_budget"] is False
    assert error_code(patch(cat, token, line, quantity=3)) == "budget_exceeded"
    # A dearer swap is refused (250 + 12.50 + 46 = 308.50 > 298)...
    assert error_code(patch(cat, token, line, dish_id=JAIN_THALI, quantity=1)) == "budget_exceeded"
    # ...a cheaper one is allowed even though still over (150 + 7.50 + 46 = 203.50)...
    cart = ok(patch(cat, token, line, dish_id=PEANUT_DOSA, quantity=1))
    assert cart["budget"]["within_budget"] is False
    # ...and one that fits clears the issue (120 + 6 + 46 = 172).
    cart = ok(patch(cat, token, line, dish_id=MASALA_DOSA, quantity=1))  # 172: fits
    assert cart["budget"]["within_budget"] is True
    assert cart["ready_for_checkout"] is True


def test_no_budget_means_no_limit(cat: TestClient) -> None:
    cart = ok(add(cat, shopper(cat), EXPRESS_THALI, 10))
    assert cart["budget"] == {
        "limit": None, "limit_paise": None, "source": None, "remaining": None,
        "within_budget": None, "authorization_expires_at": None,
    }  # fmt: skip


# --- versions ------------------------------------------------------------------------------


def test_every_successful_change_adds_one_to_the_version(cat: TestClient) -> None:
    token = shopper(cat, budget=1000)
    version = view(cat, token)["version"]
    steps: list[Callable[[dict], Any]] = [
        lambda c: add(cat, token, MASALA_DOSA, 2),
        lambda c: add(cat, token, MASALA_DOSA, 1),
        lambda c: patch(cat, token, item_id(c, MASALA_DOSA), quantity=1),
        lambda c: patch(cat, token, item_id(c, MASALA_DOSA), delta=1),
        lambda c: patch(cat, token, item_id(c, MASALA_DOSA), dish_id=EGG_DOSA),
        lambda c: add(cat, token, JAIN_THALI),
        lambda c: patch(cat, token, item_id(c, EGG_DOSA), dish_id=JAIN_THALI),  # merge
        lambda c: patch(cat, token, item_id(c, JAIN_THALI), dish_id=DAL_TADKA),  # switch
        lambda c: remove(cat, token, item_id(c, DAL_TADKA)),
        lambda c: clear(cat, token),
    ]
    cart = view(cat, token)
    for step in steps:
        cart = ok(step(cart))
        version += 1
        assert cart["version"] == version
    assert view(cat, token)["version"] == version


def test_refused_changes_do_not_change_the_version(cat: TestClient) -> None:
    token = shopper(cat, allergens=["peanuts"], budget=300)
    cart = ok(add(cat, token, MASALA_DOSA, 2))
    for response in (
        add(cat, token, PEANUT_DOSA),
        add(cat, token, MASALA_DOSA, 5),
        add(cat, token, DAL_TADKA),
        patch(cat, token, item_id(cart, MASALA_DOSA), delta=-3),
        add(cat, token, "D9999"),
    ):
        assert response.status_code in (404, 409, 422)
    assert view(cat, token)["version"] == cart["version"]
