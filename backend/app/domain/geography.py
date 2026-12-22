"""Cities served by Twiggy, an explicit alias table for other spellings, and
distance on the Earth's surface."""

import math
from enum import StrEnum

EARTH_RADIUS_KM = 6371.0088  # mean Earth radius

# How far from a city's reference point (policy P05) a place may be and still
# count as "in" that city. Used for restaurants (dataset validation) and for
# delivery addresses. 40 km covers the dataset's restaurants and, for Delhi,
# Gurugram and Noida (served from Delhi, D-016).
CITY_RADIUS_KM = 40.0


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Straight-line ("as the crow flies") distance between two points, in km."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


class City(StrEnum):
    """The six cities of the official dataset (the validator checks this list
    against restaurants.json)."""

    BENGALURU = "Bengaluru"
    CHENNAI = "Chennai"
    DELHI = "Delhi"
    HYDERABAD = "Hyderabad"
    MUMBAI = "Mumbai"
    PUNE = "Pune"


# Lower-case keys. Old names and common spellings map to the dataset's name.
#
# Gurugram/Gurgaon and Noida are separate cities in the Delhi NCR region. The
# dataset has no restaurants there, but the challenge's own example request
# for POST /api/eval/token uses "Gurugram". We serve them from Delhi's
# restaurants. This is a documented product decision (docs/DECISIONS.md
# D-016), not a fact taken from the dataset.
CITY_ALIASES: dict[str, City] = {
    "bengaluru": City.BENGALURU,
    "bangalore": City.BENGALURU,
    "chennai": City.CHENNAI,
    "madras": City.CHENNAI,
    "delhi": City.DELHI,
    "new delhi": City.DELHI,
    "delhi ncr": City.DELHI,
    "ncr": City.DELHI,
    "gurugram": City.DELHI,
    "gurgaon": City.DELHI,
    "noida": City.DELHI,
    "hyderabad": City.HYDERABAD,
    "secunderabad": City.HYDERABAD,
    "mumbai": City.MUMBAI,
    "bombay": City.MUMBAI,
    "pune": City.PUNE,
    "poona": City.PUNE,
}


def normalize_city(value: str) -> City:
    """Map a city name to a served City. Raises ValueError if not served."""
    key = " ".join(value.strip().lower().split())
    try:
        return CITY_ALIASES[key]
    except KeyError:
        raise ValueError(f"city {value!r} is not served") from None
