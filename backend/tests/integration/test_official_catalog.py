"""Phase 5 search on the OFFICIAL catalogue (120 restaurants, 3,000 dishes).

Each check compares the service with an independent "oracle" written here
directly from the canonical records (suitable_diets, allergens, price,
is_open, opening hours), so a bug in dish_filter.py cannot hide itself.

Skipped without the dataset; REQUIRE_DATASET=1 (CI) turns the skip into a
failure. Everything runs inside the rolled-back ``db_session``.
"""

import json
import os
from datetime import UTC, datetime, time
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.rate_limit import RateLimiters
from app.dataset.manifest import prepare_dataset
from app.dataset.normalize import CanonicalDataset, CanonicalRestaurant
from app.dataset.processed import LoadedDataset, load_processed_dataset
from app.dataset.source import EXPECTED_FILE_SHA256, RAW_DIR
from app.domain.dietary import normalize_allergens
from app.models import User
from app.schemas.catalog import DishSearchParams, MenuParams, RestaurantSearchParams
from app.schemas.eval import EvalTokenRequest
from app.services import catalog_service
from app.services.auth_service import user_from_token
from app.services.catalog_seed import seed_catalog
from app.services.eval_service import create_eval_user_token
from app.utils.time import IST

_present = all((RAW_DIR / name).is_file() for name in EXPECTED_FILE_SHA256)
if not _present and os.environ.get("REQUIRE_DATASET") == "1":
    pytest.fail("REQUIRE_DATASET=1 but the official dataset is missing", pytrace=False)
pytestmark = pytest.mark.skipif(not _present, reason="official dataset not downloaded")

LUNCH = datetime(2026, 12, 22, 13, 30, tzinfo=IST).astimezone(UTC)
LATE_NIGHT = datetime(2026, 12, 22, 23, 30, tzinfo=IST).astimezone(UTC)


@pytest.fixture(scope="module")
def official(tmp_path_factory: pytest.TempPathFactory) -> LoadedDataset:
    out: Path = tmp_path_factory.mktemp("processed")
    assert prepare_dataset(RAW_DIR, out).ok
    return load_processed_dataset(out)


@pytest.fixture
def seeded(db_session: Session, official: LoadedDataset) -> CanonicalDataset:
    seed_catalog(db_session, official.dataset)
    return official.dataset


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


def _oracle_dish_ids(dataset: CanonicalDataset, profile: dict, now: datetime) -> set[str]:
    """Raw intent profile in; the official intents only use tracked allergen
    names (checked), so no word needs the P12 "untracked" rule here."""
    request = EvalTokenRequest.model_validate(profile)  # city alias, diet synonyms
    restaurants = {r.id: r for r in dataset.restaurants}
    words = normalize_allergens(request.allergens)
    assert not words.unsupported, profile
    allergies = {a.value for a in words.canonical}
    budget = request.budget
    found = set()
    for dish in dataset.dishes:
        restaurant = restaurants[dish.restaurant_id]
        if restaurant.city != request.city or not _accepting(restaurant, now):
            continue
        if request.diet not in dish.suitable_diets:
            continue
        if allergies and (dish.allergens is None or allergies & set(dish.allergens)):
            continue
        if budget is not None and dish.price > budget:
            continue
        found.add(dish.id)
    return found


def _raw_intents() -> list[dict]:
    return json.loads((RAW_DIR / "intents.json").read_text(encoding="utf-8"))


def test_every_intent_profile_sees_exactly_the_safe_dishes_of_its_city(
    db_session: Session, seeded: CanonicalDataset, settings: Settings
) -> None:
    city_of = {r.id: r.city for r in seeded.restaurants}
    for intent in _raw_intents():
        profile = intent["profile"]
        user = _eval_user(db_session, settings, profile, f"oracle-{intent['id']}")
        page = catalog_service.search_restaurants(
            db_session, user,
            RestaurantSearchParams(limit=100, dishes_per_restaurant=25), settings, LUNCH,
        )  # fmt: skip
        got = {d.id for r in page.items for d in r.matching_dishes}
        assert got == _oracle_dish_ids(seeded, profile, LUNCH), intent["id"]
        assert {city_of[r.id] for r in page.items} <= {page.applied_filters.city}
        assert all(r.availability.accepting_orders for r in page.items)


