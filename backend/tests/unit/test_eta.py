"""The ETA engine (app/domain/eta.py): distance, travel, dish and cart ETA."""

import math

import pytest

from app.domain.eta import (
    CartLine,
    Coordinates,
    EtaModel,
    InvalidCoordinatesError,
    cart_eta_minutes,
    cart_prep_minutes,
    dish_eta_minutes,
    distance_km,
    line_prep_minutes,
    travel_minutes,
)

# One degree of latitude on a sphere of radius 6371.0088 km: 2*pi*R/360.
ONE_DEGREE_KM = 111.195


def test_distance_of_one_degree_of_latitude() -> None:
    assert distance_km(Coordinates(12.0, 77.0), Coordinates(13.0, 77.0)) == ONE_DEGREE_KM


def test_distance_is_symmetric_and_zero_for_the_same_point() -> None:
    a, b = Coordinates(12.97, 77.59), Coordinates(12.99, 77.61)
    assert distance_km(a, b) == distance_km(b, a)
    assert distance_km(a, a) == 0.0


def test_distance_between_real_city_points() -> None:
    # Bengaluru and Delhi reference points (cities.json): ~1,740 km apart.
    km = distance_km(Coordinates(12.96801, 77.5871), Coordinates(28.62248, 77.21457))
    assert 1735 < km < 1745


@pytest.mark.parametrize(
    ("km", "speed", "minutes"),
    [
        (0.0, 20, 0),
        (5.0, 20, 15),  # exactly 15:00 -> 15
        (5.01, 20, 16),  # 15:01.8 -> rounded UP
        (5.001, 20, 15),  # 15:00.18 -> 900 s to the nearest second -> 15
        (5.2, 20, 16),  # 15.6 -> 16
        (ONE_DEGREE_KM, 20, 334),  # 333.585 -> 334
        (10.0, 30, 20),
    ],
)
def test_travel_minutes_round_up(km: float, speed: float, minutes: int) -> None:
    assert travel_minutes(km, speed) == minutes


def test_travel_minutes_has_no_floating_point_fuzz() -> None:
    # 0.1 + 0.2 style errors must not turn an exact 3 minutes into 4.
    assert travel_minutes(1.0, 20) == 3
    assert travel_minutes(0.1 * 3 * 10 / 3, 20) == 3


@pytest.mark.parametrize(
    ("km", "speed"), [(-1, 20), (math.nan, 20), (1, 0), (1, -5), (1, math.inf)]
)
def test_travel_minutes_rejects_impossible_input(km: float, speed: float) -> None:
    with pytest.raises(ValueError):
        travel_minutes(km, speed)


def test_dish_eta_is_prep_plus_travel() -> None:
    assert dish_eta_minutes(20, 16) == 36
    with pytest.raises(ValueError):
        dish_eta_minutes(-1, 5)


@pytest.mark.parametrize(
    ("lat", "lng"),
    [
        (91, 0),
        (-90.0001, 0),
        (0, 181),
        (0, -180.5),
        (math.nan, 0),
        (0, math.inf),
        (True, 0),
        ("12", 77),
    ],
)
def test_invalid_coordinates_are_refused(lat: object, lng: object) -> None:
    with pytest.raises(InvalidCoordinatesError):
        Coordinates(lat, lng)  # type: ignore[arg-type]


def test_extreme_but_valid_coordinates_are_accepted() -> None:
    assert distance_km(Coordinates(90, 180), Coordinates(-90, -180)) == pytest.approx(
        20015.1, abs=0.1
    )


# --- preparation time of a cart ---------------------------------------------


@pytest.mark.parametrize(
    ("quantity", "prep"), [(1, 20), (4, 20), (5, 40), (8, 40), (9, 60), (50, 260)]
)
def test_portions_cook_in_batches_of_four(quantity: int, prep: int) -> None:
    assert line_prep_minutes(CartLine(prep_minutes=20, quantity=quantity)) == prep


def test_batch_size_is_configurable() -> None:
    assert line_prep_minutes(CartLine(20, 5), portions_per_batch=10) == 20
    assert line_prep_minutes(CartLine(20, 5), portions_per_batch=1) == 100


def test_different_dishes_cook_in_parallel() -> None:
    lines = [CartLine(12, 2), CartLine(25, 1), CartLine(18, 3)]
    assert cart_prep_minutes(lines) == 25  # the slowest line, not 12 + 25 + 18


def test_documented_cart_example() -> None:
    # docs: 2 x Dosa (12 min) + 6 x Biryani (25 min), 5.2 km at 20 km/h.
    lines = [CartLine(12, 2), CartLine(25, 6)]
    assert cart_prep_minutes(lines) == 50
    assert cart_eta_minutes(lines, travel_minutes(5.2, 20)) == 66


def test_large_quantity_of_a_quick_dish_can_be_the_slowest_line() -> None:
    lines = [CartLine(10, 12), CartLine(25, 1)]  # 10 x 3 batches = 30 > 25
    assert cart_prep_minutes(lines) == 30


def test_empty_cart() -> None:
    assert cart_prep_minutes([]) == 0
    with pytest.raises(ValueError, match="empty cart"):
        cart_eta_minutes([], 10)


@pytest.mark.parametrize("line", [CartLine(10, 0), CartLine(10, -1), CartLine(-5, 1)])
def test_invalid_cart_lines(line: CartLine) -> None:
    with pytest.raises(ValueError):
        line_prep_minutes(line)


def test_eta_model_bundles_the_settings() -> None:
    model = EtaModel(speed_kmh=30, portions_per_batch=2)
    distance, minutes = model.travel(Coordinates(12.0, 77.0), Coordinates(13.0, 77.0))
    assert distance == ONE_DEGREE_KM
    assert minutes == 223  # 222.39 -> 223
    assert model.cart_eta([CartLine(10, 3)], minutes) == 20 + 223
