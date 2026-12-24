"""Orders: preview, the ₹2,000 second confirmation, placement, history,
tracking and cancellation. Shared by /api/orders and, later, the MCP tools.

The confirmation workflow (D-052)::

    POST /api/orders/preview          -> confirmation_id (shown once)
    [total > ₹2,000 only]
    POST /api/orders/confirm-high-value {confirmation_id, total}
    POST /api/orders                  {confirmation_id} -> the order

**Preview** locks the cart, re-runs every cart rule (restaurant open,
dish available, diet, allergens, city, budget), prices the cart and
computes the ETA. It then creates a confirmation: a random id
(``secrets``, 256 bits) of which ONLY the SHA-256 is stored (D-028). The
row binds the user, the cart id and version, the total, an expiry, an
optional per-request spending limit, and digests of five sections of what
was previewed: ``cart`` (dishes and quantities), ``prices``, ``menu`` (each
dish's safety data), ``profile`` (diet, allergens, city, default budget)
and ``address``. A new preview supersedes the cart's older confirmations.

**Placing** locks the cart again and refuses, in this order:

    unknown id, or another user's        404 confirmation_not_found
    already used                         409 confirmation_already_used
    invalidated (cart changed, newer preview)
                                         409 confirmation_invalidated
    expired                              409 confirmation_expired
    above ₹2,000, second approval missing
                                         409 high_value_confirmation_required
    cart checked out or a new version    409 cart_changed
    any cart rule now fails              the rule's own code (409 / 422)
    a section differs from the preview   409 address_changed, profile_changed,
                                             menu_changed or prices_changed
    above the request's spending limit   422 request_limit_exceeded

Every refusal from "cart_changed" down also invalidates the confirmation,
so it can never be used later (fail closed). When all checks pass, ONE
transaction consumes the confirmation with a conditional UPDATE (exactly
one request can win), copies the order (items, prices, address, ETA) into
immutable rows (D-025), records the ``placed`` event and checks the cart
out. ``orders.confirmation_id`` and ``orders.cart_id`` are UNIQUE, so even
a bug elsewhere could not create two orders from one confirmation or cart.

Timestamps of one row come from one clock reading (``now``) and are never
before the row's ``created_at`` (D-050).
"""

import hashlib
import json
import logging
import re
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, NoReturn

from sqlalchemy import select, update
from sqlalchemy.orm import Session, selectinload

from app.core.config import Settings
from app.core.errors import AppError
from app.domain import order_lifecycle as lifecycle
from app.domain.money import (
    HIGH_VALUE_THRESHOLD_PAISE,
    decimal_rupees_to_paise,
    is_high_value,
    paise_to_rupees,
)
from app.models import (
    Cart,
    DeliveryAddress,
    Dish,
    Order,
    OrderConfirmation,
    OrderItem,
    OrderStatusEvent,
    Restaurant,
    User,
)
from app.models.enums import (
    AllergenStatus,
    CartStatus,
    ConfirmationStage,
    OrderEventSource,
    OrderStatus,
)
from app.schemas.cart import CartOut
from app.schemas.order import (
    CONFIRMATION_PREFIX,
    ORDER_REFERENCE_PATTERN,
    CancelOrderIn,
    ConfirmationOut,
    ConfirmHighValueIn,
    DeliveryAddressOut,
    NextStatusOut,
    OrderDeliveryOut,
    OrderEventOut,
    OrderItemOut,
    OrderListOut,
    OrderOut,
    OrderPreviewOut,
    OrderPricingOut,
    OrderRestaurantOut,
    OrderSummaryOut,
    PlaceOrderIn,
    PreviewOrderIn,
    SpendingLimitOut,
)
from app.services import cart_service, idempotency_service
from app.services.cart_service import CartContext
from app.services.idempotency_service import IdempotentRequest
from app.utils.time import to_ist, utc_now

logger = logging.getLogger(__name__)

CONFIRMATION_TOKEN_BYTES = 32  # 256 random bits
REFERENCE_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # Crockford base 32
REFERENCE_LENGTH = 8
MAX_ORDERS_PAGE = 50

# The order in which a changed section is reported (the most basic first).
SECTION_ORDER = ("cart", "address", "profile", "menu", "prices")
_SECTION_MESSAGES = {
    "cart": "Your cart changed after the preview.",
    "address": "Your delivery address changed after the preview.",
    "profile": "Your diet, allergens, city or default budget changed after the preview.",
    "menu": "The menu data of a dish in your cart changed after the preview.",
    "prices": "A price or fee changed after the preview.",
}

# HTTP status of each cart issue when it stops a checkout (as in the cart).
_ISSUE_STATUS = {
    "restaurant_closed": 409,
    "dish_unavailable": 409,
    "diet_not_allowed": 422,
    "allergen_not_allowed": 422,
    "outside_delivery_city": 422,
    "delivery_address_required": 422,
    "budget_exceeded": 422,
}


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


