"""Delivery ETA: distance, travel time, dish ETA and cart ETA.

The dataset's own rule (its README): **delivery ETA = prep_minutes + travel
time** from the restaurant's coordinates to the customer's address. Here is
exactly how each part is computed (see also D-039 and docs/API_CONTRACT.md).

1. **Distance**: the Haversine (great-circle) distance between the two
   points, in km, rounded to the metre. It is the straight line, not the
   road route: there is no map data.
2. **Travel time**: distance / ``speed_kmh`` (a configurable *straight-line*
   speed, default 20 km/h, which allows for roads being longer than the
   straight line). Rounded to the nearest whole second first (so float
   noise such as 15.0000001 minutes cannot add a minute), then **rounded UP**
   to a whole minute: an estimate should never promise earlier than the
   calculation.
3. **Dish ETA** (one portion): ``prep_minutes`` + travel minutes.
4. **Cart ETA** (one restaurant per cart):
   - Different dishes are cooked **in parallel** (different stations), so
     the order is ready when its slowest line is ready.
   - Several portions of one dish are cooked in batches of
     ``portions_per_batch`` (default 4); each batch takes the dish's
     ``prep_minutes``. A line's prep time is
     ``prep_minutes x ceil(quantity / portions_per_batch)``.
   - Cart prep = the longest line; cart ETA = cart prep + travel minutes.

   Example, 4 portions per batch: 2 x Dosa (12 min) + 6 x Biryani (25 min)
   -> Dosa line 12 x 1 = 12, Biryani line 25 x 2 = 50 -> prep 50 min.
   With a 5.2 km ride at 20 km/h (15.6 -> 16 min): ETA 66 min.

All results are whole minutes. Prep times are whole minutes in the data, so
rounding happens exactly once, on the travel time.

Limitations (documented, not hidden): no traffic, time of day, weather,
rider availability, kitchen queue or road network; one straight-line speed
for every city.
"""

import math
from collections.abc import Iterable
from dataclasses import dataclass

from app.domain.geography import haversine_km

DEFAULT_SPEED_KMH = 20.0
DEFAULT_PORTIONS_PER_BATCH = 4


class InvalidCoordinatesError(ValueError):
    """A latitude/longitude pair that cannot be a place on Earth."""


@dataclass(frozen=True)
class Coordinates:
    lat: float
    lng: float

    def __post_init__(self) -> None:
        for name, value, limit in (("lat", self.lat, 90.0), ("lng", self.lng, 180.0)):
            if isinstance(value, bool) or not isinstance(value, int | float):
                raise InvalidCoordinatesError(f"{name} must be a number")
            if not math.isfinite(value) or not -limit <= value <= limit:
                raise InvalidCoordinatesError(f"{name} must be between -{limit:g} and {limit:g}")


def distance_km(origin: Coordinates, destination: Coordinates) -> float:
    """Straight-line (Haversine) distance in km, rounded to the metre."""
    return round(haversine_km(origin.lat, origin.lng, destination.lat, destination.lng), 3)


def travel_minutes(distance: float, speed_kmh: float = DEFAULT_SPEED_KMH) -> int:
    """Minutes to ride ``distance`` km at ``speed_kmh``, rounded up."""
    if not math.isfinite(distance) or distance < 0:
        raise ValueError("distance must be a finite number >= 0")
    if not math.isfinite(speed_kmh) or speed_kmh <= 0:
        raise ValueError("speed must be a finite number > 0")
    seconds = round(distance / speed_kmh * 3600)  # whole seconds first: no float fuzz
    return math.ceil(seconds / 60)


def dish_eta_minutes(prep_minutes: int, travel: int) -> int:
    """ETA for one portion of one dish."""
    if prep_minutes < 0 or travel < 0:
        raise ValueError("minutes cannot be negative")
    return prep_minutes + travel


@dataclass(frozen=True)
class CartLine:
    prep_minutes: int
    quantity: int


def line_prep_minutes(line: CartLine, portions_per_batch: int = DEFAULT_PORTIONS_PER_BATCH) -> int:
    if line.quantity < 1 or line.prep_minutes < 0 or portions_per_batch < 1:
        raise ValueError("quantity and portions per batch must be >= 1, prep >= 0")
    return line.prep_minutes * math.ceil(line.quantity / portions_per_batch)


def cart_prep_minutes(
    lines: Iterable[CartLine], portions_per_batch: int = DEFAULT_PORTIONS_PER_BATCH
) -> int:
    """Lines cook in parallel: the slowest line decides. An empty cart is 0."""
    return max((line_prep_minutes(line, portions_per_batch) for line in lines), default=0)


def cart_eta_minutes(
    lines: Iterable[CartLine],
    travel: int,
    portions_per_batch: int = DEFAULT_PORTIONS_PER_BATCH,
) -> int:
    lines = list(lines)
    if not lines:
        raise ValueError("an empty cart has no ETA")
    return cart_prep_minutes(lines, portions_per_batch) + travel


@dataclass(frozen=True)
class EtaModel:
    """The configured simulation (from Settings), bundled for services."""

    speed_kmh: float = DEFAULT_SPEED_KMH
    portions_per_batch: int = DEFAULT_PORTIONS_PER_BATCH

    def travel(self, origin: Coordinates, destination: Coordinates) -> tuple[float, int]:
        """(distance_km, travel_minutes) between two points."""
        distance = distance_km(origin, destination)
        return distance, travel_minutes(distance, self.speed_kmh)

    def cart_eta(self, lines: Iterable[CartLine], travel: int) -> int:
        return cart_eta_minutes(lines, travel, self.portions_per_batch)
