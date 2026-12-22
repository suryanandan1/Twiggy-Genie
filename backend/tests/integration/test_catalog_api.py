"""Catalogue endpoints against a real database (SQLite locally, PostgreSQL in CI).

Clock: 13:00 IST unless a test calls ``set_now``. Bengaluru's reference
point is the mean of R801-R804, so rides are R801 16 min, R802 6 min,
R803 20 min and R804 41 min at the default 20 km/h.
"""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.domain.eta import Coordinates, distance_km, travel_minutes
from app.domain.geography import City
from app.main import create_app
from tests.api_support import bearer, error_code, eval_token, register_token
from tests.catalog_support import AT_LUNCH, ist, reference_point


def get(client: TestClient, path: str, token: str | None = None, **params: Any) -> Any:
    response = client.get(path, params=params, headers=bearer(token) if token else None)
    return response


def ok(client: TestClient, path: str, token: str | None = None, **params: Any) -> dict:
    response = get(client, path, token, **params)
    assert response.status_code == 200, response.text
    return response.json()


def restaurant_ids(body: dict) -> list[str]:
    return [r["id"] for r in body["items"]]


def dish_ids(body: dict) -> list[str]:
    return [d["id"] for d in body["items"]]


def all_matching_dish_ids(body: dict) -> set[str]:
    return {d["id"] for r in body["items"] for d in r["matching_dishes"]}


BLR = {"city": "Bengaluru", "dishes_per_restaurant": 25}


# --- cities and cuisines ------------------------------------------------------


def test_cities_lists_all_six_with_counts_and_reference_points(cat: TestClient) -> None:
    items = {c["name"]: c for c in ok(cat, "/api/cities")["items"]}
    assert list(items) == ["Bengaluru", "Chennai", "Delhi", "Hyderabad", "Mumbai", "Pune"]
    assert items["Bengaluru"]["restaurant_count"] == 4
    assert items["Pune"]["restaurant_count"] == 0
    assert items["Pune"]["reference_point"] is None
    ref = items["Bengaluru"]["reference_point"]
    assert (ref["lat"], ref["lng"]) == reference_point(City.BENGALURU)
    assert "gurugram" in items["Delhi"]["aliases"]


def test_cuisines_overall_and_per_city(cat: TestClient) -> None:
    every = {c["name"]: c["restaurant_count"] for c in ok(cat, "/api/cuisines")["items"]}
    assert every == {"Biryani": 1, "North Indian": 3, "South Indian": 1, "Street Food": 1}
    delhi = ok(cat, "/api/cuisines", city="gurgaon")["items"]
    assert delhi == [{"name": "North Indian", "restaurant_count": 1}]


# --- default results ------------------------------------------------------------


def test_default_search_shows_only_restaurants_accepting_orders(cat: TestClient) -> None:
    body = ok(cat, "/api/restaurants", **BLR)
    # R802 is outside its 18:00-02:00 hours at 13:00, R803 has is_open=false
    assert restaurant_ids(body) == ["R801", "R804"]
    assert body["total"] == 2
    assert any("2 more restaurant(s) match but are not accepting orders" in n
               for n in body["applied_filters"]["notes"])  # fmt: skip
    # Unavailable dishes are not offered by default.
    assert "D8006" not in all_matching_dish_ids(body)