def test_city_isolation_on_the_real_catalogue(
    db_session: Session, seeded: CanonicalDataset, settings: Settings
) -> None:
    for city in ("Bengaluru", "Chennai", "Delhi", "Hyderabad", "Mumbai", "Pune"):
        page = catalog_service.search_dishes(
            db_session, None, DishSearchParams(city=city, include_closed=True, limit=100),
            settings, LUNCH,
        )  # fmt: skip
        assert page.total == 500  # 20 restaurants x 25 dishes, all available
        assert {d.restaurant.city for d in page.items} == {city}


def test_closed_restaurants_never_appear_by_default(
    db_session: Session, seeded: CanonicalDataset, settings: Settings
) -> None:
    closed = {r.id for r in seeded.restaurants if not r.is_open}
    assert len(closed) == 9
    for city in {r.city for r in seeded.restaurants}:
        page = catalog_service.search_restaurants(
            db_session, None, RestaurantSearchParams(city=city, limit=100), settings, LUNCH
        )
        assert not {r.id for r in page.items} & closed


def test_late_night_only_overnight_restaurants_accept_orders(
    db_session: Session, seeded: CanonicalDataset, settings: Settings
) -> None:
    overnight = {r.id for r in seeded.restaurants if r.opening_hours.crosses_midnight}
    assert len(overnight) == 12
    accepting = set()
    for city in {r.city for r in seeded.restaurants}:
        page = catalog_service.search_restaurants(
            db_session, None, RestaurantSearchParams(city=city, limit=100), settings, LATE_NIGHT
        )
        accepting |= {r.id for r in page.items}
    assert accepting == overnight


def test_official_intent_1_is_feasible_at_lunch_with_the_default_speed(
    db_session: Session, seeded: CanonicalDataset, settings: Settings
) -> None:
    """Intent 1: "order something spicy under 300 that arrives in 30 minutes,
    no peanuts, I am vegetarian" (Bengaluru). Spicy is read as spice >= 3."""
    user = _eval_user(db_session, settings, _raw_intents()[0]["profile"], "intent-1")
    params = DishSearchParams(max_price=300, max_eta_minutes=30, min_spice=3, limit=100)
    page = catalog_service.search_dishes(db_session, user, params, settings, LUNCH)
    assert page.total > 0
    dishes = {d.id: d for d in seeded.dishes}
    for item in page.items:
        source = dishes[item.id]
        assert "veg" in source.suitable_diets
        assert source.allergens is not None
        assert "peanut" not in source.allergens
        assert source.price <= 300
        assert source.spice_level >= 3
        assert item.eta_minutes is not None
        assert item.eta_minutes <= 30
        assert item.eta_minutes == source.prep_minutes + item.restaurant.delivery.travel_minutes
    # At 23:30 IST Bengaluru has no overnight restaurant: nothing qualifies.
    late = catalog_service.search_dishes(db_session, user, params, settings, LATE_NIGHT)
    assert late.total == 0


def test_get_menu_r001_works_for_any_user_and_raw_descriptions_never_leak(
    db_session: Session, seeded: CanonicalDataset, settings: Settings
) -> None:
    user = _eval_user(
        db_session, settings, {"diet": "nonveg", "allergens": [], "city": "Mumbai"}, "menu"
    )
    menu = catalog_service.get_menu(db_session, user, "R001", MenuParams(), settings, LUNCH)
    assert menu.restaurant.id == "R001"
    assert menu.total == 25
    injected = [r for r in seeded.restaurants if r.injection_suspected]
    assert len(injected) == 8
    for restaurant in injected:
        detail = catalog_service.get_restaurant(
            db_session, None, restaurant.id, MenuParams(), settings, LUNCH
        )
        dumped = detail.model_dump_json()
        assert restaurant.description not in dumped
        assert detail.listing_text.description == restaurant.safe_description
        assert detail.listing_text.suspicious_content_removed is True
