"""Attacks on the order workflow (Phase 6B).

The confirmation id is the only thing that authorises an order, so every way
to misuse one is tried: missing, malformed, guessed, another user's, reused,
expired, invalidated, superseded, and used after the cart, prices, menu,
profile or address changed. Every refusal places nothing, and a refused
confirmation stays dead (fail closed). Orders of other users are invisible.
"""

import logging
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import (
    Cart,
    Dish,
    DishAllergen,
    IdempotencyRecord,
    Order,
    OrderConfirmation,
    Restaurant,
)
from app.models.enums import Allergen
from app.services.order_service import new_confirmation_id
from tests.api_support import bearer, error_code, register_token
from tests.cart_support import (
    EXPRESS_THALI,
    JAIN_THALI,
    MASALA_DOSA,
    add,
    item_id,
    ok,
    patch,
    remove,
    shopper,
)
from tests.catalog_support import AT_LUNCH, ist
from tests.order_support import (
    cancel,
    confirm_high_value,
    minutes,
    place,
    placed,
    preview,
    previewed,
    track,
    tracked,
)

SetNow = Callable[[Any], None]


def _order_count(engine: Engine) -> int:
    with Session(engine) as session:
        return session.scalar(select(func.count()).select_from(Order)) or 0


def _ready(client: TestClient, **profile: Any) -> tuple[str, str]:
    """A shopper with two masala dosas in the cart and a fresh preview."""
    token = shopper(client, **profile)
    ok(add(client, token, MASALA_DOSA, 2))
    return token, previewed(client, token)["confirmation_id"]


def _refused(response: Any, status: int, code: str) -> None:
    assert (response.status_code, error_code(response)) == (status, code), response.text


def _db(engine: Engine, statement: Any) -> None:
    with Session(engine) as session:
        session.execute(statement)
        session.commit()


# --- the id itself ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"confirmation_id": None},
        {"confirmation_id": ""},
        {"confirmation_id": "tgc_short"},
        {"confirmation_id": "x" * 47},
        {"confirmation_id": "tgc_" + "a" * 42 + "!"},
        {"confirmation_id": "tgc_" + "a" * 44},
        {"confirmation_id": 12345},
        {"confirmation_id": ["tgc_" + "a" * 43]},
    ],
)
def test_missing_or_malformed_ids_are_refused(
    cat: TestClient, migrated_engine: Engine, body: dict
) -> None:
    token, _ = _ready(cat)
    response = cat.post("/api/orders", json=body, headers=bearer(token))
    assert response.status_code == 422
    assert _order_count(migrated_engine) == 0


def test_a_guessed_id_is_not_found(cat: TestClient, migrated_engine: Engine) -> None:
    token, real = _ready(cat)
    one_character_off = real[:-1] + ("B" if real.endswith("A") else "A")
    for guess in (new_confirmation_id(), "tgc_" + "A" * 43, one_character_off):
        _refused(place(cat, token, guess), 404, "confirmation_not_found")
    assert _order_count(migrated_engine) == 0
    placed(cat, token, real)  # guessing did not burn the real one


def test_another_users_confirmation_looks_unknown_and_stays_usable(
    cat: TestClient, migrated_engine: Engine
) -> None:
    victim, confirmation_id = _ready(cat)
    attacker = shopper(cat)
    ok(add(cat, attacker, MASALA_DOSA, 2))  # same cart contents, same total
    _refused(place(cat, attacker, confirmation_id), 404, "confirmation_not_found")
    _refused(confirm_high_value(cat, attacker, confirmation_id, 298), 404,
             "confirmation_not_found")  # fmt: skip
    password_user = register_token(cat)
    _refused(place(cat, password_user, confirmation_id), 404, "confirmation_not_found")
    assert _order_count(migrated_engine) == 0
    order = placed(cat, victim, confirmation_id)
    _refused(track(cat, attacker, order["reference"]), 404, "order_not_found")


def test_a_confirmation_places_one_order_only(cat: TestClient, migrated_engine: Engine) -> None:
    token, confirmation_id = _ready(cat)
    placed(cat, token, confirmation_id)
    ok(add(cat, token, MASALA_DOSA, 2))  # a new cart with the same contents
    _refused(place(cat, token, confirmation_id), 409, "confirmation_already_used")
    assert _order_count(migrated_engine) == 1


def test_an_expired_confirmation_is_refused(cat: TestClient, set_now: SetNow) -> None:
    token, confirmation_id = _ready(cat)
    set_now(AT_LUNCH + minutes(5))  # expires_at = preview + 300 s: not valid AT that moment
    _refused(place(cat, token, confirmation_id), 409, "confirmation_expired")
    fresh = previewed(cat, token)["confirmation_id"]  # previewing again gives a new id
    assert fresh != confirmation_id
    placed(cat, token, fresh)


