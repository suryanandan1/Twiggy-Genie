"""Query-parameter models of the catalogue endpoints (app/schemas/catalog.py)."""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.domain.dietary import Diet
from app.domain.geography import City
from app.schemas.catalog import (
    DishSearchParams,
    LocationParams,
    MenuParams,
    RestaurantSearchParams,
)


def test_defaults() -> None:
    params = RestaurantSearchParams()
    assert (params.limit, params.offset, params.sort) == (20, 0, "recommended")
    assert params.dishes_per_restaurant == 3
    assert params.include_closed is False
    assert MenuParams().limit == 25


@pytest.mark.parametrize(("lat", "lng"), [(12.9, None), (None, 77.5)])
def test_coordinates_come_in_pairs(lat: float | None, lng: float | None) -> None:
    with pytest.raises(ValidationError):
        LocationParams(lat=lat, lng=lng)


@pytest.mark.parametrize(
    ("lat", "lng"), [(90.1, 0), (0, -180.1), (float("nan"), 0), (0, float("inf"))]
)
def test_coordinates_must_be_real_places(lat: float, lng: float) -> None:
    with pytest.raises(ValidationError):
        LocationParams(lat=lat, lng=lng)


def test_synonyms_are_normalised() -> None:
    params = DishSearchParams(
        city="Bangalore", diet="vegetarian", exclude_allergens="peanuts, Milk"
    )
    assert params.city is City.BENGALURU
    assert params.diet is Diet.VEG
    # Words are checked here and mapped to canonical allergens by the service.
    assert params.exclude_allergens == ["peanuts", "Milk"]


@pytest.mark.parametrize(
    ("raw", "rupees"),
    [("300", Decimal(300)), ("299.50", Decimal("299.50")), (250, Decimal(250))],
)
def test_max_price(raw: object, rupees: Decimal) -> None:
    assert DishSearchParams(max_price=raw).max_price == rupees


@pytest.mark.parametrize(
    "raw", ["0", "-1", "+5", "abc", "1e3", "100001", "12.345", "NaN", "Infinity", "", True]
)
def test_bad_max_price(raw: object) -> None:
    with pytest.raises(ValidationError):
        DishSearchParams(max_price=raw)


def test_blank_query_means_no_query() -> None:
    assert DishSearchParams(q="   ").q is None
    assert DishSearchParams(q="  dosa ").q == "dosa"


def test_spice_range_must_be_ordered() -> None:
    assert DishSearchParams(min_spice=2, max_spice=2).min_spice == 2
    with pytest.raises(ValidationError):
        DishSearchParams(min_spice=4, max_spice=1)


def test_repeated_and_comma_separated_allergens() -> None:
    params = DishSearchParams(exclude_allergens=["peanut", "dairy,gluten", ""])
    assert params.exclude_allergens == ["peanut", "dairy", "gluten"]
    with pytest.raises(ValidationError):
        DishSearchParams(exclude_allergens="peanut,unicorn")


def test_unknown_fields_are_refused() -> None:
    with pytest.raises(ValidationError):
        DishSearchParams(user_id="x")  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        LocationParams(city="Delhi")  # type: ignore[call-arg]
