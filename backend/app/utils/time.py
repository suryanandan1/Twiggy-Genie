"""Time helpers.

Project rules: the database stores UTC; users see Indian Standard Time.
IST is the IANA zone "Asia/Kolkata" (UTC+05:30, no daylight saving). The
``tzdata`` package is pinned in requirements.txt so the zone exists on every
platform, including Windows and slim Docker images.
"""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


def utc_now() -> datetime:
    """The current time as a timezone-aware UTC datetime."""
    return datetime.now(UTC)


def to_ist(value: datetime) -> datetime:
    """Convert an aware datetime to IST for display to users."""
    if value.tzinfo is None:
        raise ValueError("to_ist() needs a timezone-aware datetime")
    return value.astimezone(IST)