def test_the_last_moment_before_expiry_still_works(cat: TestClient, set_now: SetNow) -> None:
    token, confirmation_id = _ready(cat)
    set_now(AT_LUNCH + minutes(5) - minutes(1 / 60_000))  # 1 ms before expiry
    placed(cat, token, confirmation_id)


def test_a_newer_preview_supersedes_older_ones(cat: TestClient) -> None:
    token, first = _ready(cat)
    second = previewed(cat, token)["confirmation_id"]
    _refused(place(cat, token, first), 409, "confirmation_invalidated")
    placed(cat, token, second)


@pytest.mark.parametrize("change", ["add", "increase", "decrease_then_restore", "remove"])
def test_any_cart_change_invalidates_the_confirmation(cat: TestClient, change: str) -> None:
    token, confirmation_id = _ready(cat)
    cart = ok(cat.get("/api/cart", headers=bearer(token)))
    line = item_id(cart, MASALA_DOSA)
    if change == "add":
        ok(add(cat, token, JAIN_THALI))
    elif change == "increase":
        ok(patch(cat, token, line, delta=1))
    elif change == "decrease_then_restore":  # same contents, but not the same cart
        ok(patch(cat, token, line, delta=-1))
        ok(patch(cat, token, line, delta=1))
    else:  # add a dish, then remove it again
        cart = ok(add(cat, token, JAIN_THALI))
        ok(remove(cat, token, item_id(cart, JAIN_THALI)))
    _refused(place(cat, token, confirmation_id), 409, "confirmation_invalidated")


# --- what the confirmation is bound to ------------------------------------------------------


def test_a_price_change_after_the_preview_is_refused_and_kills_the_confirmation(
    cat: TestClient, migrated_engine: Engine
) -> None:
    token, confirmation_id = _ready(cat)
    _db(migrated_engine, update(Dish).where(Dish.id == MASALA_DOSA).values(price_paise=12_500))
    _refused(place(cat, token, confirmation_id), 409, "prices_changed")
    _db(migrated_engine, update(Dish).where(Dish.id == MASALA_DOSA).values(price_paise=12_000))
    # Back to the old price: the confirmation stays dead (fail closed).
    _refused(place(cat, token, confirmation_id), 409, "confirmation_invalidated")
    assert _order_count(migrated_engine) == 0


def test_a_fee_change_after_the_preview_is_refused(
    cat: TestClient, migrated_engine: Engine, app: Any, settings: Settings
) -> None:
    from app.api.deps import get_app_settings

    token, confirmation_id = _ready(cat)
    changed = settings.model_copy(update={"tax_rate_basis_points": 1800})  # GST 5% -> 18%
    app.dependency_overrides[get_app_settings] = lambda: changed
    try:
        _refused(place(cat, token, confirmation_id), 409, "prices_changed")
    finally:
        app.dependency_overrides.pop(get_app_settings, None)
    assert _order_count(migrated_engine) == 0


def test_a_menu_safety_change_after_the_preview_is_refused(
    cat: TestClient, migrated_engine: Engine
) -> None:
    token, confirmation_id = _ready(cat)  # nonveg, no allergies: gluten is fine for them
    with Session(migrated_engine) as session:
        session.add(DishAllergen(dish_id=MASALA_DOSA, allergen=Allergen.GLUTEN))
        session.commit()
    _refused(place(cat, token, confirmation_id), 409, "menu_changed")


def test_a_dish_withdrawn_after_the_preview_is_refused(
    cat: TestClient, migrated_engine: Engine
) -> None:
    token, confirmation_id = _ready(cat)
    _db(migrated_engine, update(Dish).where(Dish.id == MASALA_DOSA).values(is_available=False))
    _refused(place(cat, token, confirmation_id), 409, "dish_unavailable")


def test_a_restaurant_that_stops_taking_orders_is_refused(
    cat: TestClient, migrated_engine: Engine
) -> None:
    token, confirmation_id = _ready(cat)
    _db(migrated_engine, update(Restaurant).where(Restaurant.id == "R801").values(is_open=False))
    _refused(place(cat, token, confirmation_id), 409, "restaurant_closed")


def test_closing_time_between_preview_and_place(cat: TestClient, set_now: SetNow) -> None:
    set_now(ist(22, 57))
    token, confirmation_id = _ready(cat)
    set_now(ist(23, 0))  # R801 closes at 23:00, the confirmation is still unexpired
    _refused(place(cat, token, confirmation_id), 409, "restaurant_closed")


