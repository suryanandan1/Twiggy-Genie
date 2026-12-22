"""SQLAlchemy database models (one module per table group).

Import every model module here. Alembic's env.py imports this package, and a
model that is not imported is invisible to ``alembic revision --autogenerate``.
The full data model is described in ARCHITECTURE.md ("Database model").
"""

from app.db.base import Base
from app.models.cart import MAX_ITEM_QUANTITY, Cart, CartItem
from app.models.catalog import Dish, DishAllergen, Restaurant
from app.models.conversation import Conversation, ConversationMessage
from app.models.idempotency import IdempotencyRecord
from app.models.order import (
    MUTABLE_ORDER_COLUMNS,
    ImmutableRecordError,
    Order,
    OrderConfirmation,
    OrderItem,
    OrderStatusEvent,
)
from app.models.user import DeliveryAddress, User, UserAllergen, UserProfile

__all__ = [
    "MAX_ITEM_QUANTITY",
    "MUTABLE_ORDER_COLUMNS",
    "Base",
    "Cart",
    "CartItem",
    "Conversation",
    "ConversationMessage",
    "DeliveryAddress",
    "Dish",
    "DishAllergen",
    "IdempotencyRecord",
    "ImmutableRecordError",
    "Order",
    "OrderConfirmation",
    "OrderItem",
    "OrderStatusEvent",
    "Restaurant",
    "User",
    "UserAllergen",
    "UserProfile",
]