def _error(code: str, message: str, status: int, details: list[Any] | None = None) -> AppError:
    return AppError(message, code=code, status_code=status, details=details)


class OrderNotFoundError(AppError):
    status_code = 404
    code = "order_not_found"

    def __init__(self) -> None:
        super().__init__("You have no order with this reference.")


class ConfirmationNotFoundError(AppError):
    status_code = 404
    code = "confirmation_not_found"

    def __init__(self) -> None:
        super().__init__(
            "This confirmation id is not valid. Preview the order again to get a new one."
        )


class OrderConflictError(AppError):
    status_code = 409
    code = "order_conflict"

    def __init__(self) -> None:
        super().__init__("Another request was changing this order at the same moment. Retry.")


def _rupees(paise: int) -> str:
    return f"₹{paise // 100:,}.{paise % 100:02d}"


def _ist_clock(moment: datetime) -> str:
    return to_ist(moment).strftime("%H:%M IST")


# ---------------------------------------------------------------------------
# Ids: confirmation ids and order references
# ---------------------------------------------------------------------------


def confirmation_digest(confirmation_id: str) -> str:
    """SHA-256 (hex) of a confirmation id: the only form that is stored."""
    return hashlib.sha256(confirmation_id.encode("utf-8")).hexdigest()


def new_confirmation_id() -> str:
    return CONFIRMATION_PREFIX + secrets.token_urlsafe(CONFIRMATION_TOKEN_BYTES)


def new_order_reference() -> str:
    return "TG-" + "".join(secrets.choice(REFERENCE_ALPHABET) for _ in range(REFERENCE_LENGTH))


def _later(*moments: datetime) -> datetime:
    return max(moments)


# ---------------------------------------------------------------------------
# The checked cart: everything a confirmation is bound to
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CheckedCart:
    cart: Cart
    ctx: CartContext
    out: CartOut
    dishes: dict[str, Dish]
    restaurant: Restaurant
    address: DeliveryAddress
    digests: dict[str, str]
    fingerprint: str


def _digest(value: Any) -> str:
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _profile_section(user: User) -> dict[str, Any]:
    profile = user.profile
    return {
        "diet": profile.diet if profile else None,
        "allergens": sorted(a.value for a in profile.allergens) if profile else [],
        "untracked": sorted(profile.untracked_allergens) if profile else [],
        "city": profile.city if profile else None,
        "default_budget_paise": profile.default_budget_paise if profile else None,
    }


def _address_section(address: DeliveryAddress) -> dict[str, Any]:
    return {
        "id": str(address.id),
        "line1": address.line1,
        "line2": address.line2,
        "city": address.city,
        "pincode": address.pincode,
        "lat": address.lat,
        "lng": address.lng,
        "source": address.location_source,
    }


def profile_fingerprint(user: User) -> str:
    """Changes when anything in the profile or an address that matters to an
    order changes. The agent uses it to drop a pending approval early; placing
    an order still checks the digests stored with the confirmation."""
    addresses = sorted((_address_section(a) for a in user.addresses if a.is_default), key=str)
    return _digest([_profile_section(user), addresses])


def _section_digests(
    cart: Cart,
    dishes: dict[str, Dish],
    restaurant: Restaurant,
    address: DeliveryAddress,
    ctx: CartContext,
    out: CartOut,
) -> dict[str, str]:
    """Digests of what the user previewed. Only digests are stored: no names,
    addresses or allergies end up in ``order_confirmations``."""
    items = sorted(cart.items, key=lambda i: i.dish_id)
    pricing = out.pricing
    sections = {
        "cart": {
            "cart_id": str(cart.id),
            "version": cart.version,
            "restaurant_id": cart.restaurant_id,
            "items": [[i.dish_id, i.quantity] for i in items],
        },
        "prices": {
            "lines": [[i.dish_id, dishes[i.dish_id].price_paise] for i in items],
            "subtotal": pricing.subtotal_paise,
            "taxes": pricing.taxes_paise,
            "delivery_fee": pricing.delivery_fee_paise,
            "total": pricing.total_paise,
            "fees": [
                ctx.fees.tax_rate_basis_points,
                ctx.fees.delivery_base_paise,
                ctx.fees.delivery_included_km,
                ctx.fees.delivery_per_km_paise,
            ],
        },
        "menu": {
            "restaurant": [
                restaurant.id,
                restaurant.name,
                restaurant.city,
                restaurant.lat,
                restaurant.lng,
            ],
            "dishes": [
                [
                    dish.id,
                    dish.name,
                    dish.veg_type,
                    dish.jain_friendly,
                    dish.allergen_status,
                    sorted(a.value for a in dish.allergens) if dish.allergens is not None else None,
                    dish.prep_minutes,
                ]
                for dish in (dishes[i.dish_id] for i in items)
            ],
        },
        "profile": _profile_section(ctx.user),
        "address": _address_section(address),
    }
    return {name: _digest(value) for name, value in sections.items()}


