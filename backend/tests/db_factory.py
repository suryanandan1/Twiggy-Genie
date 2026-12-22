"""Builders for database rows in tests.

Each helper adds a VALID row with sensible defaults; keyword arguments
override any column. Rows are flushed (so the database checks them and ids
are assigned) but not committed: the ``db_session`` fixture rolls
everything back after the test.

These helpers create rows directly, on purpose. Later phases add services
(cart, checkout) with the business rules; the tests here check what the
DATABASE allows and refuses, whatever code is calling it.
"""

import hashlib
import secrets
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.domain.geography import City
from app.domain.money import is_high_value
from app.models import (
    Cart,
    CartItem,
    DeliveryAddress,
    Dish,
    DishAllergen,
    Order,
    OrderConfirmation,
    OrderItem,
    OrderStatusEvent,
    Restaurant,
    User,
    UserProfile,
)
from app.models.enums import (
    AccountType,
    AddressLocationSource,
    Allergen,
    AllergenStatus,
    CartStatus,
    ConfirmationStage,
    OrderEventSource,
    OrderStatus,
    RestaurantLocationSource,
    VegType,
)
from app.utils.time import utc_now


def digest(text: str | None = None) -> str:
    """A 64-character hex SHA-256, like a stored confirmation token digest."""
    return hashlib.sha256((text or secrets.token_hex(16)).encode()).hexdigest()


def add_restaurant(session: Session, restaurant_id: str = "R001", **overrides: Any) -> Restaurant:
    values: dict[str, Any] = {
        "name": f"Test Kitchen {restaurant_id}",
        "cuisine": "South Indian",
        "city": City.BENGALURU,
        "description": "Fresh test food.",
        "safe_description": "Fresh test food.",
        "injection_suspected": False,
        "injection_rules": [],
        "lat": 12.97,
        "lng": 77.59,
        "location_source": RestaurantLocationSource.DATASET,
        "rating": 4.2,
        "price_band": 2,
        "opens_at": None,
        "closes_at": None,
        "is_open": True,
    }
    values.update(overrides)
    restaurant = Restaurant(id=restaurant_id, **values)
    session.add(restaurant)
    session.flush()
    return restaurant


def add_dish(
    session: Session,
    dish_id: str = "D0001",
    restaurant_id: str = "R001",
    allergens: list[Allergen] | None = None,
    **overrides: Any,
) -> Dish:
    values: dict[str, Any] = {
        "name": f"Test Dish {dish_id}",
        "base_name": f"Test Dish {dish_id}",
        "variant": None,
        "price_paise": 25_000,
        "veg_type": VegType.VEG,
        "jain_friendly": False,
        "spice_level": 2,
        "allergen_status": AllergenStatus.DECLARED,
        "prep_minutes": 15,
        "rating": 4.0,
    }
    values.update(overrides)
    dish = Dish(id=dish_id, restaurant_id=restaurant_id, **values)
    dish.allergen_rows = [DishAllergen(allergen=a) for a in (allergens or [])]
    session.add(dish)
    session.flush()
    return dish


def add_user(session: Session, email: str | None = None, **overrides: Any) -> User:
    values: dict[str, Any] = {
        "account_type": AccountType.REGISTERED,
        "email": email or f"user-{uuid.uuid4().hex[:8]}@example.com",
        "password_hash": "not-a-real-hash",
    }
    values.update(overrides)
    user = User(**values)
    session.add(user)
    session.flush()
    return user


def add_profile(session: Session, user: User, **overrides: Any) -> UserProfile:
    profile = UserProfile(user_id=user.id, **overrides)
    session.add(profile)
    session.flush()
    return profile


def add_address(session: Session, user: User, **overrides: Any) -> DeliveryAddress:
    values: dict[str, Any] = {
        "line1": "12 Test Road",
        "city": City.BENGALURU,
        "lat": 12.97,
        "lng": 77.59,
        "location_source": AddressLocationSource.USER_PROVIDED,
    }
    values.update(overrides)
    address = DeliveryAddress(user_id=user.id, **values)
    session.add(address)
    session.flush()
    return address


def add_cart(
    session: Session, user: User, restaurant_id: str | None = "R001", **overrides: Any
) -> Cart:
    cart = Cart(user_id=user.id, restaurant_id=restaurant_id, **overrides)
    session.add(cart)
    session.flush()
    return cart