def test_result_fields(cat: TestClient) -> None:
    r801 = ok(cat, "/api/restaurants", **BLR)["items"][0]
    assert r801["cuisine"] == "South Indian"
    assert r801["rating"] == 4.5
    assert r801["availability"] == {
        "is_open": True,
        "within_opening_hours": True,
        "accepting_orders": True,
        "status": "open",
        "closes_at": "2026-12-22T23:00:00+05:30",
        "opens_next_at": None,
    }
    assert r801["opening_hours"] == {
        "opens": "10:00", "closes": "23:00", "overnight": False, "timezone": "Asia/Kolkata",
    }  # fmt: skip
    assert r801["delivery"] == {"in_your_city": True, "distance_km": 5.071, "travel_minutes": 16}
    assert r801["listing_text"] == {
        "description": "Spice Route serves South Indian.",
        "trust": "untrusted_restaurant_text",
        "suspicious_content_removed": False,
    }
    dosa = next(d for d in r801["matching_dishes"] if d["id"] == "D8001")
    assert dosa["price"] == 120.0
    assert dosa["price_paise"] == 12000
    assert dosa["veg_type"] == "veg"
    assert dosa["suitable_diets"] == ["veg", "eggetarian", "nonveg"]
    assert dosa["allergens"] == ["dairy"]
    assert dosa["spice_level"] == 2
    assert dosa["prep_minutes"] == 12
    assert dosa["eta_minutes"] == 12 + 16
    assert r801["fastest_eta_minutes"] == 5 + 16  # Express Thali
    assert r801["dish_count"] == 7


def test_applied_filters_describe_the_eta_model_and_moment(cat: TestClient) -> None:
    applied = ok(cat, "/api/restaurants", city="Bengaluru")["applied_filters"]
    assert applied["delivery_location"] == {
        "lat": 13.005, "lng": 77.62, "source": "city_reference",
    }  # fmt: skip
    assert applied["eta_model"]["speed_kmh"] == 20.0
    assert applied["eta_model"]["portions_per_batch"] == 4
    assert applied["opening_hours_enforced"] is True
    assert applied["evaluated_at"] == "2026-12-22T13:00:00+05:30"


# --- the four diets and Jain suitability ---------------------------------------


@pytest.mark.parametrize(
    ("diet", "expected"),
    [
        ("veg", {"D8001", "D8002", "D8003", "D8007", "D8031"}),
        ("jain", {"D8003"}),
        ("eggetarian", {"D8001", "D8002", "D8003", "D8004", "D8007", "D8031"}),
        ("nonveg", {"D8001", "D8002", "D8003", "D8004", "D8005", "D8007", "D8031", "D8032"}),
    ],
)
def test_diet_filters(cat: TestClient, diet: str, expected: set[str]) -> None:
    assert all_matching_dish_ids(ok(cat, "/api/restaurants", diet=diet, **BLR)) == expected
    assert set(dish_ids(ok(cat, "/api/dishes", diet=diet, city="Bengaluru", limit=100))) == expected


def test_jain_flag_and_exact_classification(cat: TestClient) -> None:
    assert dish_ids(ok(cat, "/api/dishes", city="Bengaluru", jain="true")) == ["D8003"]
    egg_only = ok(cat, "/api/dishes", city="Bengaluru", veg_type="egg")
    assert dish_ids(egg_only) == ["D8004"]
    nonveg_only = ok(cat, "/api/dishes", city="Bengaluru", veg_type="nonveg")
    assert dish_ids(nonveg_only) == ["D8005"]  # D8032 has unknown veg_type


def test_profile_diet_applies_without_any_parameter(cat: TestClient) -> None:
    token = eval_token(cat, diet="jain", allergens=[], city="Bengaluru", budget=None)
    body = ok(cat, "/api/dishes", token, limit=100)
    assert dish_ids(body) == ["D8003"]
    assert body["applied_filters"]["diet"] == "jain"
    assert body["applied_filters"]["diet_source"] == "profile"


def test_request_cannot_weaken_the_profile_diet(cat: TestClient) -> None:
    token = eval_token(cat, diet="veg", allergens=[], city="Bengaluru", budget=None)
    body = ok(cat, "/api/dishes", token, diet="nonveg", limit=100)
    assert "D8005" not in dish_ids(body)  # Chicken Chettinad
    assert body["applied_filters"]["diet"] == "veg"
    assert any("profile diet (veg) was kept" in n for n in body["applied_filters"]["notes"])
    # ...but it can make it stricter.
    stricter = ok(cat, "/api/dishes", token, diet="jain", limit=100)
    assert dish_ids(stricter) == ["D8003"]