def _check_cart(
    session: Session, user: User, settings: Settings, now: datetime, cart: Cart | None
) -> CheckedCart:
    """Re-run every cart rule now; raise the first problem (all are in details)."""
    if cart is None or not cart.items:
        raise _error("cart_empty", "Your cart is empty. Add dishes before ordering.", 422)
    ctx = cart_service.checkout_context(user, settings, now, cart)
    out = cart_service.cart_out(session, cart, ctx)
    if out.issues:
        first = out.issues[0]
        details = [
            {
                "field": f"dish_id:{i.dish_id}" if i.dish_id else None,
                "message": i.message,
                "type": i.code,
            }
            for i in out.issues
        ]
        raise _error(first.code, first.message, _ISSUE_STATUS.get(first.code, 409), details)
    dishes = cart_service.load_dishes(session, [i.dish_id for i in cart.items])
    restaurant = session.get(Restaurant, cart.restaurant_id)
    address = ctx.address
    # The cart has no issues, so both exist; fail closed anyway.
    if restaurant is None or address is None or out.eta is None:
        raise _error("cart_changed", "Your cart could not be checked. Preview it again.", 409)
    digests = _section_digests(cart, dishes, restaurant, address, ctx, out)
    return CheckedCart(cart, ctx, out, dishes, restaurant, address, digests, _digest(digests))


def _spending_limit(checked: CheckedCart, max_total_paise: int | None) -> SpendingLimitOut:
    budget = checked.ctx.budget_paise
    limits = [limit for limit in (budget, max_total_paise) if limit is not None]
    effective = min(limits) if limits else None
    total = checked.out.pricing.total_paise
    return SpendingLimitOut(
        budget=paise_to_rupees(budget) if budget is not None else None,
        budget_source=checked.ctx.budget_source if budget is not None else None,
        request_max_total=paise_to_rupees(max_total_paise) if max_total_paise else None,
        effective_limit=paise_to_rupees(effective) if effective is not None else None,
        within_limit=effective is None or total <= effective,
    )


def _ensure_within_request_limit(checked: CheckedCart, max_total_paise: int | None) -> None:
    """The per-request limit (D-054). The budget is already a cart rule."""
    total = checked.out.pricing.total_paise
    if max_total_paise is not None and total > max_total_paise:
        raise _error(
            "request_limit_exceeded",
            f"The total is {_rupees(total)} (food, GST and delivery), above the limit of "
            f"{_rupees(max_total_paise)} set for this order. Remove or change dishes; the "
            "limit is never raised automatically.",
            422,
        )


def _address_text(address: DeliveryAddress) -> str:
    city = str(address.city)
    parts = [address.line1, address.line2]
    if city not in (address.line1 or ""):  # "Bengaluru (no street address given)"
        parts.append(city)
    parts.append(address.pincode)
    return ", ".join(part for part in parts if part)


# ---------------------------------------------------------------------------
# Confirmations
# ---------------------------------------------------------------------------


def _find_confirmation(
    session: Session, user_id: uuid.UUID, confirmation_id: str
) -> OrderConfirmation:
    confirmation = session.scalars(
        select(OrderConfirmation).where(
            OrderConfirmation.token_digest == confirmation_digest(confirmation_id)
        )
    ).one_or_none()
    # Another user's confirmation looks exactly like an unknown one.
    if confirmation is None or confirmation.user_id != user_id:
        raise ConfirmationNotFoundError()
    return confirmation


def _ensure_open(session: Session, confirmation: OrderConfirmation, now: datetime) -> None:
    if confirmation.consumed_at is not None:
        order = session.scalars(
            select(Order).where(Order.confirmation_id == confirmation.id)
        ).one_or_none()
        suffix = f" for order {order.reference}" if order is not None else ""
        raise _error(
            "confirmation_already_used",
            f"This confirmation was already used{suffix}. Each confirmation places one order.",
            409,
        )
    if confirmation.invalidated_at is not None:
        raise _error(
            "confirmation_invalidated",
            "This confirmation is no longer valid: the cart or the order details changed, or "
            "a newer preview replaced it. Preview the order again.",
            409,
        )
    if confirmation.expires_at <= now:
        raise _error(
            "confirmation_expired",
            "This confirmation has expired. Preview the order again.",
            409,
        )


