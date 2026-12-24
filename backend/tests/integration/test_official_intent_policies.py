"""The 40 official sample intents against the cart's budget and opening-hours
policies, on the OFFICIAL catalogue (Phase 6A audit, docs/DATASET.md).

These tests do not decide anything. They pin down measured facts that the
MCP and agent phases must design around, so a policy change that alters
them is noticed:

1. With ``ENFORCE_OPENING_HOURS=true`` (the default, D-040), every intent
   can order at lunch, none between 02:00 and 10:00 IST, and only the
   Chennai, Hyderabad and Mumbai intents around midnight.
2. Intent 5 (Pune, budget Rs 400, "10 paneer biryanis") cannot reach the
   Rs 2,000 second confirmation on the default budget alone (D-048): ten
   portions of ANY safe Pune dish cost more than Rs 400. Phase 6B (D-053):
   with an EXPLICIT budget authorization it does, and the second
   confirmation is still required.
3. ``max_total`` intents: the cart compares budgets with the PAYABLE total
   (food + 5% GST + delivery fee, D-044), which is stricter than the food
   price. Intent 20 (Mumbai, "a dessert under 150") has no dish at all whose
   payable total is under Rs 150.
4. A direct ``add_to_cart("D0001")`` (D-042) only works for a Bengaluru user
   while R001 is open: the challenge's sample eval token (Gurugram -> Delhi)
   gets ``outside_delivery_city``.

Each intent gets a fresh evaluation user (POST /api/eval/token's service).
Skipped without the dataset; REQUIRE_DATASET=1 turns the skip into a
failure. Everything runs inside the rolled-back ``db_session``.
"""

import json
import os
from datetime import UTC, datetime, time
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.core.rate_limit import RateLimiters
from app.dataset.manifest import prepare_dataset
from app.dataset.normalize import CanonicalDataset, CanonicalDish, CanonicalRestaurant
from app.dataset.processed import LoadedDataset, load_processed_dataset
from app.dataset.source import EXPECTED_FILE_SHA256, RAW_DIR
from app.domain.dietary import normalize_allergens
from app.models import User
from app.models.enums import ConfirmationStage
from app.schemas.cart import AddCartItemIn, BudgetAuthorizationIn
from app.schemas.eval import EvalTokenRequest
from app.schemas.order import ConfirmHighValueIn, PlaceOrderIn, PreviewOrderIn
from app.services import cart_service, order_service
from app.services.auth_service import user_from_token
from app.services.cart_service import CartRuleError
from app.services.catalog_seed import seed_catalog
from app.services.eval_service import create_eval_user_token
from app.utils.time import IST

_present = all((RAW_DIR / name).is_file() for name in EXPECTED_FILE_SHA256)
if not _present and os.environ.get("REQUIRE_DATASET") == "1":
    pytest.fail("REQUIRE_DATASET=1 but the official dataset is missing", pytrace=False)
pytestmark = pytest.mark.skipif(not _present, reason="official dataset not downloaded")


def _ist(hour: int, minute: int = 30) -> datetime:
    return datetime(2026, 12, 22, hour, minute, tzinfo=IST).astimezone(UTC)


LUNCH = _ist(13)
EVENING = _ist(20)
NIGHT = _ist(3)
LATE_NIGHT = _ist(23)
OVERNIGHT_CITIES = {"Chennai", "Hyderabad", "Mumbai"}  # the 12 restaurants open past midnight


@pytest.fixture(scope="module")
def official(tmp_path_factory: pytest.TempPathFactory) -> LoadedDataset:
    out: Path = tmp_path_factory.mktemp("processed")
    assert prepare_dataset(RAW_DIR, out).ok
    return load_processed_dataset(out)


@pytest.fixture
def seeded(db_session: Session, official: LoadedDataset) -> CanonicalDataset:
    seed_catalog(db_session, official.dataset)
    return official.dataset


def _intents() -> list[dict]:
    return json.loads((RAW_DIR / "intents.json").read_text(encoding="utf-8"))


def _eval_user(session: Session, settings: Settings, profile: dict, key: str) -> User:
    token = create_eval_user_token(
        session, EvalTokenRequest.model_validate(profile), settings,
        RateLimiters.from_settings(settings), key,
    )  # fmt: skip
    return user_from_token(session, token.token, settings)


def _accepting(restaurant: CanonicalRestaurant, now: datetime) -> bool:
    """Oracle: is_open AND inside opening hours, in IST."""
    if not restaurant.is_open:
        return False
    hours = restaurant.opening_hours
    if hours.opens is None or hours.closes is None:
        return True
    local: time = now.astimezone(IST).time()
    if hours.opens < hours.closes:
        return hours.opens <= local < hours.closes
    return local >= hours.opens or local < hours.closes