# --- allergens ----------------------------------------------------------------


def test_allergen_exclusion_by_request(cat: TestClient) -> None:
    body = ok(cat, "/api/dishes", city="Bengaluru", exclude_allergens="peanuts,milk", limit=100)
    found = set(dish_ids(body))
    assert not found & {"D8001", "D8002"}  # dairy, peanut
    assert "D8032" not in found  # unknown allergens are never safe (P08)
    assert {"D8003", "D8004", "D8005", "D8007", "D8031"} <= found
    assert body["applied_filters"]["excluded_allergens"] == ["dairy", "peanut"]


def test_profile_allergens_are_added_to_request_allergens(cat: TestClient) -> None:
    token = eval_token(cat, diet="nonveg", allergens=["egg"], city="Bengaluru", budget=None)
    body = ok(cat, "/api/dishes", token, exclude_allergens="peanut", limit=100)
    assert body["applied_filters"]["excluded_allergens"] == ["egg", "peanut"]
    assert not set(dish_ids(body)) & {"D8002", "D8004", "D8032"}


def test_untracked_allergy_hides_everything_and_says_why(cat: TestClient) -> None:
    token = eval_token(cat, diet="nonveg", allergens=["fish"], city="Gurugram", budget=None)
    body = ok(cat, "/api/dishes", token)
    assert body["total"] == 0
    assert body["applied_filters"]["unverifiable_allergens"] == ["fish"]
    assert any("does not track fish" in n for n in body["applied_filters"]["notes"])


def test_unknown_allergen_word_is_rejected(cat: TestClient) -> None:
    response = get(cat, "/api/dishes", city="Bengaluru", exclude_allergens="penauts")
    assert response.status_code == 422


# --- price, ETA, spice, rating: always on the SAME dish ------------------------


def test_cheap_and_fast_must_be_the_same_dish(cat: TestClient) -> None:
    cheap = ok(cat, "/api/restaurants", max_price=150, **BLR)
    fast = ok(cat, "/api/restaurants", max_eta_minutes=25, **BLR)
    both = ok(cat, "/api/restaurants", max_price=150, max_eta_minutes=25, **BLR)
    assert "R801" in restaurant_ids(cheap)  # Masala Dosa ₹120, 28 min
    assert "R801" in restaurant_ids(fast)  # Express Thali ₹400, 21 min
    assert restaurant_ids(both) == []  # no single dish is both
    assert both["total"] == 0


def test_combined_budget_and_eta(cat: TestClient) -> None:
    body = ok(cat, "/api/dishes", city="Bengaluru", max_price=150, max_eta_minutes=30, limit=100)
    assert dish_ids(body) == ["D8001", "D8004"]  # rating 4.4 then 4.0
    for dish in body["items"]:
        assert dish["price"] <= 150
        assert dish["eta_minutes"] <= 30


def test_profile_budget_caps_the_price_and_cannot_be_raised(cat: TestClient) -> None:
    token = eval_token(cat, diet="nonveg", allergens=[], city="Bengaluru", budget=150)
    body = ok(cat, "/api/dishes", token, max_price=1000, limit=100)
    assert body["applied_filters"]["max_price"] == 150.0
    assert body["applied_filters"]["max_price_source"] == "profile_budget_and_request"
    assert all(d["price"] <= 150 for d in body["items"])
    assert any("above your default budget" in n for n in body["applied_filters"]["notes"])
    lower = ok(cat, "/api/dishes", token, max_price=125, limit=100)
    assert dish_ids(lower) == ["D8001"]


def test_spice_and_rating_filters(cat: TestClient) -> None:
    spicy = ok(cat, "/api/dishes", city="Bengaluru", min_spice=4, limit=100)
    assert dish_ids(spicy) == ["D8005"]
    mild = ok(cat, "/api/dishes", city="Bengaluru", max_spice=1, limit=100)
    assert set(dish_ids(mild)) == {"D8003", "D8007"}
    rated = ok(cat, "/api/restaurants", city="Bengaluru", min_restaurant_rating=4.0)
    assert restaurant_ids(rated) == ["R801"]
    good_dishes = ok(cat, "/api/dishes", city="Bengaluru", min_dish_rating=4.5, limit=100)
    assert set(dish_ids(good_dishes)) == {"D8002", "D8005"}


