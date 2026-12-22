"""Import the official restaurants and dishes into the database.

The rules, in plain words:

- **Idempotent.** Each official id is looked up first: a new id is
  INSERTED; an existing one is UPDATED only if a dataset value differs;
  otherwise it is counted as unchanged. Running it twice changes nothing the
  second time.
- **Official ids are the primary keys** ("R001", "D0001"), so a duplicate
  row is impossible: the database would refuse it.
- **Only catalogue tables are touched**: restaurants, dishes,
  dish_allergens. Users, carts, orders and conversations are never read or
  written, so seeding a production database cannot delete them.
- **Nothing is deleted from the catalogue.** Rows in the database that are
  not in the dataset are only REPORTED (carts and orders may point to them).
  The only rows ever removed are a dish's own allergen rows, when the
  dataset's allergen list for that dish changed.
- **Dataset-owned vs app-owned columns.** Columns that come from the dataset
  are overwritten to match it. App-owned columns (``Dish.is_available``,
  ``Dish.description``) are set on insert and never changed afterwards.
- **One transaction.** ``seed_catalog`` does not commit: the caller commits
  once at the end (or rolls back for a dry run), so a failure part-way
  leaves the database exactly as it was.
"""

from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.dataset.normalize import CanonicalDataset, CanonicalDish, CanonicalRestaurant
from app.domain.money import rupees_to_paise
from app.models.catalog import Dish, DishAllergen, Restaurant
from app.models.enums import AllergenStatus, RestaurantLocationSource


@dataclass
class TableCounts:
    inserted: int = 0
    updated: int = 0
    unchanged: int = 0

    @property
    def total(self) -> int:
        return self.inserted + self.updated + self.unchanged


@dataclass
class SeedReport:
    restaurants: TableCounts = field(default_factory=TableCounts)
    dishes: TableCounts = field(default_factory=TableCounts)
    allergen_rows_inserted: int = 0
    allergen_rows_deleted: int = 0
    # Ids present in the database but not in the dataset: reported, never deleted.
    restaurants_not_in_dataset: list[str] = field(default_factory=list)
    dishes_not_in_dataset: list[str] = field(default_factory=list)

    @property
    def changed_anything(self) -> bool:
        return bool(
            self.restaurants.inserted
            or self.restaurants.updated
            or self.dishes.inserted
            or self.dishes.updated
            or self.allergen_rows_inserted
            or self.allergen_rows_deleted
        )


class SeedError(Exception):
    """The dataset cannot be seeded as given (nothing was written)."""


def restaurant_values(restaurant: CanonicalRestaurant) -> dict[str, Any]:
    """The dataset-owned column values for one restaurant."""
    return {
        "name": restaurant.name,
        "cuisine": restaurant.cuisine,
        "city": restaurant.city,
        "description": restaurant.description,
        "safe_description": restaurant.safe_description,
        "injection_suspected": restaurant.injection_suspected,
        "injection_rules": list(restaurant.injection_rules),
        "lat": restaurant.lat,
        "lng": restaurant.lng,
        "location_source": RestaurantLocationSource(restaurant.location_source),
        "rating": restaurant.rating,
        "price_band": restaurant.price_band,
        "opens_at": restaurant.opening_hours.opens,
        "closes_at": restaurant.opening_hours.closes,
        "is_open": restaurant.is_open,
    }


def dish_values(dish: CanonicalDish) -> dict[str, Any]:
    """The dataset-owned column values for one dish (prices in paise)."""
    return {
        "restaurant_id": dish.restaurant_id,
        "name": dish.name,
        "base_name": dish.base_name,
        "variant": dish.variant,
        "price_paise": rupees_to_paise(dish.price),
        "veg_type": dish.veg_type,
        "jain_friendly": dish.jain_friendly,
        "spice_level": dish.spice_level,
        "allergen_status": AllergenStatus(dish.allergen_status),
        "prep_minutes": dish.prep_minutes,
        "rating": dish.rating,
    }


def _apply(instance: Any, values: dict[str, Any]) -> bool:
    """Set the values that differ; return True if anything changed."""
    changed = False
    for name, value in values.items():
        if getattr(instance, name) != value:
            setattr(instance, name, value)
            changed = True
    return changed


def _check_unique_ids(kind: str, ids: list[str]) -> None:
    duplicates = sorted(value for value, n in Counter(ids).items() if n > 1)
    if duplicates:
        raise SeedError(f"duplicate {kind} ids in the dataset: {duplicates[:10]}")


def seed_catalog(session: Session, dataset: CanonicalDataset) -> SeedReport:
    """Insert or update the catalogue. Does NOT commit (see module docstring)."""
    _check_unique_ids("restaurant", [r.id for r in dataset.restaurants])
    _check_unique_ids("dish", [d.id for d in dataset.dishes])
    report = SeedReport()

    # 1. Restaurants first: dishes reference them.
    existing_restaurants = {r.id: r for r in session.scalars(select(Restaurant))}
    for source in dataset.restaurants:
        values = restaurant_values(source)
        restaurant = existing_restaurants.get(source.id)
        if restaurant is None:
            session.add(Restaurant(id=source.id, **values))
            report.restaurants.inserted += 1
        elif _apply(restaurant, values):
            report.restaurants.updated += 1
        else:
            report.restaurants.unchanged += 1
    session.flush()

    # 2. Dishes and their allergen rows.
    existing_dishes = {
        d.id: d for d in session.scalars(select(Dish).options(selectinload(Dish.allergen_rows)))
    }
    for source in dataset.dishes:
        values = dish_values(source)
        wanted_allergens = set(source.allergens or [])  # None (unknown) -> no rows
        dish = existing_dishes.get(source.id)
        if dish is None:
            dish = Dish(id=source.id, is_available=True, description=None, **values)
            dish.allergen_rows = [DishAllergen(allergen=a) for a in sorted(wanted_allergens)]
            session.add(dish)
            report.dishes.inserted += 1
            report.allergen_rows_inserted += len(wanted_allergens)
            continue

        changed = _apply(dish, values)
        current_allergens = {row.allergen for row in dish.allergen_rows}
        if current_allergens != wanted_allergens:
            removed = current_allergens - wanted_allergens
            added = wanted_allergens - current_allergens
            dish.allergen_rows = [row for row in dish.allergen_rows if row.allergen not in removed]
            dish.allergen_rows.extend(DishAllergen(allergen=a) for a in sorted(added))
            report.allergen_rows_deleted += len(removed)
            report.allergen_rows_inserted += len(added)
            changed = True
        if changed:
            report.dishes.updated += 1
        else:
            report.dishes.unchanged += 1
    session.flush()

    # 3. Report (never delete) catalogue rows the dataset does not contain.
    dataset_restaurant_ids = {r.id for r in dataset.restaurants}
    dataset_dish_ids = {d.id for d in dataset.dishes}
    report.restaurants_not_in_dataset = sorted(set(existing_restaurants) - dataset_restaurant_ids)
    report.dishes_not_in_dataset = sorted(set(existing_dishes) - dataset_dish_ids)
    return report
