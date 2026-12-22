"""Parse the dataset's ``open_hours`` strings, e.g. "10:00-23:00".

Some restaurants close after midnight ("18:00-02:00"). Such a range wraps
around: it is open from 18:00 until 23:59 and again from 00:00 until 02:00.
Times are restaurant-local, which for every Indian city is IST.
"""

import re
from datetime import time

# The rules live in app/domain/opening_hours.py; re-exported for old imports.
from app.domain.opening_hours import OpeningHours

__all__ = ["OpeningHours", "parse_opening_hours"]

_PATTERN = re.compile(r"^(\d{2}):(\d{2})-(\d{2}):(\d{2})$")


def parse_opening_hours(value: str) -> OpeningHours:
    """Parse "HH:MM-HH:MM". Raises ValueError for anything else, including
    an empty range such as "10:00-10:00"."""
    match = _PATTERN.fullmatch(value.strip())
    if not match:
        raise ValueError(f"opening hours must look like 10:00-23:00, got {value!r}")
    open_h, open_m, close_h, close_m = (int(part) for part in match.groups())
    try:
        opens, closes = time(open_h, open_m), time(close_h, close_m)
    except ValueError as exc:
        raise ValueError(f"invalid time in opening hours {value!r}") from exc
    if opens == closes:
        raise ValueError(f"opening hours {value!r} open and close at the same time")
    return OpeningHours(opens=opens, closes=closes)