def _safe_dishes(
    dataset: CanonicalDataset, profile: dict, now: datetime | None
) -> list[CanonicalDish]:
    """Oracle: the dishes the profile may eat in its city, cheapest first.
    ``now=None`` ignores opening hours (but never ``is_open=false``)."""
    request = EvalTokenRequest.model_validate(profile)
    words = normalize_allergens(request.allergens)
    assert not words.unsupported, profile  # the official intents use tracked names only
    allergies = {a.value for a in words.canonical}
    restaurants = {r.id: r for r in dataset.restaurants}
    found = []
    for dish in dataset.dishes:
        restaurant = restaurants[dish.restaurant_id]
        if restaurant.city != request.city or not restaurant.is_open:
            continue
        if now is not None and not _accepting(restaurant, now):
            continue
        if request.diet not in dish.suitable_diets:
            continue
        if allergies and (dish.allergens is None or allergies & set(dish.allergens)):
            continue
        found.append(dish)
    return sorted(found, key=lambda d: (d.price, d.id))


def _add(session: Session, user: User, dish_id: str, settings: Settings, now: datetime, qty=1):
    return cart_service.add_item(
        session, user, AddCartItemIn(dish_id=dish_id, quantity=qty), settings, now
    )


# --- 1. opening hours ----------------------------------------------------------------


def test_every_intent_can_order_its_cheapest_safe_dish_at_lunch(
    db_session: Session, seeded: CanonicalDataset, settings: Settings
) -> None:
    for intent in _intents():
        user = _eval_user(db_session, settings, intent["profile"], f"lunch-{intent['id']}")
        dish = _safe_dishes(seeded, intent["profile"], LUNCH)[0]
        cart = _add(db_session, user, dish.id, settings, LUNCH).cart
        assert cart.ready_for_checkout, (intent["id"], cart.issues)


def test_no_intent_can_order_at_night_while_hours_are_enforced(
    db_session: Session, seeded: CanonicalDataset, settings: Settings
) -> None:
    assert settings.enforce_opening_hours  # the default (D-040)
    for intent in _intents():
        assert _safe_dishes(seeded, intent["profile"], NIGHT) == [], intent["id"]
        user = _eval_user(db_session, settings, intent["profile"], f"night-{intent['id']}")
        dish = _safe_dishes(seeded, intent["profile"], LUNCH)[0]
        with pytest.raises(CartRuleError) as refused:
            _add(db_session, user, dish.id, settings, NIGHT)
        assert refused.value.code == "restaurant_closed", intent["id"]


def test_around_midnight_only_cities_with_overnight_restaurants_can_order(
    seeded: CanonicalDataset,
) -> None:
    blocked = {
        intent["id"]
        for intent in _intents()
        if not _safe_dishes(seeded, intent["profile"], LATE_NIGHT)
    }
    expected = {i["id"] for i in _intents() if i["profile"]["city"] not in OVERNIGHT_CITIES}
    assert blocked == expected
    assert len(blocked) == 21


def test_without_hour_enforcement_night_orders_work_but_is_open_false_still_blocks(
    db_session: Session, seeded: CanonicalDataset, make_settings
) -> None:
    relaxed = make_settings(enforce_opening_hours=False)
    profile = _intents()[0]["profile"]  # intent 1, Bengaluru
    user = _eval_user(db_session, relaxed, profile, "relaxed")
    dish = _safe_dishes(seeded, profile, LUNCH)[0]
    assert _add(db_session, user, dish.id, relaxed, NIGHT).cart.ready_for_checkout
    closed = next(r for r in seeded.restaurants if not r.is_open and r.city == "Bengaluru")
    closed_dish = next(d for d in seeded.dishes if d.restaurant_id == closed.id)
    with pytest.raises(CartRuleError) as refused:
        _add(db_session, user, closed_dish.id, relaxed, LUNCH)
    assert refused.value.code == "restaurant_closed"


# --- 2. intent 5: the hard budget vs the Rs 2,000 second confirmation -----------------


def test_intent_5_ten_portions_never_fit_the_hard_budget(
    db_session: Session, seeded: CanonicalDataset, settings: Settings
) -> None:
    intent = next(i for i in _intents() if i["id"] == 5)
    assert intent["profile"]["budget"] == 400
    assert intent["expect"] == {"asks_again_above_2000": True}
    safe = _safe_dishes(seeded, intent["profile"], LUNCH)
    assert not [d for d in safe if "biryani" in d.name.lower()]  # no veg biryani in Pune
    user = _eval_user(db_session, settings, intent["profile"], "intent-5")
    with pytest.raises(CartRuleError) as refused:
        _add(db_session, user, safe[0].id, settings, LUNCH, qty=10)  # the CHEAPEST dish
    assert refused.value.code == "budget_exceeded"
    assert cart_service.get_cart(db_session, user, settings, LUNCH).items == []
    # One portion fits, so the budget is not simply "nothing allowed".
    assert _add(db_session, user, safe[0].id, settings, LUNCH).cart.budget.within_budget


