from datetime import UTC, datetime, timedelta

import pytest

from app.utils.time import IST, to_ist, utc_now


def test_utc_now_is_timezone_aware_utc() -> None:
    now = utc_now()
    assert now.tzinfo is not None
    assert now.utcoffset() == timedelta(0)


def test_to_ist_adds_five_and_a_half_hours() -> None:
    noon_utc = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)
    in_ist = to_ist(noon_utc)
    assert in_ist.utcoffset() == timedelta(hours=5, minutes=30)
    assert (in_ist.hour, in_ist.minute) == (17, 30)
    assert in_ist == noon_utc  # same instant, different wall-clock time
    assert in_ist.tzinfo is IST


def test_to_ist_rejects_naive_datetimes() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        to_ist(datetime(2026, 12, 22, 12, 0))  # noqa: DTZ001  (naive on purpose)