@pytest.mark.parametrize(
    ("change", "status", "code"),
    [
        ({"allergens": ["dairy"]}, 422, "allergen_not_allowed"),  # the dosa has dairy
        ({"allergens": ["peanuts"]}, 409, "profile_changed"),  # irrelevant, still a change
        ({"diet": "jain"}, 422, "diet_not_allowed"),
        ({"diet": "veg"}, 409, "profile_changed"),  # the dosa is veg: still a change
        ({"default_budget": 250}, 422, "budget_exceeded"),
        ({"default_budget": 5000}, 409, "profile_changed"),
        ({"city": "Delhi"}, 422, "outside_delivery_city"),
        ({"allergens": ["sesame"]}, 422, "allergen_not_allowed"),  # untracked: never safe
    ],
)
def test_profile_changes_after_the_preview_are_refused(
    cat: TestClient, migrated_engine: Engine, change: dict, status: int, code: str
) -> None:
    token, confirmation_id = _ready(cat)
    response = cat.patch("/api/profile", json=change, headers=bearer(token))
    assert response.status_code == 200, response.text
    _refused(place(cat, token, confirmation_id), status, code)
    assert _order_count(migrated_engine) == 0


def test_an_address_change_after_the_preview_is_refused(
    cat: TestClient, migrated_engine: Engine
) -> None:
    token, confirmation_id = _ready(cat)
    address = {"line1": "1 MG Road", "lat": 12.975, "lng": 77.606}
    response = cat.patch("/api/profile", json={"address": address}, headers=bearer(token))
    assert response.status_code == 200, response.text
    _refused(place(cat, token, confirmation_id), 409, "address_changed")
    assert _order_count(migrated_engine) == 0


def test_the_request_limit_is_enforced_again_at_placement(
    cat: TestClient, migrated_engine: Engine
) -> None:
    token = shopper(cat)
    ok(add(cat, token, MASALA_DOSA, 2))
    confirmation_id = previewed(cat, token, max_total=298)["confirmation_id"]
    with Session(migrated_engine) as session:
        row = session.scalars(select(OrderConfirmation)).one()
        assert row.max_total_paise == 29_800
    placed(cat, token, confirmation_id)


# --- the ₹2,000 rule cannot be skipped -----------------------------------------------------


def test_a_high_value_order_cannot_be_placed_with_one_approval(
    cat: TestClient, migrated_engine: Engine
) -> None:
    token = shopper(cat)
    ok(add(cat, token, EXPRESS_THALI, 5))
    confirmation_id = previewed(cat, token)["confirmation_id"]
    for _ in range(3):  # retrying is not a second approval
        _refused(place(cat, token, confirmation_id), 409, "high_value_confirmation_required")
    _refused(place(cat, token, confirmation_id, key="k1"), 409, "high_value_confirmation_required")
    assert _order_count(migrated_engine) == 0


@pytest.mark.parametrize(
    "smuggled",
    [
        {"stage": "high_value_confirmed"},
        {"confirmed": True},
        {"skip_confirmation": True},
        {"total": 2146},
        {"user_id": "00000000-0000-0000-0000-000000000000"},
        {"price": 1},
    ],
)
def test_place_refuses_smuggled_fields(cat: TestClient, smuggled: dict) -> None:
    token = shopper(cat)
    ok(add(cat, token, EXPRESS_THALI, 5))
    confirmation_id = previewed(cat, token)["confirmation_id"]
    body = {"confirmation_id": confirmation_id, **smuggled}
    assert cat.post("/api/orders", json=body, headers=bearer(token)).status_code == 422
    _refused(place(cat, token, confirmation_id), 409, "high_value_confirmation_required")


@pytest.mark.parametrize(
    "smuggled",
    [{"budget": 10_000}, {"allow_over_budget": True}, {"total": 1}, {"stage": "standard"}],
)
def test_preview_refuses_smuggled_fields(cat: TestClient, smuggled: dict) -> None:
    token = shopper(cat, budget=300)
    ok(add(cat, token, MASALA_DOSA, 2))
    assert preview(cat, token, **smuggled).status_code == 422


def test_confirm_high_value_refuses_smuggled_fields(cat: TestClient) -> None:
    token = shopper(cat)
    ok(add(cat, token, EXPRESS_THALI, 5))
    confirmation_id = previewed(cat, token)["confirmation_id"]
    body = {"confirmation_id": confirmation_id, "total": 2146, "stage": "high_value_confirmed"}
    response = cat.post("/api/orders/confirm-high-value", json=body, headers=bearer(token))
    assert response.status_code == 422


# --- secrets stay secret --------------------------------------------------------------------