def test_invalid_filter_values(cat: TestClient) -> None:
    for params in (
        {"max_price": "-5"},
        {"max_price": "abc"},
        {"max_price": "12.345"},
        {"min_spice": 6},
        {"min_spice": 4, "max_spice": 2},
        {"min_dish_rating": 5.5},
        {"max_eta_minutes": 0},
        {"limit": 0},
        {"limit": 101},
        {"offset": -1},
        {"sort": "random"},
        {"diet": "vegan"},
        {"city": "Atlantis"},
        {"max_prce": 100},  # misspelt: refused, not ignored
    ):
        response = get(cat, "/api/restaurants", **params)
        assert response.status_code == 422, params
        assert error_code(response) == "validation_error"


# --- name search -----------------------------------------------------------------


def test_dish_names_are_searchable_through_restaurant_search(cat: TestClient) -> None:
    body = ok(cat, "/api/restaurants", city="Bengaluru", q="dosa", dishes_per_restaurant=25)
    assert restaurant_ids(body) == ["R801"]
    assert all_matching_dish_ids(body) == {"D8001", "D8002", "D8004"}


def test_restaurant_name_and_cuisine_are_searchable(cat: TestClient) -> None:
    by_name = ok(
        cat, "/api/restaurants", city="Bengaluru", q="spice route", **{"dishes_per_restaurant": 25}
    )
    assert restaurant_ids(by_name) == ["R801"]
    assert len(by_name["items"][0]["matching_dishes"]) == 6  # every available dish
    by_cuisine = ok(cat, "/api/restaurants", city="Bengaluru", q="north indian")
    assert restaurant_ids(by_cuisine) == ["R804"]


def test_restaurant_names_match_in_restaurant_search_only(cat: TestClient) -> None:
    # "Far Away Dhaba" has no dish called dhaba. Restaurant search finds the
    # restaurant by name; dish search must not return its dal and curry.
    by_name = ok(cat, "/api/restaurants", city="Bengaluru", q="dhaba", dishes_per_restaurant=25)
    assert restaurant_ids(by_name) == ["R804"]
    assert all_matching_dish_ids(by_name) == {"D8031", "D8032"}
    assert ok(cat, "/api/dishes", city="Bengaluru", q="dhaba")["total"] == 0
    # Dish search still uses the cuisine: "biryani" (dish names) and
    # "south indian" (cuisine) both work.
    biryanis = ok(cat, "/api/dishes", city="Bengaluru", q="biryanis", include_closed="true")
    assert dish_ids(biryanis) == ["D8012", "D8011"]
    south = ok(cat, "/api/dishes", city="Bengaluru", q="south indian dosa", limit=100)
    assert set(dish_ids(south)) == {"D8001", "D8002", "D8004"}


def test_cuisine_filter(cat: TestClient) -> None:
    assert restaurant_ids(
        ok(cat, "/api/restaurants", city="Bengaluru", cuisine="south indian")
    ) == ["R801"]
    response = get(cat, "/api/restaurants", cuisine="Martian")
    assert response.status_code == 422
    assert error_code(response) == "unknown_cuisine"


def test_no_matching_dishes(cat: TestClient) -> None:
    for params in ({"q": "sushi"}, {"diet": "jain", "min_spice": 5}, {"max_price": 10}):
        body = ok(cat, "/api/restaurants", city="Bengaluru", **params)
        assert (body["items"], body["total"], body["next_offset"]) == ([], 0, None)
    pune = ok(cat, "/api/restaurants", city="Pune")
    assert pune["total"] == 0
    assert pune["applied_filters"]["delivery_location"] is None


