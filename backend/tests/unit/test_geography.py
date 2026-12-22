"""City aliases and distance."""

import pytest

from app.domain.geography import City, haversine_km, normalize_city


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Bengaluru", City.BENGALURU),
        ("bangalore", City.BENGALURU),
        ("  BOMBAY ", City.MUMBAI),
        ("New  Delhi", City.DELHI),
        ("Gurugram", City.DELHI),  # used by the challenge's eval-token example
        ("Gurgaon", City.DELHI),
        ("Noida", City.DELHI),
        ("Madras", City.CHENNAI),
        ("Poona", City.PUNE),
        ("Secunderabad", City.HYDERABAD),
    ],
)
def test_city_aliases(name: str, expected: City) -> None:
    assert normalize_city(name) is expected


def test_every_city_maps_to_itself() -> None:
    for city in City:
        assert normalize_city(city.value) is city


@pytest.mark.parametrize("name", ["", "Kolkata", "London", "Delhi'; --"])
def test_unserved_city_is_rejected(name: str) -> None:
    with pytest.raises(ValueError, match="not served"):
        normalize_city(name)


def test_haversine_zero_distance() -> None:
    assert haversine_km(12.97, 77.59, 12.97, 77.59) == 0.0


def test_haversine_one_degree_of_latitude_is_about_111_km() -> None:
    assert haversine_km(12.0, 77.0, 13.0, 77.0) == pytest.approx(111.2, abs=0.1)


def test_haversine_is_symmetric() -> None:
    a = haversine_km(28.61, 77.21, 19.07, 72.88)
    b = haversine_km(19.07, 72.88, 28.61, 77.21)
    assert a == pytest.approx(b)
    assert 1100 < a < 1200  # Delhi to Mumbai, straight line