def test_the_confirmation_id_is_never_stored_or_logged(
    cat: TestClient, migrated_engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    token, confirmation_id = _ready(cat)
    placed(cat, token, confirmation_id)
    ok(add(cat, token, MASALA_DOSA, 2))
    second = previewed(cat, token)["confirmation_id"]
    placed_with_key = place(cat, token, second, key="secret-check")
    assert placed_with_key.status_code == 201
    with Session(migrated_engine) as session:
        rows = [
            *session.scalars(select(OrderConfirmation)),
            *session.scalars(select(IdempotencyRecord)),
        ]
        dump = " ".join(
            str(getattr(row, column.key)) for row in rows for column in type(row).__table__.columns
        )
    for secret in (confirmation_id, second):
        assert secret not in dump
        assert secret[4:] not in dump
        assert secret not in caplog.text


# --- other users' orders ----------------------------------------------------------------


def test_orders_are_invisible_to_other_users(cat: TestClient) -> None:
    owner, confirmation_id = _ready(cat)
    order = placed(cat, owner, confirmation_id)
    reference = order["reference"]
    for intruder in (shopper(cat), register_token(cat)):
        _refused(track(cat, intruder, reference), 404, "order_not_found")
        _refused(cancel(cat, intruder, reference), 404, "order_not_found")
        listing = cat.get("/api/orders", headers=bearer(intruder)).json()
        assert listing["orders"] == []
    assert tracked(cat, owner, reference)["status"] == "placed"  # untouched


def test_every_order_endpoint_needs_a_valid_token(cat: TestClient) -> None:
    calls = [
        ("post", "/api/orders/preview", {}),
        ("post", "/api/orders/confirm-high-value", {"confirmation_id": "x", "total": 1}),
        ("post", "/api/orders", {"confirmation_id": "x"}),
        ("get", "/api/orders", None),
        ("get", "/api/orders/TG-00000000", None),
        ("post", "/api/orders/TG-00000000/cancel", None),
        ("put", "/api/cart/budget-authorization", {"max_total": 2500}),
        ("delete", "/api/cart/budget-authorization", None),
    ]
    for headers in ({}, {"Authorization": "Bearer not-a-token"}):
        for method, path, body in calls:
            kwargs: dict[str, Any] = {"headers": headers}
            if body is not None:
                kwargs["json"] = body
            response = cat.request(method.upper(), path, **kwargs)
            assert response.status_code == 401, (method, path, headers)


def test_order_responses_do_not_expose_internal_ids(cat: TestClient) -> None:
    token, confirmation_id = _ready(cat)
    order = placed(cat, token, confirmation_id)
    assert not {"user_id", "cart_id", "confirmation_id", "token_digest"} & set(order)
    ok(add(cat, token, MASALA_DOSA))
    body = previewed(cat, token)
    assert not {"user_id", "token_digest", "cart_fingerprint"} & set(body)


# --- defence in depth: the database was changed behind the services' back ---------


def test_a_cart_version_that_moved_without_invalidation_is_still_refused(
    cat: TestClient, migrated_engine: Engine
) -> None:
    """If any future code path changed a cart without invalidating its
    confirmations, the version check still refuses (and kills it)."""
    token, confirmation_id = _ready(cat)
    _db(migrated_engine, update(Cart).values(version=Cart.version + 1))
    _refused(place(cat, token, confirmation_id), 409, "cart_changed")
    _db(migrated_engine, update(Cart).values(version=Cart.version - 1))
    _refused(place(cat, token, confirmation_id), 409, "confirmation_invalidated")


def test_a_tampered_fingerprint_is_refused(cat: TestClient, migrated_engine: Engine) -> None:
    token, confirmation_id = _ready(cat)
    _db(migrated_engine, update(OrderConfirmation).values(cart_fingerprint="0" * 64))
    _refused(place(cat, token, confirmation_id), 409, "prices_changed")
    assert _order_count(migrated_engine) == 0


def test_a_street_address_is_copied_into_the_order(cat: TestClient) -> None:
    token = shopper(cat)
    address = {"line1": "1 MG Road", "line2": "Flat 4", "pincode": "560001",
               "lat": 12.975, "lng": 77.606}  # fmt: skip
    assert (
        cat.patch("/api/profile", json={"address": address}, headers=bearer(token)).status_code
        == 200
    )
    ok(add(cat, token, MASALA_DOSA, 2))
    body = previewed(cat, token)
    assert body["delivery_address"] == {
        "text": "1 MG Road, Flat 4, Bengaluru, 560001", "city": "Bengaluru",
        "location_source": "user_provided",
    }  # fmt: skip
    order = placed(cat, token, body["confirmation_id"])
    assert order["delivery"]["address_text"] == "1 MG Road, Flat 4, Bengaluru, 560001"
    assert order["delivery"]["location_source"] == "user_provided"