def _invalidate_and_raise(
    session: Session, confirmation: OrderConfirmation, now: datetime, error: AppError
) -> NoReturn:
    """Fail closed: a confirmation that failed a check can never be used later.

    Called before anything else was written in the transaction, so committing
    here stores only the invalidation. A compare-and-set, like ``_consume``:
    if the row was consumed or invalidated in the meantime, nothing changes,
    so the "never both consumed and invalidated" CHECK can never turn this
    refusal into a 500.
    """
    table = OrderConfirmation.__table__
    stamp = _later(now, confirmation.created_at)  # never before created_at (D-050)
    session.execute(
        update(table)
        .where(
            table.c.id == confirmation.id,
            table.c.consumed_at.is_(None),
            table.c.invalidated_at.is_(None),
        )
        .values(invalidated_at=stamp, updated_at=stamp)
    )
    session.commit()
    raise error


def _verify_against_preview(
    session: Session,
    user: User,
    settings: Settings,
    now: datetime,
    cart: Cart | None,
    confirmation: OrderConfirmation,
) -> CheckedCart:
    """Everything the confirmation was bound to must still hold, and every
    rule must still pass. Any failure invalidates the confirmation."""
    if cart is None or cart.id != confirmation.cart_id or cart.version != confirmation.cart_version:
        _invalidate_and_raise(
            session,
            confirmation,
            now,
            _error("cart_changed", _SECTION_MESSAGES["cart"] + " Preview it again.", 409),
        )
    try:
        checked = _check_cart(session, user, settings, now, cart)
    except AppError as error:
        _invalidate_and_raise(session, confirmation, now, error)
    stored = confirmation.section_digests or {}
    for section in SECTION_ORDER:
        if stored.get(section) != checked.digests[section]:
            _invalidate_and_raise(
                session,
                confirmation,
                now,
                _error(
                    f"{section}_changed", _SECTION_MESSAGES[section] + " Preview it again.", 409
                ),
            )
    if (
        checked.fingerprint != confirmation.cart_fingerprint
        or checked.out.pricing.total_paise != confirmation.total_paise
    ):  # cannot differ when every section matched; checked anyway (fail closed)
        _invalidate_and_raise(
            session,
            confirmation,
            now,
            _error("prices_changed", _SECTION_MESSAGES["prices"] + " Preview it again.", 409),
        )
    try:
        _ensure_within_request_limit(checked, confirmation.max_total_paise)
    except AppError as error:
        _invalidate_and_raise(session, confirmation, now, error)
    return checked


def _begin_locked(session: Session, user_id: uuid.UUID) -> Cart | None:
    """End the read transaction of authentication and lock the cart FIRST
    (the same lock as every cart change, so they run one after another)."""
    session.commit()
    session.expire_all()
    return cart_service.lock_active_cart(session, user_id)


# ---------------------------------------------------------------------------
# Preview
# ---------------------------------------------------------------------------


def preview_order(
    session: Session, user: User, body: PreviewOrderIn, settings: Settings, now: datetime
) -> OrderPreviewOut:
    user_id = user.id
    max_total = decimal_rupees_to_paise(body.max_total) if body.max_total is not None else None

    def attempt() -> OrderPreviewOut:
        cart = _begin_locked(session, user_id)
        checked = _check_cart(session, user, settings, now, cart)
        _ensure_within_request_limit(checked, max_total)
        # The newest preview wins: older open confirmations of this cart die.
        cart_service.invalidate_confirmations(session, checked.cart, now)

        token = new_confirmation_id()
        total = checked.out.pricing.total_paise
        high_value = is_high_value(total)
        stage = ConfirmationStage.HIGH_VALUE_PENDING if high_value else ConfirmationStage.STANDARD
        expires_at = now + timedelta(seconds=settings.confirmation_ttl_seconds)
        session.add(
            OrderConfirmation(
                token_digest=confirmation_digest(token),
                user_id=user_id,
                cart_id=checked.cart.id,
                cart_version=checked.cart.version,
                cart_fingerprint=checked.fingerprint,
                total_paise=total,
                stage=stage,
                expires_at=expires_at,
                max_total_paise=max_total,
                section_digests=checked.digests,
                created_at=now,
                updated_at=now,
            )
        )
        session.commit()
        logger.info(
            "order previewed",
            extra={"user_id": str(user_id), "high_value": high_value},
        )
        if high_value:
            next_step = (
                f"The total {_rupees(total)} is above {_rupees(HIGH_VALUE_THRESHOLD_PAISE)}, so "
                "it needs a second, explicit confirmation of the amount: ask the user, then "
                "POST /api/orders/confirm-high-value with this confirmation_id and the total. "
                "After that, POST /api/orders places the order."
            )
        else:
            next_step = (
                "Show the user the items, total and ETA. Only if they confirm, POST /api/orders "
                "with this confirmation_id."
            )
        return OrderPreviewOut(
            confirmation_id=token,
            stage=stage,
            expires_at=to_ist(expires_at),
            expires_in_seconds=settings.confirmation_ttl_seconds,
            requires_high_value_confirmation=high_value,
            cart=checked.out,
            delivery_address=DeliveryAddressOut(
                text=_address_text(checked.address),
                city=checked.address.city,
                location_source=checked.address.location_source.value,  # type: ignore[arg-type]
            ),
            spending_limit=_spending_limit(checked, max_total),
            next_step=next_step,
        )

    return cart_service.with_retries(session, user, attempt)


