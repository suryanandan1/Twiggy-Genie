"""A small, hand-made catalogue for the Phase 5 API tests.

Each row exists to test one rule (comments say which). It is COMMITTED by the
``catalog`` fixture (tests/conftest.py) and deleted afterwards.

Times: the ``frozen_now`` fixture sets the app's clock. ``AT_LUNCH`` is
13:00 IST: day restaurants (10:00-23:00) are open, the overnight one
(18:00-02:00) is not.
"""

from datetime import UTC, datetime, time
from statistics import fmean
from typing import Any

from sqlalchemy.orm import Session

from app.domain.geography import City
from app.models.enums import Allergen, AllergenStatus, VegType
from app.utils.time import IST
from tests.db_factory import add_dish, add_restaurant

A = Allergen
DAY = {"opens_at": time(10, 0), "closes_at": time(23, 0)}
NIGHT = {"opens_at": time(18, 0), "closes_at": time(2, 0)}  # crosses midnight


def ist(hour: int, minute: int = 0, day: int = 22) -> datetime:
    """A moment on 2026-12-<day> at hour:minute IST, as aware UTC."""
    return datetime(2026, 12, day, hour, minute, tzinfo=IST).astimezone(UTC)


AT_LUNCH = ist(13, 0)

# id, city, name, cuisine, rating, lat, lng, extra columns
RESTAURANTS: list[tuple[str, City, str, str, float, float, float, dict[str, Any]]] = [
    ("R801", City.BENGALURU, "Spice Route", "South Indian", 4.5, 12.970, 77.590, DAY),
    # overnight hours; also tests "dish name search through restaurant name"
    ("R802", City.BENGALURU, "Night Owl Biryani", "Biryani", 4.0, 12.990, 77.610, NIGHT),
    # is_open = false in the data: never accepting orders
    ("R803", City.BENGALURU, "Closed Kitchen", "North Indian", 4.9, 12.960, 77.580,
     {**DAY, "is_open": False}),
    # ~17 km from the Bengaluru reference point: long ETA
    ("R804", City.BENGALURU, "Far Away Dhaba", "North Indian", 3.5, 13.100, 77.700, DAY),
    ("R811", City.DELHI, "Delhi Darbar", "North Indian", 4.3, 28.610, 77.210, DAY),
    ("R821", City.MUMBAI, "Bombay Bites", "Street Food", 4.1, 19.070, 72.880, DAY),
]  # fmt: skip

# id, restaurant, name, veg_type, jain, spice, allergens, price (paise), prep, rating, extra
DishRow = tuple[str, str, str, VegType | None, bool | None, int, list[A], int, int, float, dict]
DISHES: list[DishRow] = [
    ("D8001", "R801", "Masala Dosa", VegType.VEG, False, 2, [A.DAIRY], 12000, 12, 4.4, {}),
    ("D8002", "R801", "Peanut Chutney Dosa", VegType.VEG, False, 3, [A.PEANUT], 15000, 15, 4.6, {}),
    ("D8003", "R801", "Jain Thali", VegType.VEG, True, 1, [], 25000, 20, 4.2, {}),
    ("D8004", "R801", "Egg Dosa", VegType.EGG, False, 3, [A.EGG], 14000, 12, 4.0, {}),
    ("D8005", "R801", "Chicken Chettinad", VegType.NONVEG, False, 5, [], 32000, 25, 4.7, {}),
    ("D8006", "R801", "Steamed Idli", VegType.VEG, True, 0, [], 8000, 10, 4.9,
     {"is_available": False}),
    # fast but expensive, next to Masala Dosa (cheap but slower): "cheap AND
    # fast" must not match R801 by combining two different dishes
    ("D8007", "R801", "Express Thali", VegType.VEG, False, 1, [], 40000, 5, 4.0, {}),
    ("D8011", "R802", "Veg Biryani", VegType.VEG, False, 3, [], 22000, 25, 4.1, {}),
    ("D8012", "R802", "Chicken Biryani", VegType.NONVEG, False, 4, [], 30000, 30, 4.3, {}),
    ("D8021", "R803", "Paneer Butter Masala", VegType.VEG, False, 2, [A.DAIRY], 26000, 20, 4.8, {}),
    ("D8031", "R804", "Dal Tadka", VegType.VEG, False, 2, [], 15000, 15, 3.9, {}),
    # unknown veg_type (P09) and unknown allergens (P08)
    ("D8032", "R804", "Mystery Curry", None, None, 2, [], 20000, 15, 4.0,
     {"allergen_status": AllergenStatus.UNKNOWN}),
    ("D8101", "R811", "Chole Bhature", VegType.VEG, False, 3, [A.GLUTEN], 18000, 15, 4.5, {}),
    ("D8102", "R811", "Butter Chicken", VegType.NONVEG, False, 2, [A.DAIRY], 34000, 25, 4.6, {}),
    ("D8201", "R821", "Vada Pav", VegType.VEG, False, 3, [A.GLUTEN], 6000, 10, 4.4, {}),
    # fish is not a tracked allergen (P12)
    ("D8202", "R821", "Fish Fry", VegType.NONVEG, False, 3, [], 28000, 20, 4.2, {}),
]  # fmt: skip

RESTAURANT_IDS = [r[0] for r in RESTAURANTS]
DISH_IDS = [d[0] for d in DISHES]


def add_test_catalog(session: Session) -> None:
    for rid, city, name, cuisine, rating, lat, lng, extra in RESTAURANTS:
        add_restaurant(
            session, rid, city=city, name=name, cuisine=cuisine, rating=rating,
            lat=lat, lng=lng, safe_description=f"{name} serves {cuisine}.", **extra,
        )  # fmt: skip
    for did, rid, name, veg, jain, spice, allergens, price, prep, rating, extra in DISHES:
        add_dish(
            session, did, rid, allergens, name=name, base_name=name, veg_type=veg,
            jain_friendly=jain, spice_level=spice, price_paise=price, prep_minutes=prep,
            rating=rating, **extra,
        )  # fmt: skip


def reference_point(city: City) -> tuple[float, float]:
    points = [(r[5], r[6]) for r in RESTAURANTS if r[1] is city]
    return round(fmean(p[0] for p in points), 5), round(fmean(p[1] for p in points), 5)