# --- city isolation ---------------------------------------------------------------


def test_anonymous_search_is_limited_to_the_requested_city(cat: TestClient) -> None:
    delhi = ok(cat, "/api/dishes", city="Delhi", limit=100)
    assert {d["restaurant"]["city"] for d in delhi["items"]} == {"Delhi"}
    everywhere = ok(cat, "/api/restaurants")
    assert {r["city"] for r in everywhere["items"]} == {"Bengaluru", "Delhi", "Mumbai"}
    assert everywhere["items"][0]["delivery"]["travel_minutes"] is None  # no location


def test_logged_in_search_is_limited_to_the_users_city(cat: TestClient) -> None:
    token = eval_token(cat, diet="nonveg", allergens=[], city="Gurugram", budget=None)
    body = ok(cat, "/api/restaurants", token)
    assert restaurant_ids(body) == ["R811"]
    assert body["applied_filters"]["city"] == "Delhi"
    assert body["applied_filters"]["city_source"] == "profile"
    assert ok(cat, "/api/restaurants", token, city="new delhi")["total"] == 1  # alias = same city


def test_logged_in_user_cannot_search_another_city(cat: TestClient) -> None:
    token = eval_token(cat, diet="nonveg", allergens=[], city="Gurugram", budget=None)
    response = get(cat, "/api/restaurants", token, city="Mumbai")
    assert response.status_code == 422
    assert error_code(response) == "city_not_your_delivery_city"


def test_direct_lookups_show_other_cities_without_eta(cat: TestClient) -> None:
    token = eval_token(cat, diet="nonveg", allergens=[], city="Gurugram", budget=None)
    detail = ok(cat, "/api/restaurants/R801", token)
    assert detail["delivery"]["in_your_city"] is False
    assert detail["delivery"]["travel_minutes"] is None
    menu = ok(cat, "/api/restaurants/R801/menu", token)
    assert menu["total"] == 6
    assert all(d["eta_minutes"] is None for d in menu["items"])
    assert any("cannot deliver to you" in n for n in menu["applied_filters"]["notes"])


# --- delivery location and ETA ----------------------------------------------------


def test_logged_in_eta_uses_the_saved_delivery_address(cat: TestClient) -> None:
    token = register_token(cat, city="Bengaluru")
    patch = {"address": {"line1": "Near Spice Route", "lat": 12.971, "lng": 77.591}}
    assert cat.patch("/api/profile", headers=bearer(token), json=patch).status_code == 200
    body = ok(cat, "/api/restaurants", token, sort="distance")
    assert body["applied_filters"]["delivery_location"]["source"] == "delivery_address"
    first = body["items"][0]
    assert first["id"] == "R801"
    expected_km = distance_km(Coordinates(12.971, 77.591), Coordinates(12.970, 77.590))
    assert first["delivery"]["distance_km"] == expected_km
    assert first["delivery"]["travel_minutes"] == travel_minutes(expected_km, 20)


def test_anonymous_coordinates_inside_the_city(cat: TestClient) -> None:
    body = ok(
        cat, "/api/restaurants", city="Bengaluru", lat=12.99, lng=77.61, include_closed="true"
    )
    assert body["applied_filters"]["delivery_location"]["source"] == "request"
    r802 = next(r for r in body["items"] if r["id"] == "R802")
    assert r802["delivery"]["distance_km"] == 0.0


@pytest.mark.parametrize(
    ("params", "code"),
    [
        ({"city": "Bengaluru", "lat": 91, "lng": 77}, "validation_error"),
        ({"city": "Bengaluru", "lat": 12.9, "lng": 181}, "validation_error"),
        ({"city": "Bengaluru", "lat": 12.9}, "validation_error"),
        ({"city": "Bengaluru", "lng": 77.6}, "validation_error"),
        ({"city": "Bengaluru", "lat": "nan", "lng": 77.6}, "validation_error"),
        ({"city": "Bengaluru", "lat": "north", "lng": 77.6}, "validation_error"),
        ({"city": "Bengaluru", "lat": 19.07, "lng": 72.88}, "location_outside_city"),
        ({"lat": 12.97, "lng": 77.59}, "location_needs_city"),
    ],
)
def test_invalid_coordinates(cat: TestClient, params: dict, code: str) -> None:
    response = get(cat, "/api/restaurants", **params)
    assert response.status_code == 422
    assert error_code(response) == code