# ---------------------------------------------------------------------------
# The second confirmation (orders above ₹2,000)
# ---------------------------------------------------------------------------


def confirm_high_value(
    session: Session, user: User, body: ConfirmHighValueIn, settings: Settings, now: datetime
) -> ConfirmationOut:
    user_id = user.id
    stated_total = decimal_rupees_to_paise(body.total)

    def attempt() -> ConfirmationOut:
        cart = _begin_locked(session, user_id)
        confirmation = _find_confirmation(session, user_id, body.confirmation_id)
        _ensure_open(session, confirmation, now)
        if confirmation.stage is ConfirmationStage.STANDARD:
            raise _error(
                "high_value_confirmation_not_needed",
                f"This order is not above {_rupees(HIGH_VALUE_THRESHOLD_PAISE)}; place it "
                "directly with POST /api/orders.",
                409,
            )
        if confirmation.stage is ConfirmationStage.HIGH_VALUE_PENDING:
            if stated_total != confirmation.total_paise:
                # A wrong amount is refused but does not burn the confirmation:
                # the total is not a secret, only the approval must be exact.
                raise _error(
                    "high_value_total_mismatch",
                    f"The total to confirm is {_rupees(confirmation.total_paise)}, not "
                    f"{_rupees(stated_total)}. Confirm the exact amount shown in the preview.",
                    422,
                    [{"field": "total", "message": "does not match the preview", "type": "value"}],
                )
            _verify_against_preview(session, user, settings, now, cart, confirmation)
            stamp = _later(now, confirmation.created_at)
            confirmation.stage = ConfirmationStage.HIGH_VALUE_CONFIRMED
            confirmation.high_value_confirmed_at = stamp
            confirmation.updated_at = stamp
            session.commit()
            logger.info("high-value order confirmed", extra={"user_id": str(user_id)})
        # Already confirmed: confirming again changes nothing (safe retry).
        return ConfirmationOut(
            stage=confirmation.stage,
            total=paise_to_rupees(confirmation.total_paise),
            total_paise=confirmation.total_paise,
            expires_at=to_ist(confirmation.expires_at),
            high_value_confirmed_at=to_ist(confirmation.high_value_confirmed_at)
            if confirmation.high_value_confirmed_at
            else None,
            next_step="Both confirmations are recorded. POST /api/orders with the same "
            "confirmation_id to place the order.",
        )

    return cart_service.with_retries(session, user, attempt)


# ---------------------------------------------------------------------------
# Placing the order
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class OrderPlacement:
    order: OrderOut
    replayed: bool


def _consume(session: Session, confirmation: OrderConfirmation, now: datetime) -> None:
    """Mark the confirmation used. The WHERE clause makes this a compare-and-
    set: if another request consumed or invalidated it first, 0 rows change."""
    table = OrderConfirmation.__table__
    stamp = _later(now, confirmation.created_at)
    result = session.execute(
        update(table)
        .where(
            table.c.id == confirmation.id,
            table.c.consumed_at.is_(None),
            table.c.invalidated_at.is_(None),
        )
        .values(consumed_at=stamp, updated_at=stamp)
    )
    if result.rowcount != 1:  # type: ignore[attr-defined]
        raise _error(
            "confirmation_already_used",
            "This confirmation was used by another request at the same moment.",
            409,
        )