def add_cart_item(
    session: Session, cart: Cart, dish: Dish, quantity: int = 1, **overrides: Any
) -> CartItem:
    values: dict[str, Any] = {"restaurant_id": dish.restaurant_id, "quantity": quantity}
    values.update(overrides)
    item = CartItem(cart_id=cart.id, dish_id=dish.id, **values)
    session.add(item)
    session.flush()
    return item


def add_confirmation(
    session: Session, user: User, cart: Cart, total_paise: int = 50_000, **overrides: Any
) -> OrderConfirmation:
    stage = (
        ConfirmationStage.HIGH_VALUE_PENDING
        if is_high_value(total_paise)
        else ConfirmationStage.STANDARD
    )
    values: dict[str, Any] = {
        "token_digest": digest(),
        "cart_version": cart.version,
        "cart_fingerprint": digest("cart"),
        "stage": stage,
        "expires_at": utc_now() + timedelta(minutes=10),
    }
    values.update(overrides)
    confirmation = OrderConfirmation(
        user_id=user.id, cart_id=cart.id, total_paise=total_paise, **values
    )
    session.add(confirmation)
    session.flush()
    return confirmation


def add_order(
    session: Session,
    user: User,
    lines: list[tuple[Dish, int]],
    delivery_fee_paise: int = 3_000,
    taxes_paise: int = 0,
    cart: Cart | None = None,
    confirmation: OrderConfirmation | None = None,
    **overrides: Any,
) -> Order:
    """A complete placed order (checked-out cart + confirmation + items + event).
    ``cart`` / ``confirmation`` reuse existing rows (to test uniqueness)."""
    restaurant_id = lines[0][0].restaurant_id
    subtotal = sum(dish.price_paise * quantity for dish, quantity in lines)
    total = subtotal + taxes_paise + delivery_fee_paise
    cart = cart or add_cart(session, user, restaurant_id)
    confirmation = confirmation or add_confirmation(session, user, cart, total_paise=total)
    now = utc_now()
    confirmation.consumed_at = now
    cart.status = CartStatus.CHECKED_OUT
    cart.checked_out_at = now
    values: dict[str, Any] = {
        "reference": f"TG-{secrets.token_hex(4).upper()}",
        "restaurant_name": f"Test Kitchen {restaurant_id}",
        "delivery_address_text": "12 Test Road, Bengaluru",
        "delivery_city": City.BENGALURU,
        "delivery_lat": 12.97,
        "delivery_lng": 77.59,
        "delivery_location_source": AddressLocationSource.USER_PROVIDED,
        "distance_km": 2.5,
        "prep_minutes": 15,
        "travel_minutes": 10,
        "placed_at": now,
        "estimated_delivery_at": now + timedelta(minutes=25),
        "subtotal_paise": subtotal,
        "taxes_paise": taxes_paise,
        "delivery_fee_paise": delivery_fee_paise,
        "total_paise": total,
        "is_high_value": is_high_value(total),
    }
    values.update(overrides)
    order = Order(
        user_id=user.id,
        cart_id=cart.id,
        confirmation_id=confirmation.id,
        restaurant_id=restaurant_id,
        **values,
    )
    order.items = [
        OrderItem(
            line_number=number,
            dish_id=dish.id,
            dish_name=dish.name,
            unit_price_paise=dish.price_paise,
            quantity=quantity,
            line_total_paise=dish.price_paise * quantity,
            veg_type=dish.veg_type,
            jain_friendly=dish.jain_friendly,
            allergen_status=dish.allergen_status,
            allergens=sorted(str(a) for a in (dish.allergens or set())),
        )
        for number, (dish, quantity) in enumerate(lines, start=1)
    ]
    order.events = [OrderStatusEvent(status=OrderStatus.PLACED, source=OrderEventSource.SYSTEM)]
    session.add(order)
    session.flush()
    return order


def add_catalog(session: Session) -> tuple[Restaurant, Restaurant, Dish, Dish, Dish]:
    """Two restaurants; two dishes in R001 and one in R002."""
    r1 = add_restaurant(session, "R001")
    r2 = add_restaurant(session, "R002", city=City.DELHI, lat=28.61, lng=77.21)
    d1 = add_dish(session, "D0001", "R001", allergens=[Allergen.DAIRY])
    d2 = add_dish(session, "D0002", "R001", price_paise=12_000)
    d3 = add_dish(session, "D0003", "R002", veg_type=VegType.NONVEG, price_paise=32_000)
    return r1, r2, d1, d2, d3