def test_logged_in_users_cannot_send_coordinates(cat: TestClient) -> None:
    token = eval_token(cat)
    response = get(cat, "/api/restaurants", token, lat=28.6, lng=77.2)
    assert error_code(response) == "location_from_profile"


def test_eta_filters_and_sorts_need_a_location(cat: TestClient) -> None:
    for params in ({"max_eta_minutes": 30}, {"sort": "eta"}, {"sort": "distance"}):
        response = get(cat, "/api/restaurants", **params)
        assert response.status_code == 422
        assert error_code(response) == "delivery_location_needed"


def test_delivery_speed_is_configurable(catalog: None, make_settings: Callable[..., Any]) -> None:
    app = create_app(make_settings(delivery_speed_kmh=40))
    from app.api.deps import get_now

    app.dependency_overrides[get_now] = lambda: AT_LUNCH
    with TestClient(app) as client:
        r801 = ok(client, "/api/restaurants/R801")
    assert r801["delivery"]["travel_minutes"] == travel_minutes(5.071, 40) == 8
    assert r801["applied_filters"]["eta_model"]["speed_kmh"] == 40.0


# --- closed restaurants and opening hours --------------------------------------


def test_closed_restaurant_is_shown_only_on_request(cat: TestClient) -> None:
    body = ok(cat, "/api/restaurants", city="Bengaluru", include_closed="true")
    statuses = {r["id"]: r["availability"]["status"] for r in body["items"]}
    assert statuses == {
        "R801": "open",
        "R802": "outside_opening_hours",
        "R803": "closed_by_restaurant",
        "R804": "open",
    }
    # recommended order puts restaurants accepting orders first
    assert restaurant_ids(body)[:2] == ["R801", "R804"]
    r803 = next(r for r in body["items"] if r["id"] == "R803")
    assert r803["availability"]["is_open"] is False
    assert r803["availability"]["within_opening_hours"] is True


def test_overnight_restaurant_through_the_day(
    cat: TestClient, set_now: Callable[[Any], None]
) -> None:
    def r802() -> dict:
        return ok(cat, "/api/restaurants/R802")["availability"]

    set_now(ist(13, 0))
    assert r802()["accepting_orders"] is False
    assert r802()["opens_next_at"] == "2026-12-22T18:00:00+05:30"
    set_now(ist(18, 0))
    assert r802()["accepting_orders"] is True
    assert r802()["closes_at"] == "2026-12-23T02:00:00+05:30"  # tomorrow
    set_now(ist(1, 30, day=23))
    assert r802()["accepting_orders"] is True
    assert r802()["closes_at"] == "2026-12-23T02:00:00+05:30"  # today
    set_now(ist(2, 0, day=23))
    assert r802()["accepting_orders"] is False
    assert r802()["opens_next_at"] == "2026-12-23T18:00:00+05:30"


def test_late_night_search_finds_only_the_overnight_restaurant(
    cat: TestClient, set_now: Callable[[Any], None]
) -> None:
    set_now(ist(23, 30))
    body = ok(cat, "/api/restaurants", city="Bengaluru")
    assert restaurant_ids(body) == ["R802"]
    day = ok(cat, "/api/restaurants/R801")["availability"]
    assert day["status"] == "outside_opening_hours"
    assert day["opens_next_at"] == "2026-12-23T10:00:00+05:30"