def _create_order(
    session: Session,
    user_id: uuid.UUID,
    checked: CheckedCart,
    confirmation: OrderConfirmation,
    now: datetime,
) -> Order:
    out, cart, address = checked.out, checked.cart, checked.address
    eta = out.eta
    assert eta is not None  # noqa: S101 - _check_cart guarantees it
    pricing = out.pricing
    order = Order(
        reference=new_order_reference(),
        user_id=user_id,
        cart_id=cart.id,
        confirmation_id=confirmation.id,
        restaurant_id=checked.restaurant.id,
        restaurant_name=checked.restaurant.name,
        status=OrderStatus.PLACED,
        delivery_address_text=_address_text(address),
        delivery_city=address.city,
        delivery_lat=address.lat,
        delivery_lng=address.lng,
        delivery_location_source=address.location_source,
        distance_km=eta.distance_km,
        prep_minutes=eta.prep_minutes,
        travel_minutes=eta.travel_minutes,
        estimated_delivery_at=now + timedelta(minutes=eta.eta_minutes),
        subtotal_paise=pricing.subtotal_paise,
        taxes_paise=pricing.taxes_paise,
        delivery_fee_paise=pricing.delivery_fee_paise,
        total_paise=pricing.total_paise,
        is_high_value=is_high_value(pricing.total_paise),
        placed_at=now,
        created_at=now,
        updated_at=now,
    )
    for number, item in enumerate(sorted(cart.items, key=lambda i: i.id), start=1):
        dish = checked.dishes[item.dish_id]
        allergens = dish.allergens
        order.items.append(
            OrderItem(
                line_number=number,
                dish_id=dish.id,
                dish_name=dish.name,
                unit_price_paise=dish.price_paise,
                quantity=item.quantity,
                line_total_paise=dish.price_paise * item.quantity,
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                allergen_status=dish.allergen_status,
                allergens=sorted(a.value for a in allergens) if allergens is not None else [],
                created_at=now,
            )
        )
    order.events.append(
        OrderStatusEvent(
            status=OrderStatus.PLACED,
            source=OrderEventSource.SYSTEM,
            note="Order placed after explicit confirmation",
            occurred_at=now,
        )
    )
    session.add(order)
    cart.status = CartStatus.CHECKED_OUT  # the next cart request starts a new cart
    cart.checked_out_at = now
    session.flush()
    return order


def place_order(
    session: Session,
    user: User,
    body: PlaceOrderIn,
    settings: Settings,
    now: datetime,
    idempotency_key: str | None = None,
) -> OrderPlacement:
    user_id = user.id
    request = idempotency_service.build_request(
        idempotency_key,
        "orders.place",
        None,
        # The fingerprint never needs the id itself, only its digest.
        {"confirmation": confirmation_digest(body.confirmation_id)},
    )

    def attempt() -> OrderPlacement:
        cart = _begin_locked(session, user_id)
        stored = _replay(session, user, request)
        if stored is not None:
            return OrderPlacement(OrderOut.model_validate(stored), replayed=True)
        confirmation = _find_confirmation(session, user_id, body.confirmation_id)
        _ensure_open(session, confirmation, now)
        if confirmation.stage is ConfirmationStage.HIGH_VALUE_PENDING:
            raise _error(
                "high_value_confirmation_required",
                f"This order totals {_rupees(confirmation.total_paise)}, above "
                f"{_rupees(HIGH_VALUE_THRESHOLD_PAISE)}. Ask the user to confirm this exact "
                "amount, then POST /api/orders/confirm-high-value before placing it.",
                409,
            )
        checked = _verify_against_preview(session, user, settings, now, cart, confirmation)
        _consume(session, confirmation, now)
        order = _create_order(session, user_id, checked, confirmation, now)
        out = order_out(order, now)
        _remember(session, user, request, 201, out, settings)
        session.commit()
        logger.info(
            "order placed",
            extra={
                "user_id": str(user_id),
                "order_id": str(order.id),
                "high_value": order.is_high_value,
            },
        )
        return OrderPlacement(out, replayed=False)

    return cart_service.with_retries(session, user, attempt, OrderConflictError)


def _replay(
    session: Session, user: User, request: IdempotentRequest | None
) -> dict[str, Any] | None:
    if request is None:
        return None
    stored = idempotency_service.find_replay(session, user, request, utc_now())
    if stored is not None:
        session.commit()
    return stored


def _remember(
    session: Session,
    user: User,
    request: IdempotentRequest | None,
    status: int,
    out: OrderOut,
    settings: Settings,
) -> None:
    if request is None:
        return
    idempotency_service.remember(
        session,
        user,
        request,
        status,
        out.model_dump(mode="json"),
        utc_now(),
        timedelta(hours=settings.idempotency_ttl_hours),
    )


# ---------------------------------------------------------------------------
# Reading orders: the lifecycle advances on read (D-004)
# ---------------------------------------------------------------------------


def _schedule(order: Order) -> lifecycle.Schedule:
    return lifecycle.schedule(order.placed_at, order.prep_minutes, order.estimated_delivery_at)


def _order_query(user_id: uuid.UUID) -> Any:
    return (
        select(Order)
        .where(Order.user_id == user_id)
        .options(selectinload(Order.items), selectinload(Order.events))
    )


def _normalize_reference(reference: str) -> str:
    candidate = reference.strip().upper()
    if not re.fullmatch(ORDER_REFERENCE_PATTERN, candidate):
        raise OrderNotFoundError()
    return candidate