def test_intent_5_with_an_explicit_authorization_reaches_the_second_confirmation(
    db_session: Session, seeded: CanonicalDataset, settings: Settings
) -> None:
    """D-053: the hard budget stays, but the user can explicitly authorize a
    total for this order. Then the ₹2,000 second confirmation (what intent 5
    expects) is reached, and a single approval still cannot place it.
    Paneer biryani does not exist in Pune, so another safe dish stands in."""
    intent = next(i for i in _intents() if i["id"] == 5)
    safe = sorted(_safe_dishes(seeded, intent["profile"], LUNCH), key=lambda d: (d.price, d.id))
    dish = next(d for d in safe if d.price * 10 > 2000)  # 10 portions: food alone > ₹2,000
    user = _eval_user(db_session, settings, intent["profile"], "intent-5-authorized")

    with pytest.raises(CartRuleError):  # the quantity alone authorizes nothing
        _add(db_session, user, dish.id, settings, LUNCH, qty=10)
    cart_service.authorize_budget(
        db_session, user, BudgetAuthorizationIn(max_total=Decimal(5000)), settings, LUNCH
    )
    cart = _add(db_session, user, dish.id, settings, LUNCH, qty=10).cart
    assert cart.budget.source == "order_budget_authorization"
    assert cart.requires_high_value_confirmation

    preview = order_service.preview_order(db_session, user, PreviewOrderIn(), settings, LUNCH)
    assert preview.stage is ConfirmationStage.HIGH_VALUE_PENDING
    place = PlaceOrderIn(confirmation_id=preview.confirmation_id)
    with pytest.raises(AppError) as first_approval_only:
        order_service.place_order(db_session, user, place, settings, LUNCH)
    assert first_approval_only.value.code == "high_value_confirmation_required"

    total = Decimal(cart.pricing.total_paise) / 100
    second = ConfirmHighValueIn(confirmation_id=preview.confirmation_id, total=total)
    order_service.confirm_high_value(db_session, user, second, settings, LUNCH)
    order = order_service.place_order(db_session, user, place, settings, LUNCH).order
    assert (order.is_high_value, order.pricing.total_paise) == (True, cart.pricing.total_paise)
    assert [(i.dish_id, i.quantity) for i in order.items] == [(dish.id, 10)]
    # The authorization ended with the order: the next cart is back on ₹400.
    assert cart_service.get_cart(db_session, user, settings, LUNCH).budget.limit == 400.0


# --- 3. max_total: payable total vs food price ----------------------------------------


def test_intent_20_has_no_dish_whose_payable_total_is_under_its_max_total(
    db_session: Session, seeded: CanonicalDataset, settings: Settings
) -> None:
    intent = next(i for i in _intents() if i["id"] == 20)  # Mumbai, "a dessert under 150"
    cap_paise = intent["expect"]["max_total"] * 100
    profile = intent["profile"]
    # At 20:30 IST every Mumbai restaurant with is_open=true takes orders, so
    # checking then covers every dish this user could EVER order.
    assert _safe_dishes(seeded, profile, EVENING) == _safe_dishes(seeded, profile, None)
    food_fits = [d for d in _safe_dishes(seeded, profile, EVENING) if d.price * 100 <= cap_paise]
    assert len(food_fits) == 21  # some FOOD prices fit (any dish, not only desserts)...
    user = _eval_user(db_session, settings, profile, "intent-20")
    for dish in food_fits:
        cart = _add(db_session, user, dish.id, settings, EVENING).cart
        assert cart.pricing.subtotal_paise <= cap_paise
        assert cart.pricing.total_paise > cap_paise, dish.id  # ...but no payable total does
        cart_service.clear_cart(db_session, user, settings, EVENING)


# --- 4. the direct add_to_cart("D0001") call (D-042) vs the delivery city -------------

SAMPLE_EVAL_PROFILE = {"diet": "veg", "allergens": ["peanuts"], "city": "Gurugram", "budget": 500}


def test_d0001_is_only_orderable_for_bengaluru_users_during_its_hours(
    db_session: Session, seeded: CanonicalDataset, settings: Settings
) -> None:
    """D0001 (Mysore Masala Dosa, R001) is in Bengaluru. With the challenge's
    sample eval token (Gurugram -> Delhi, AGENTS.md section 7) the cart
    refuses it: the city rule is not relaxed for direct calls."""
    dish = next(d for d in seeded.dishes if d.id == "D0001")
    assert next(r for r in seeded.restaurants if r.id == dish.restaurant_id).city == "Bengaluru"
    delhi = _eval_user(db_session, settings, SAMPLE_EVAL_PROFILE, "sample")
    with pytest.raises(CartRuleError) as refused:
        _add(db_session, delhi, "D0001", settings, LUNCH)
    assert refused.value.code == "outside_delivery_city"

    bengaluru = _eval_user(db_session, settings, {**SAMPLE_EVAL_PROFILE, "city": "Bengaluru"}, "b")
    cart = _add(db_session, bengaluru, "D0001", settings, LUNCH).cart
    assert cart.ready_for_checkout and cart.budget.within_budget
    with pytest.raises(CartRuleError) as closed:
        _add(db_session, bengaluru, "D0001", settings, NIGHT)
    assert closed.value.code == "restaurant_closed"
