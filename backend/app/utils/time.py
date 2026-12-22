"""Time helpers.

Project rules: the database stores UTC; users see Indian Standard Time.
IST is a fixed UTC+05:30 offset with no daylight saving, so a constant offset
is exact and needs no time-zone database.
"""

from datetime import UTC, datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30), name="IST")


def utc_now() -> datetime:
    """The current time as a timezone-aware UTC datetime."""
    return datetime.now(UTC)


def to_ist(value: datetime) -> datetime:
    """Convert an aware datetime to IST for display to users."""
    if value.tzinfo is None:
        raise ValueError("to_ist() needs a timezone-aware datetime")
    return value.astimezone(IST)
