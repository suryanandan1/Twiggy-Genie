"""Restaurant opening hours, evaluated in Asia/Kolkata (IST).

Opening hours are restaurant-local times. Every dataset city is in India,
so "local" is always IST. A range may cross midnight: "18:00-02:00" is open
from 18:00 to midnight AND from midnight to 02:00 the next day. The closing
minute itself counts as closed (a 23:00 close means 22:59 is the last open
minute).

``hours_status`` answers, for one instant: is the restaurant inside its
hours, when does the current session close, and when does it next open.
Restaurants without hours (policy P06) have no time limit.
"""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from app.utils.time import IST


@dataclass(frozen=True)
class OpeningHours:
    opens: time
    closes: time

    def __post_init__(self) -> None:
        if self.opens == self.closes:
            raise ValueError("opening and closing times must differ")

    @property
    def crosses_midnight(self) -> bool:
        return self.closes < self.opens

    def is_open_at(self, local_time: time) -> bool:
        """Is ``local_time`` (IST wall-clock time) inside the opening hours?"""
        if self.crosses_midnight:
            return local_time >= self.opens or local_time < self.closes
        return self.opens <= local_time < self.closes

    def as_text(self) -> str:
        return f"{self.opens:%H:%M}-{self.closes:%H:%M}"


@dataclass(frozen=True)
class HoursStatus:
    within_hours: bool
    # When the current session ends (only while within hours), in IST.
    closes_at: datetime | None
    # When the restaurant next opens (only while outside hours), in IST.
    opens_next_at: datetime | None


def _at(day: date, moment: time) -> datetime:
    return datetime.combine(day, moment, tzinfo=IST)


def hours_status(hours: OpeningHours | None, now: datetime) -> HoursStatus:
    """Where ``now`` (any aware datetime) falls in ``hours``, in IST."""
    if now.tzinfo is None:
        raise ValueError("hours_status() needs a timezone-aware datetime")
    if hours is None:  # P06: no hours in the data, no time limit
        return HoursStatus(within_hours=True, closes_at=None, opens_next_at=None)

    local = now.astimezone(IST)
    today, clock = local.date(), local.timetz().replace(tzinfo=None)
    tomorrow = today + timedelta(days=1)

    if hours.crosses_midnight:
        if clock < hours.closes:  # the session that started yesterday evening
            return HoursStatus(True, _at(today, hours.closes), None)
        if clock >= hours.opens:  # tonight's session, closing tomorrow
            return HoursStatus(True, _at(tomorrow, hours.closes), None)
        return HoursStatus(False, None, _at(today, hours.opens))

    if hours.opens <= clock < hours.closes:
        return HoursStatus(True, _at(today, hours.closes), None)
    next_day = today if clock < hours.opens else tomorrow
    return HoursStatus(False, None, _at(next_day, hours.opens))
