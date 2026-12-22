"""Parsing opening hours, including ranges that cross midnight."""

from datetime import time

import pytest

from app.dataset.opening_hours import parse_opening_hours


def test_parse_daytime_range() -> None:
    hours = parse_opening_hours("10:00-23:00")
    assert hours.opens == time(10, 0)
    assert hours.closes == time(23, 0)
    assert not hours.crosses_midnight
    assert hours.as_text() == "10:00-23:00"


@pytest.mark.parametrize(
    ("moment", "expected"),
    [(time(9, 59), False), (time(10, 0), True), (time(22, 59), True), (time(23, 0), False)],
)
def test_daytime_boundaries(moment: time, expected: bool) -> None:
    assert parse_opening_hours("10:00-23:00").is_open_at(moment) is expected


@pytest.mark.parametrize(
    ("moment", "expected"),
    [
        (time(17, 59), False),
        (time(18, 0), True),
        (time(23, 59), True),
        (time(0, 0), True),
        (time(1, 59), True),
        (time(2, 0), False),
        (time(12, 0), False),
    ],
)
def test_range_crossing_midnight(moment: time, expected: bool) -> None:
    hours = parse_opening_hours("18:00-02:00")
    assert hours.crosses_midnight
    assert hours.is_open_at(moment) is expected


@pytest.mark.parametrize(
    "value",
    ["", "10-23", "10:00 to 23:00", "25:00-23:00", "10:61-23:00", "10:00-10:00", "1:00-2:00"],
)
def test_invalid_opening_hours_are_rejected(value: str) -> None:
    with pytest.raises(ValueError, match="opening hours"):
        parse_opening_hours(value)
