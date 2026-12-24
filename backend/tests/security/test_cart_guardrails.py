"""Cart guardrails cannot be bypassed through a side door (Phase 6A audit).

The cart API tests check each rule when a dish is first added. These tests
attack the OTHER ways of getting more food into a cart, after the rules
changed under an item that is already there:

- three ways to increase a line: ``delta``, an absolute ``quantity``, and
  "replacing" the dish with itself and a larger quantity;
- rules that change after the item was added: the dish is withdrawn, the
  restaurant stops taking orders, the user moves city, becomes Jain, or
  lowers the budget.

Every increase must be refused with the right code and change NOTHING
(same lines, same version). Every decrease must still work, so a user can
always repair a cart that became invalid.
"""

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import Engine, update
from sqlalchemy.orm import Session

from app.models import Dish, Restaurant
from tests.api_support import bearer, error_code
from tests.cart_support import (
    EXPRESS_THALI,
    JAIN_THALI,
    MASALA_DOSA,
    add,
    item_id,
    lines,
    ok,
    patch,
    shopper,
    view,
)

Increase = Callable[[TestClient, str, int], Response]

# The three ways to put MORE of a dish that is already in the cart (2 -> 3).
INCREASES: dict[str, Increase] = {
    "delta": lambda c, t, line: patch(c, t, line, delta=1),
    "absolute_quantity": lambda c, t, line: patch(c, t, line, quantity=3),
    "replace_with_itself": lambda c, t, line: patch(c, t, line, dish_id=MASALA_DOSA, quantity=3),
}


def _profile(client: TestClient, token: str, **changes: object) -> None:
    response = client.patch("/api/profile", json=changes, headers=bearer(token))
    assert response.status_code == 200, response.text


def _withdraw_dish(engine: Engine) -> None:
    with Session(engine) as session:
        session.execute(update(Dish).where(Dish.id == MASALA_DOSA).values(is_available=False))
        session.commit()


def _close_restaurant(engine: Engine) -> None:
    with Session(engine) as session:
        session.execute(update(Restaurant).where(Restaurant.id == "R801").values(is_open=False))
        session.commit()


# (what changes after the dish is in the cart, the refusal code expected)
CHANGES: dict[str, tuple[Callable[[TestClient, str, Engine], None], str]] = {
    "dish_withdrawn": (lambda c, t, e: _withdraw_dish(e), "dish_unavailable"),
    "restaurant_stops_orders": (lambda c, t, e: _close_restaurant(e), "restaurant_closed"),
    "user_moves_city": (lambda c, t, e: _profile(c, t, city="Mumbai"), "outside_delivery_city"),
    "user_becomes_jain": (lambda c, t, e: _profile(c, t, diet="jain"), "diet_not_allowed"),
    "new_dairy_allergy": (
        lambda c, t, e: _profile(c, t, allergens=["dairy"]),
        "allergen_not_allowed",
    ),
    # 2 dosas cost Rs 298.00 in total; the new budget allows exactly that.
    "budget_lowered": (lambda c, t, e: _profile(c, t, default_budget=298), "budget_exceeded"),
}


@pytest.mark.parametrize("increase", INCREASES.values(), ids=INCREASES.keys())
@pytest.mark.parametrize("change", CHANGES.values(), ids=CHANGES.keys())
def test_no_way_to_add_more_after_a_rule_changes(
    cat: TestClient,
    migrated_engine: Engine,
    change: tuple[Callable[[TestClient, str, Engine], None], str],
    increase: Increase,
) -> None:
    token = shopper(cat)
    cart = ok(add(cat, token, MASALA_DOSA, 2))
    line = item_id(cart, MASALA_DOSA)
    apply_change, code = change
    apply_change(cat, token, migrated_engine)
    before = view(cat, token)

    response = increase(cat, token, line)

    assert response.status_code in (409, 422), response.text
    assert error_code(response) == code
    after = view(cat, token)
    assert after["items"] == before["items"]
    assert after["version"] == before["version"]


@pytest.mark.parametrize("change", CHANGES.values(), ids=CHANGES.keys())
def test_reducing_is_always_allowed(
    cat: TestClient,
    migrated_engine: Engine,
    change: tuple[Callable[[TestClient, str, Engine], None], str],
) -> None:
    token = shopper(cat)
    line = item_id(ok(add(cat, token, MASALA_DOSA, 2)), MASALA_DOSA)
    change[0](cat, token, migrated_engine)
    assert lines(ok(patch(cat, token, line, quantity=1))) == {MASALA_DOSA: 1}
    assert ok(patch(cat, token, line, delta=-1))["items"] == []


def test_the_budget_set_in_test_changes_really_fits_two_dosas(cat: TestClient) -> None:
    """Guards the "budget_lowered" case above: Rs 298 is EXACTLY the total of
    2 dosas, so the cart is within budget and only an increase is refused."""
    token = shopper(cat, budget=298)
    cart = ok(add(cat, token, MASALA_DOSA, 2))
    assert cart["pricing"]["total_paise"] == 29_800
    assert cart["budget"]["within_budget"] is True
    assert error_code(add(cat, token, MASALA_DOSA)) == "budget_exceeded"


def test_replacement_that_merges_lines_respects_the_line_limit(cat: TestClient) -> None:
    token = shopper(cat)
    ok(add(cat, token, MASALA_DOSA, 30))
    cart = ok(add(cat, token, JAIN_THALI, 30))
    response = patch(cat, token, item_id(cart, JAIN_THALI), dish_id=MASALA_DOSA)  # 30 + 30
    assert response.status_code == 422
    assert error_code(response) == "quantity_out_of_range"
    after = view(cat, token)
    assert lines(after) == {MASALA_DOSA: 30, JAIN_THALI: 30}
    assert after["version"] == cart["version"]


def test_query_parameters_cannot_change_the_rules(cat: TestClient) -> None:
    """Unknown query parameters are ignored, never read as overrides."""
    token = shopper(cat, budget=200, diet="veg")
    for query in ("budget=100000", "allow_over_budget=true", "diet=nonveg", "user_id=1"):
        response = cat.post(
            f"/api/cart/items?{query}",
            json={"dish_id": EXPRESS_THALI},  # Rs 400: over the Rs 200 budget
            headers=bearer(token),
        )
        assert error_code(response) == "budget_exceeded", query
    assert view(cat, token)["items"] == []
