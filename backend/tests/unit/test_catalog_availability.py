"""Restaurant availability and the order-time "closed" guard (catalog_service).

Uses unsaved Restaurant objects: no database needed.
"""

from datetime import UTC, datetime, time

import pytest

from app.api.deps import get_now
from app.domain.dish_filter import DishCriteria
from app.domain.eta import Coordinates, EtaModel
from app.domain.geography import City
from app.models import Restaurant
from app.services import catalog_service
from app.services.catalog_service import (
    Origin,
    RestaurantClosedError,
    SearchContext,
    ensure_accepting_orders,
    restaurant_availability,
)
from app.utils.time import IST


def _restaurant(**overrides: object) -> Restaurant:
    values: dict = {
        "id": "R900", "name": "Test Kitchen", "city": City.MUMBAI, "lat": 19.07, "lng": 72.88,
        "opens_at": time(10, 0), "closes_at": time(23, 0), "is_open": True,
    }  # fmt: skip
    values.update(overrides)
    return Restaurant(**values)


def _at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, 22, hour, minute, tzinfo=IST).astimezone(UTC)


@pytest.mark.parametrize(
    ("overrides", "hour", "status"),
    [
        ({}, 13, "open"),
        ({}, 23, "outside_opening_hours"),
        ({"is_open": False}, 13, "closed_by_restaurant"),
        ({"is_open": False}, 23, "closed_by_restaurant"),  # the flag wins
        ({"opens_at": time(18, 0), "closes_at": time(2, 0)}, 1, "open"),
        ({"opens_at": None, "closes_at": None}, 4, "open"),  # no hours: P06
    ],
)
def test_availability(overrides: dict, hour: int, status: str) -> None:
    availability = restaurant_availability(_restaurant(**overrides), _at(hour), enforce_hours=True)
    assert availability.status == status
    assert availability.accepting_orders is (status == "open")


def test_report_only_hours_never_reopen_a_restaurant_closed_by_the_data() -> None:
    closed = restaurant_availability(_restaurant(is_open=False), _at(13), enforce_hours=False)
    assert closed.accepting_orders is False
    late = restaurant_availability(_restaurant(), _at(23, 30), enforce_hours=False)
    assert (late.accepting_orders, late.within_opening_hours) == (True, False)


def test_ensure_accepting_orders(make_settings) -> None:  # type: ignore[no-untyped-def]
    settings = make_settings()
    ensure_accepting_orders(_restaurant(), _at(13), settings)  # no error

    with pytest.raises(RestaurantClosedError) as error:
        ensure_accepting_orders(_restaurant(), _at(23, 30), settings)
    assert error.value.status_code == 409
    assert error.value.code == "restaurant_closed"
    assert str(error.value) == "Test Kitchen is closed now; it opens at 10:00 IST."

    with pytest.raises(RestaurantClosedError, match="is not accepting orders"):
        ensure_accepting_orders(_restaurant(is_open=False), _at(13), settings)

    relaxed = make_settings(enforce_opening_hours=False)
    ensure_accepting_orders(_restaurant(), _at(23, 30), relaxed)  # no error


def test_bad_stored_coordinates_give_no_eta_instead_of_an_error() -> None:
    ctx = SearchContext(
        city=City.MUMBAI, city_source="request",
        origin=Origin(Coordinates(19.07, 72.88), "city_reference", City.MUMBAI),
        criteria=DishCriteria(), diet_source=None, max_price_source=None, notes=[],
        now=_at(13), eta=EtaModel(), enforce_hours=True,
    )  # fmt: skip
    view = catalog_service.restaurant_view(_restaurant(lat=float("nan")), ctx)
    assert view.delivery.travel_minutes is None
    assert view.delivery.distance_km is None
    assert view.delivery.in_your_city is True


def test_the_real_clock_is_aware_utc() -> None:
    now = get_now()
    assert now.tzinfo is not None
    assert now.utcoffset().total_seconds() == 0  # type: ignore[union-attr]