def test_opening_hours_can_be_report_only(catalog: None, make_settings: Callable[..., Any]) -> None:
    app = create_app(make_settings(enforce_opening_hours=False))
    from app.api.deps import get_now

    app.dependency_overrides[get_now] = lambda: AT_LUNCH
    with TestClient(app) as client:
        body = ok(client, "/api/restaurants", city="Bengaluru")
    assert restaurant_ids(body) == ["R801", "R802", "R804"]  # R803 is_open=false: still closed
    r802 = next(r for r in body["items"] if r["id"] == "R802")
    assert r802["availability"]["within_opening_hours"] is False
    assert r802["availability"]["accepting_orders"] is True
    assert body["applied_filters"]["opening_hours_enforced"] is False


# --- sorting and pagination ----------------------------------------------------------


@pytest.mark.parametrize(
    ("sort", "expected"),
    [
        ("recommended", ["R801", "R804", "R803", "R802"]),  # accepting first, then rating
        ("rating", ["R803", "R801", "R802", "R804"]),
        ("eta", ["R801", "R802", "R803", "R804"]),  # 21, 31, 40, 56 min
        ("price", ["R801", "R804", "R802", "R803"]),  # ₹120, ₹150, ₹220, ₹260
        ("distance", ["R802", "R801", "R803", "R804"]),
        ("name", ["R803", "R804", "R802", "R801"]),
    ],
)
def test_restaurant_sorts(cat: TestClient, sort: str, expected: list[str]) -> None:
    body = ok(cat, "/api/restaurants", city="Bengaluru", include_closed="true", sort=sort)
    assert restaurant_ids(body) == expected


def test_dish_sort_ties_are_broken_by_id(cat: TestClient) -> None:
    body = ok(cat, "/api/dishes", city="Bengaluru", sort="rating", limit=100)
    ratings = [(d["rating"], d["id"]) for d in body["items"]]
    assert ratings == sorted(ratings, key=lambda x: (-x[0], x[1]))
    four = [d for r, d in ratings if r == 4.0]
    assert four == ["D8004", "D8007", "D8032"]


@pytest.mark.parametrize(
    ("path", "params"),
    [
        ("/api/dishes", {"city": "Bengaluru", "include_closed": "true"}),
        ("/api/dishes", {"include_closed": "true", "sort": "price"}),
        ("/api/restaurants", {"include_closed": "true"}),
        ("/api/restaurants/R801/menu", {"include_unavailable": "true", "sort": "name"}),
    ],
)
def test_pages_are_stable_and_never_overlap(cat: TestClient, path: str, params: dict) -> None:
    full = ok(cat, path, limit=100, **params)
    seen: list[str] = []
    offset: int | None = 0
    while offset is not None:
        page = ok(cat, path, limit=2, offset=offset, **params)
        assert page["total"] == full["total"]
        seen += [item["id"] for item in page["items"]]
        offset = page["next_offset"]
    assert seen == [item["id"] for item in full["items"]]
    assert len(seen) == len(set(seen)) == full["total"]
    assert ok(cat, path, limit=100, **params)["items"] == full["items"]  # repeatable


def test_offset_past_the_end_is_an_empty_page(cat: TestClient) -> None:
    body = ok(cat, "/api/dishes", city="Bengaluru", offset=500)
    assert (body["items"], body["next_offset"]) == ([], None)
    assert body["total"] > 0


# --- menus ----------------------------------------------------------------------------


def test_menu_hides_unsuitable_dishes_for_the_profile(cat: TestClient) -> None:
    token = eval_token(cat, diet="veg", allergens=["peanuts"], city="Bengaluru", budget=None)
    menu = ok(cat, "/api/restaurants/R801/menu", token)
    assert dish_ids(menu) == ["D8001", "D8003", "D8007"]
    assert menu["hidden_dish_count"] == 4  # peanut dosa, egg dosa, chicken, unavailable idli
    assert menu["restaurant"]["id"] == "R801"


