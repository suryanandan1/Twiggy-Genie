"""Restaurants and dishes from the official dataset.

- Primary keys ARE the official ids ("R001", "D0001"): evaluator tests call
  get_menu("R001") and add_to_cart("D0001"), so they must never change.
- Catalogue rows are never deleted (ON DELETE RESTRICT from carts and
  orders). The seed script only inserts and updates them.
- Columns are either **dataset-owned** (overwritten by the seed script so
  they always match the official data) or **app-owned** (only set when a
  row is first inserted, e.g. ``Dish.is_available``). See
  app/services/catalog_seed.py.
"""

from datetime import time

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Time,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.models.enums import (
    Allergen,
    AllergenStatus,
    City,
    RestaurantLocationSource,
    VegType,
    db_enum,
)

ID_LENGTH = 10  # "R001" / "D0001" today; room for longer official ids


class Restaurant(TimestampMixin, Base):
    __tablename__ = "restaurants"

    id: Mapped[str] = mapped_column(String(ID_LENGTH), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    cuisine: Mapped[str] = mapped_column(String(50))
    city: Mapped[City] = mapped_column(db_enum(City, "city"))
    # The official description, VERBATIM. Untrusted: 8 of them contain
    # prompt injections. Show safe_description to the model and users.
    description: Mapped[str] = mapped_column(Text)
    safe_description: Mapped[str] = mapped_column(Text)
    injection_suspected: Mapped[bool] = mapped_column(default=False)
    injection_rules: Mapped[list[str]] = mapped_column(JSON, default=list)
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    location_source: Mapped[RestaurantLocationSource] = mapped_column(
        db_enum(RestaurantLocationSource, "location_source")
    )
    rating: Mapped[float] = mapped_column(Float)
    price_band: Mapped[int] = mapped_column(Integer)
    # Opening hours in IST. Both NULL = no hours in the dataset (policy P06).
    # closes_at < opens_at means the restaurant closes after midnight.
    opens_at: Mapped[time | None] = mapped_column(Time)
    closes_at: Mapped[time | None] = mapped_column(Time)
    # Availability from the dataset's is_open: a closed restaurant must not
    # accept orders (dataset README).
    is_open: Mapped[bool] = mapped_column()

    dishes: Mapped[list["Dish"]] = relationship(back_populates="restaurant")

    __table_args__ = (
        CheckConstraint("length(id) > 0", name="id_not_empty"),
        CheckConstraint("rating >= 0 AND rating <= 5", name="rating_range"),
        CheckConstraint("price_band BETWEEN 1 AND 4", name="price_band_range"),
        CheckConstraint("lat BETWEEN -90 AND 90", name="lat_range"),
        CheckConstraint("lng BETWEEN -180 AND 180", name="lng_range"),
        CheckConstraint(
            "(opens_at IS NULL AND closes_at IS NULL) OR "
            "(opens_at IS NOT NULL AND closes_at IS NOT NULL AND opens_at <> closes_at)",
            name="opening_hours_complete",
        ),
        Index("ix_restaurants_city_cuisine", "city", "cuisine"),
    )


class Dish(TimestampMixin, Base):
    __tablename__ = "dishes"

    id: Mapped[str] = mapped_column(String(ID_LENGTH), primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(
        ForeignKey("restaurants.id", ondelete="RESTRICT"), index=True
    )
    name: Mapped[str] = mapped_column(String(120))
    base_name: Mapped[str] = mapped_column(String(120), index=True)
    variant: Mapped[str | None] = mapped_column(String(20))
    # The dataset has no dish descriptions; kept for the brief's schema and
    # left NULL rather than invented.
    description: Mapped[str | None] = mapped_column(Text)
    price_paise: Mapped[int] = mapped_column(Integer)
    # NULL = unknown: offered to nonveg diets only (policy P09).
    veg_type: Mapped[VegType | None] = mapped_column(db_enum(VegType, "veg_type"))
    jain_friendly: Mapped[bool | None] = mapped_column()
    spice_level: Mapped[int] = mapped_column(Integer)
    allergen_status: Mapped[AllergenStatus] = mapped_column(
        db_enum(AllergenStatus, "allergen_status")
    )
    prep_minutes: Mapped[int] = mapped_column(Integer)
    rating: Mapped[float] = mapped_column(Float)
    # App-owned: the seed sets it to True on insert and never changes it, so
    # an operator can take a dish off the menu without the seed undoing it.
    is_available: Mapped[bool] = mapped_column(default=True)

    restaurant: Mapped[Restaurant] = relationship(back_populates="dishes")
    allergen_rows: Mapped[list["DishAllergen"]] = relationship(
        back_populates="dish", cascade="all, delete-orphan", passive_deletes=True
    )

    @property
    def allergens(self) -> set[Allergen] | None:
        """The dish's allergens, or None when they are unknown."""
        if self.allergen_status is AllergenStatus.UNKNOWN:
            return None
        return {row.allergen for row in self.allergen_rows}

    __table_args__ = (
        CheckConstraint("length(id) > 0", name="id_not_empty"),
        CheckConstraint("price_paise > 0", name="price_positive"),
        CheckConstraint("spice_level BETWEEN 0 AND 5", name="spice_level_range"),
        CheckConstraint("prep_minutes BETWEEN 1 AND 180", name="prep_minutes_range"),
        CheckConstraint("rating >= 0 AND rating <= 5", name="rating_range"),
        # A jain dish must be vegetarian (the validator also checks the source).
        CheckConstraint("NOT (jain_friendly AND veg_type <> 'veg')", name="jain_requires_veg"),
        # Target of the composite foreign key from cart_items: lets the
        # database prove that an item's restaurant is its dish's restaurant.
        UniqueConstraint("id", "restaurant_id"),
    )


class DishAllergen(Base):
    """One row per allergen in a dish (canonical codes only)."""

    __tablename__ = "dish_allergens"

    dish_id: Mapped[str] = mapped_column(
        ForeignKey("dishes.id", ondelete="CASCADE"), primary_key=True
    )
    allergen: Mapped[Allergen] = mapped_column(
        db_enum(Allergen, "allergen"), primary_key=True, index=True
    )

    dish: Mapped[Dish] = relationship(back_populates="allergen_rows")
