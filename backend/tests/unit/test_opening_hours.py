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


# --- hours_status: open now? closes when? opens next when? (Asia/Kolkata) ---

from datetime import UTC, datetime, timedelta  # noqa: E402

from app.domain.opening_hours import OpeningHours, hours_status  # noqa: E402
from app.utils.time import IST  # noqa: E402

DAY_HOURS = OpeningHours(time(10, 0), time(23, 0))
NIGHT_HOURS = OpeningHours(time(18, 0), time(2, 0))


def _ist(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=IST)


@pytest.mark.parametrize(
    ("moment", "open_", "closes", "opens_next"),
    [
        (_ist(22, 9, 59), False, None, _ist(22, 10)),
        (_ist(22, 10, 0), True, _ist(22, 23), None),
        (_ist(22, 22, 59), True, _ist(22, 23), None),
        (_ist(22, 23, 0), False, None, _ist(23, 10)),  # closing minute is closed
        (_ist(22, 23, 30), False, None, _ist(23, 10)),
    ],
)
def test_daytime_status(
    moment: datetime, open_: bool, closes: datetime | None, opens_next: datetime | None
) -> None:
    status = hours_status(DAY_HOURS, moment)
    assert (status.within_hours, status.closes_at, status.opens_next_at) == (
        open_,
        closes,
        opens_next,
    )


@pytest.mark.parametrize(
    ("moment", "open_", "closes", "opens_next"),
    [
        (_ist(22, 17, 59), False, None, _ist(22, 18)),
        (_ist(22, 18, 0), True, _ist(23, 2), None),  # closes TOMORROW at 02:00
        (_ist(22, 23, 59), True, _ist(23, 2), None),
        (_ist(23, 0, 0), True, _ist(23, 2), None),  # after midnight: same session
        (_ist(23, 1, 59), True, _ist(23, 2), None),
        (_ist(23, 2, 0), False, None, _ist(23, 18)),
        (_ist(23, 12, 0), False, None, _ist(23, 18)),
    ],
)
def test_overnight_status(
    moment: datetime, open_: bool, closes: datetime | None, opens_next: datetime | None
) -> None:
    status = hours_status(NIGHT_HOURS, moment)
    assert (status.within_hours, status.closes_at, status.opens_next_at) == (
        open_,
        closes,
        opens_next,
    )


def test_status_uses_ist_whatever_the_input_time_zone() -> None:
    # 17:45 UTC is 23:15 IST: day restaurants are closed, overnight ones open.
    moment = datetime(2026, 12, 22, 17, 45, tzinfo=UTC)
    assert not hours_status(DAY_HOURS, moment).within_hours
    assert hours_status(NIGHT_HOURS, moment).within_hours
    assert hours_status(NIGHT_HOURS, moment).closes_at.utcoffset() == timedelta(hours=5, minutes=30)


def test_month_and_year_boundaries() -> None:
    status = hours_status(DAY_HOURS, datetime(2026, 12, 31, 23, 30, tzinfo=IST))
    assert status.opens_next_at == datetime(2027, 1, 1, 10, 0, tzinfo=IST)
    assert hours_status(NIGHT_HOURS, datetime(2026, 12, 31, 20, 0, tzinfo=IST)).closes_at == (
        datetime(2027, 1, 1, 2, 0, tzinfo=IST)
    )


def test_no_hours_means_no_time_limit() -> None:
    status = hours_status(None, _ist(22, 4))
    assert (status.within_hours, status.closes_at, status.opens_next_at) == (True, None, None)


def test_naive_time_and_empty_range_are_refused() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        hours_status(DAY_HOURS, datetime(2026, 12, 22, 12, 0))  # noqa: DTZ001
    with pytest.raises(ValueError):
        OpeningHours(time(10, 0), time(10, 0))