def test_menu_can_show_unsuitable_dishes_with_reasons(cat: TestClient) -> None:
    token = eval_token(cat, diet="veg", allergens=["peanuts"], city="Bengaluru", budget=200)
    menu = ok(cat, "/api/restaurants/R801/menu", token, include_unsuitable="true", sort="name")
    by_id = {d["id"]: d for d in menu["items"]}
    assert len(by_id) == 7
    assert by_id["D8001"]["matches"] is True
    assert by_id["D8001"]["reasons"] == []
    assert by_id["D8002"]["reasons"] == ["allergen:peanut"]
    assert by_id["D8004"]["reasons"] == ["diet"]
    assert by_id["D8005"]["reasons"] == ["diet", "price"]
    assert by_id["D8006"]["reasons"] == ["unavailable"]
    assert by_id["D8007"]["reasons"] == ["price"]


def test_menu_of_a_closed_restaurant_is_still_readable(cat: TestClient) -> None:
    menu = ok(cat, "/api/restaurants/R803/menu")
    assert menu["restaurant"]["availability"]["status"] == "closed_by_restaurant"
    assert dish_ids(menu) == ["D8021"]
    assert any("not accepting orders" in n for n in menu["applied_filters"]["notes"])


def test_menu_filters_and_eta_from_the_city_reference(cat: TestClient) -> None:
    menu = ok(cat, "/api/restaurants/R801/menu", max_eta_minutes=28, sort="eta")
    assert [(d["id"], d["eta_minutes"]) for d in menu["items"]] == [
        ("D8007", 21), ("D8001", 28), ("D8004", 28),
    ]  # fmt: skip


# --- details and ids ----------------------------------------------------------------------


def test_restaurant_detail(cat: TestClient) -> None:
    token = eval_token(cat, diet="jain", allergens=[], city="Bengaluru", budget=None)
    detail = ok(cat, "/api/restaurants/r801", token)  # lower-case id accepted
    assert detail["id"] == "R801"
    assert detail["dish_count"] == 7
    assert detail["suitable_dish_count"] == 1  # Jain Thali
    assert detail["delivery"]["travel_minutes"] == 16


def test_dish_detail_explains_suitability(cat: TestClient) -> None:
    token = eval_token(cat, diet="veg", allergens=["dairy"], city="Bengaluru", budget=None)
    dish = ok(cat, "/api/dishes/D8001", token)
    assert dish["restaurant"]["id"] == "R801"
    assert dish["matches"] is False
    assert dish["reasons"] == ["allergen:dairy"]
    assert dish["eta_minutes"] == 28
    anonymous = ok(cat, "/api/dishes/d8003")
    assert (anonymous["id"], anonymous["matches"], anonymous["reasons"]) == ("D8003", True, [])


@pytest.mark.parametrize(
    ("path", "status", "code"),
    [
        ("/api/restaurants/R999", 404, "restaurant_not_found"),
        ("/api/restaurants/R999/menu", 404, "restaurant_not_found"),
        ("/api/dishes/D9999", 404, "dish_not_found"),
        ("/api/restaurants/R8011234567", 422, "validation_error"),
        ("/api/restaurants/R80%3B1", 422, "validation_error"),
        ("/api/dishes/D80%27%20OR%201%3D1", 422, "validation_error"),
        ("/api/restaurants/%20", 422, "validation_error"),
    ],
)
def test_invalid_ids(cat: TestClient, path: str, status: int, code: str) -> None:
    response = cat.get(path)
    assert response.status_code == status
    assert error_code(response) == code


@pytest.mark.parametrize(
    ("sort", "key"),
    [
        ("price", lambda d: (d["price"], d["id"])),
        ("price_desc", lambda d: (-d["price"], d["id"])),
        ("eta", lambda d: (d["eta_minutes"], d["id"])),
        ("name", lambda d: (d["name"].lower(), d["id"])),
    ],
)
def test_dish_sorts(cat: TestClient, sort: str, key: Callable[[dict], tuple]) -> None:
    items = ok(cat, "/api/dishes", city="Bengaluru", sort=sort, limit=100)["items"]
    assert len(items) == 8
    assert items == sorted(items, key=key)