def _lock_order(session: Session, user_id: uuid.UUID, reference: str) -> Order | None:
    """Lock one of the user's orders (first statement of the transaction)."""
    query = _order_query(user_id).where(Order.reference == reference)
    if session.get_bind().dialect.name == "sqlite":
        orders = Order.__table__
        # Touching only updated_at (a lifecycle column) passes the triggers.
        session.execute(
            update(orders)
            .where(orders.c.user_id == user_id, orders.c.reference == reference)
            .values(updated_at=orders.c.updated_at)
        )
        return session.scalars(query).one_or_none()
    return session.scalars(query.with_for_update(of=Order)).one_or_none()


def _advance(order: Order, now: datetime) -> bool:
    """Record every due step once, in order, with its scheduled time."""
    due = lifecycle.due_transitions(_schedule(order), order.status, now)
    for status, moment in due:
        order.events.append(
            OrderStatusEvent(status=status, source=OrderEventSource.SIMULATION, occurred_at=moment)
        )
        order.status = status
        if status is OrderStatus.DELIVERED:
            order.delivered_at = moment
    if due:
        order.updated_at = _later(now, order.placed_at)
    return bool(due)


def _advance_locked(session: Session, user: User, reference: str, now: datetime) -> Order:
    user_id = user.id

    def attempt() -> Order:
        session.commit()
        session.expire_all()
        order = _lock_order(session, user_id, reference)
        if order is None:  # pragma: no cover - orders are never deleted
            raise OrderNotFoundError()
        _advance(order, now)
        session.commit()
        return order

    # Two readers at once: the UNIQUE (order_id, status) makes the second
    # one's insert fail, and its retry finds the steps already recorded.
    return cart_service.with_retries(session, user, attempt, OrderConflictError)


def _is_due(order: Order, now: datetime) -> bool:
    return bool(lifecycle.due_transitions(_schedule(order), order.status, now))


def get_order(session: Session, user: User, reference: str, now: datetime) -> OrderOut:
    """Track one of the user's orders (another user's is "not found")."""
    reference = _normalize_reference(reference)
    order = session.scalars(_order_query(user.id).where(Order.reference == reference)).one_or_none()
    if order is None:
        raise OrderNotFoundError()
    if _is_due(order, now):
        order = _advance_locked(session, user, reference, now)
    return order_out(order, now)


def list_orders(
    session: Session, user: User, now: datetime, limit: int = 20, offset: int = 0
) -> OrderListOut:
    """The user's orders, newest first, with statuses brought up to date."""
    limit = max(1, min(limit, MAX_ORDERS_PAGE))
    query = (
        _order_query(user.id)
        .order_by(Order.placed_at.desc(), Order.id.desc())
        .offset(offset)
        .limit(limit + 1)
    )
    orders = list(session.scalars(query).all())
    has_more = len(orders) > limit
    orders = orders[:limit]
    due = [order.reference for order in orders if _is_due(order, now)]
    if due:
        refreshed = {ref: _advance_locked(session, user, ref, now) for ref in due}
        orders = [refreshed.get(order.reference, order) for order in orders]
    return OrderListOut(
        orders=[_summary(order) for order in orders],
        next_offset=offset + limit if has_more else None,
    )


# ---------------------------------------------------------------------------
# Cancelling
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class OrderMutation:
    order: OrderOut
    replayed: bool


def cancel_order(
    session: Session,
    user: User,
    reference: str,
    body: CancelOrderIn,
    settings: Settings,
    now: datetime,
    idempotency_key: str | None = None,
) -> OrderMutation:
    """Cancel while the order is ``placed`` or ``accepted`` (D-055)."""
    reference = _normalize_reference(reference)
    user_id = user.id
    request = idempotency_service.build_request(
        idempotency_key, "orders.cancel", reference, body.model_dump(mode="json")
    )

    def attempt() -> OrderMutation:
        session.commit()
        session.expire_all()
        order = _lock_order(session, user_id, reference)
        if order is None:
            raise OrderNotFoundError()
        stored = _replay(session, user, request)
        if stored is not None:
            return OrderMutation(OrderOut.model_validate(stored), replayed=True)
        _advance(order, now)
        refusal = _cancel_refusal(order)
        if refusal is not None:
            session.commit()  # keep the steps that became due; the refusal changes nothing else
            raise refusal
        last_event = max((e.occurred_at for e in order.events), default=order.placed_at)
        moment = _later(now, order.placed_at, last_event)
        order.status = OrderStatus.CANCELLED
        order.cancelled_at = moment
        order.cancellation_reason = body.reason
        order.updated_at = moment
        order.events.append(
            OrderStatusEvent(
                status=OrderStatus.CANCELLED,
                source=OrderEventSource.USER,
                note="Cancelled by the customer",
                occurred_at=moment,
            )
        )
        session.flush()
        out = order_out(order, now)
        _remember(session, user, request, 200, out, settings)
        session.commit()
        logger.info("order cancelled", extra={"user_id": str(user_id), "order_id": str(order.id)})
        return OrderMutation(out, replayed=False)

    return cart_service.with_retries(session, user, attempt, OrderConflictError)


