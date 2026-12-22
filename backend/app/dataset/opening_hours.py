"""Parse the dataset's ``open_hours`` strings, e.g. "10:00-23:00".

Some restaurants close after midnight ("18:00-02:00"). Such a range wraps
around: it is open from 18:00 until 23:59 and again from 00:00 until 02:00.
Times are restaurant-local, which for every Indian city is IST.
"""

import re
from dataclasses import dataclass
from datetime import time

_PATTERN = re.compile(r"^(\d{2}):(\d{2})-(\d{2}):(\d{2})$")


@dataclass(frozen=True)
class OpeningHours:
    opens: time
    closes: time

    @property
    def crosses_midnight(self) -> bool:
        return self.closes < self.opens

    def is_open_at(self, local_time: time) -> bool:
        """Is ``local_time`` (IST) inside the opening hours? The closing time
        itself counts as closed."""
        if self.crosses_midnight:
            return local_time >= self.opens or local_time < self.closes
        return self.opens <= local_time < self.closes

    def as_text(self) -> str:
        return f"{self.opens:%H:%M}-{self.closes:%H:%M}"


def parse_opening_hours(value: str) -> OpeningHours:
    """Parse "HH:MM-HH:MM". Raises ValueError for anything else, including
    an empty range such as "10:00-10:00"."""
    match = _PATTERN.fullmatch(value.strip())
    if not match:
        raise ValueError(f"opening hours must look like 10:00-23:00, got {value!r}")
    open_h, open_m, close_h, close_m = (int(part) for part in match.groups())
    try:
        hours = OpeningHours(opens=time(open_h, open_m), closes=time(close_h, close_m))
    except ValueError as exc:
        raise ValueError(f"invalid time in opening hours {value!r}") from exc
    if hours.opens == hours.closes:
        raise ValueError(f"opening hours {value!r} open and close at the same time")
    return hours