def _cancel_refusal(order: Order) -> AppError | None:
    if order.status is OrderStatus.CANCELLED:
        return _error("order_already_cancelled", "This order is already cancelled.", 409)
    if order.status is OrderStatus.DELIVERED:
        return _error(
            "order_not_cancellable",
            "This order was delivered; it can no longer be cancelled.",
            409,
        )
    if not lifecycle.can_cancel(order.status):
        started = _schedule(order).preparing_at
        return _error(
            "order_not_cancellable",
            f"The restaurant started preparing this order at {_ist_clock(started)}; it can no "
            "longer be cancelled.",
            409,
        )
    return None


# ---------------------------------------------------------------------------
# Responses
# ---------------------------------------------------------------------------


def _item_out(item: OrderItem) -> OrderItemOut:
    return OrderItemOut(
        line_number=item.line_number,
        dish_id=item.dish_id,
        name=item.dish_name,
        unit_price=paise_to_rupees(item.unit_price_paise),
        unit_price_paise=item.unit_price_paise,
        quantity=item.quantity,
        line_total=paise_to_rupees(item.line_total_paise),
        line_total_paise=item.line_total_paise,
        veg_type=item.veg_type,
        jain_friendly=item.jain_friendly,
        allergen_status=item.allergen_status,
        allergens=list(item.allergens) if item.allergen_status is AllergenStatus.DECLARED else None,
    )


def order_out(order: Order, now: datetime) -> OrderOut:
    plan = _schedule(order)
    following = lifecycle.next_step(plan, order.status)
    until = lifecycle.cancellable_until(plan, order.status)
    events = sorted(order.events, key=lambda e: (e.occurred_at, e.id or 0))
    return OrderOut(
        id=order.id,
        reference=order.reference,
        status=order.status,
        status_label=lifecycle.STATUS_LABELS[order.status],
        is_terminal=order.status in lifecycle.TERMINAL_STATUSES,
        restaurant=OrderRestaurantOut(id=order.restaurant_id, name=order.restaurant_name),
        items=[_item_out(item) for item in sorted(order.items, key=lambda i: i.line_number)],
        item_count=sum(item.quantity for item in order.items),
        pricing=OrderPricingOut(
            subtotal=paise_to_rupees(order.subtotal_paise),
            subtotal_paise=order.subtotal_paise,
            taxes=paise_to_rupees(order.taxes_paise),
            taxes_paise=order.taxes_paise,
            delivery_fee=paise_to_rupees(order.delivery_fee_paise),
            delivery_fee_paise=order.delivery_fee_paise,
            total=paise_to_rupees(order.total_paise),
            total_paise=order.total_paise,
        ),
        is_high_value=order.is_high_value,
        delivery=OrderDeliveryOut(
            address_text=order.delivery_address_text,
            city=order.delivery_city,
            location_source=order.delivery_location_source.value,  # type: ignore[arg-type]
            distance_km=order.distance_km,
            prep_minutes=order.prep_minutes,
            travel_minutes=order.travel_minutes,
            eta_minutes=order.prep_minutes + order.travel_minutes,
            estimated_delivery_at=to_ist(order.estimated_delivery_at),
        ),
        placed_at=to_ist(order.placed_at),
        delivered_at=to_ist(order.delivered_at) if order.delivered_at else None,
        cancelled_at=to_ist(order.cancelled_at) if order.cancelled_at else None,
        cancellation_reason=order.cancellation_reason,
        can_cancel=lifecycle.can_cancel(order.status),
        cancellable_until=to_ist(until) if until else None,
        next_status=NextStatusOut(
            status=following[0],
            label=lifecycle.STATUS_LABELS[following[0]],
            expected_at=to_ist(following[1]),
        )
        if following
        else None,
        timeline=[
            OrderEventOut(
                status=event.status,
                label=lifecycle.STATUS_LABELS[event.status],
                source=event.source,
                note=event.note,
                occurred_at=to_ist(event.occurred_at),
            )
            for event in events
        ],
        evaluated_at=to_ist(now),
    )


def _summary(order: Order) -> OrderSummaryOut:
    return OrderSummaryOut(
        reference=order.reference,
        status=order.status,
        status_label=lifecycle.STATUS_LABELS[order.status],
        restaurant=OrderRestaurantOut(id=order.restaurant_id, name=order.restaurant_name),
        item_count=sum(item.quantity for item in order.items),
        total=paise_to_rupees(order.total_paise),
        total_paise=order.total_paise,
        placed_at=to_ist(order.placed_at),
        estimated_delivery_at=to_ist(order.estimated_delivery_at),
    )
