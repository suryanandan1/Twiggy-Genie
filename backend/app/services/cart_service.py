"""The cart: one active cart per user, shared by /api/cart and the MCP tools.

Every change goes through ``_write``, which, in ONE transaction:

1. ends the read-only transaction started by authentication, then LOCKS the
   user's active cart row (PostgreSQL: ``SELECT ... FOR UPDATE``; SQLite has
   no row locks, so a write statement takes its database write lock).
   Concurrent changes to one cart therefore run one after the other;
2. returns the stored result if this ``Idempotency-Key`` was already used;
3. runs the operation: every check first, then the change;
4. bumps the cart version (exactly +1) and invalidates open confirmations;
5. re-prices the cart and refuses a change that INCREASES the payable total
   above the user's budget;
6. stores the result for the ``Idempotency-Key`` and commits.

Any refusal rolls the whole transaction back, so nothing changes. That is
what makes "replace" atomic: a refused replacement keeps the original item.
Write conflicts (a race to create the cart, SQLite's "database is locked")
are retried up to 3 times, then answered with ``409 cart_conflict``.

Checks before food is ADDED (add, increase, replace), in this order:

  1. authenticated user                       the route's CurrentUser
  2. dish exists                              404 dish_not_found
  3. restaurant open now (Asia/Kolkata)       409 restaurant_closed
  4. dish available                           409 dish_unavailable
  5. diet                                     422 diet_not_allowed
  6. allergens (incl. unknown, untracked)     422 allergen_not_allowed
  7. quantity within 1-50 per line            422 quantity_out_of_range
  8. delivery address in the restaurant's city
                                              422 delivery_address_required
                                              422 outside_delivery_city
     one restaurant per cart (D-045)          409 cart_has_other_restaurant
  9. payable total within the budget          422 budget_exceeded

Removing food (decrease, remove, clear) is always allowed, so a user can
fix a cart that a closed restaurant or a new allergy made invalid. Reading
the cart re-runs the same checks and lists what is wrong in ``issues``.

The budget is the profile's default budget. Only the user can change it
(PATCH /api/profile); no cart request field can raise it (D-048). The one
exception is an EXPLICIT budget authorization for this cart
(``PUT /api/cart/budget-authorization``, D-053): a separate request that
names an amount in rupees. It replaces the default budget for this cart
only, expires (``BUDGET_AUTHORIZATION_TTL_SECONDS``), ends when the cart is
cleared or checked out, and is never created by any other request: asking
for a large quantity is not an authorization.
"""

import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any, Literal

from sqlalchemy import case, literal, select, update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.orm.attributes import flag_modified
from sqlalchemy.orm.exc import StaleDataError

from app.core.config import Settings
from app.core.errors import AppError
from app.db.session import begin_change
from app.domain.dietary import suitable_diets
from app.domain.dish_filter import DishCriteria, dish_rejection_reasons
from app.domain.eta import (
    CartLine,
    Coordinates,
    EtaModel,
    InvalidCoordinatesError,
    cart_prep_minutes,
)
from app.domain.money import (
    HIGH_VALUE_THRESHOLD_PAISE,
    decimal_rupees_to_paise,
    paise_to_rupees,
)
from app.domain.pricing import EMPTY_CART_PRICING, CartPricing, FeePolicy, PriceLine, price_cart
from app.models import (
    MAX_ITEM_QUANTITY,
    Cart,
    CartItem,
    DeliveryAddress,
    Dish,
    OrderConfirmation,
    Restaurant,
    User,
)
from app.models.enums import CartStatus
from app.schemas.cart import (
    AddCartItemIn,
    BudgetAuthorizationIn,
    CartBudgetOut,
    CartEtaOut,
    CartIssue,
    CartItemOut,
    CartOut,
    CartPricingOut,
    FeePolicyOut,
    UpdateCartItemIn,
)
from app.schemas.catalog import DeliveryOut, RestaurantBrief
from app.services import catalog_service, idempotency_service, profile_service
from app.services.catalog_service import DIET_STRICTNESS, DishNotFoundError
from app.services.idempotency_service import IdempotentRequest
from app.utils.time import to_ist, utc_now

logger = logging.getLogger(__name__)

MAX_CART_LINES = 25  # a restaurant has 25 dishes in the dataset
MAX_WRITE_ATTEMPTS = 3


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Problem:
    """One reason a cart change is refused (or a cart cannot be ordered)."""

    code: str
    message: str
    status: int
    field: str | None = None


class CartRuleError(AppError):
    def __init__(self, problem: Problem) -> None:
        details = (
            [{"field": problem.field, "message": problem.message, "type": problem.code}]
            if problem.field
            else None
        )
        super().__init__(
            problem.message, code=problem.code, status_code=problem.status, details=details
        )


class CartItemNotFoundError(AppError):
    status_code = 404
    code = "cart_item_not_found"

    def __init__(self) -> None:
        super().__init__("Your cart has no item with this id.")


class CartConflictError(AppError):
    status_code = 409
    code = "cart_conflict"

    def __init__(self) -> None:
        super().__init__(
            "Your cart was being changed by another request at the same moment. Please retry."
        )


def _rupees(paise: int) -> str:
    return f"₹{paise // 100}.{paise % 100:02d}"


# ---------------------------------------------------------------------------
# Who is ordering: the user's rules, address, budget and the price policy
# ---------------------------------------------------------------------------


BudgetSource = Literal["profile_default_budget", "order_budget_authorization"]


@dataclass
class CartContext:
    user: User
    criteria: DishCriteria
    address: DeliveryAddress | None
    budget_paise: int | None
    now: datetime  # business time: opening hours, ETA
    settings: Settings
    eta: EtaModel
    fees: FeePolicy
    budget_source: BudgetSource | None = None
    budget_expires_at: datetime | None = None  # an authorization's expiry (UTC)


def fee_policy(settings: Settings) -> FeePolicy:
    return FeePolicy(
        tax_rate_basis_points=settings.tax_rate_basis_points,
        delivery_base_paise=settings.delivery_fee_base_paise,
        delivery_included_km=settings.delivery_fee_included_km,
        delivery_per_km_paise=settings.delivery_fee_per_km_paise,
    )


def active_budget_authorization(cart: Cart | None, now: datetime) -> int | None:
    """The cart's explicit budget authorization in paise, if it is still valid."""
    if cart is None or cart.budget_authorized_paise is None:
        return None
    expires_at = cart.budget_authorization_expires_at
    if expires_at is None or expires_at <= now:
        return None
    return cart.budget_authorized_paise


def _context(
    user: User, settings: Settings, now: datetime, cart: Cart | None = None
) -> CartContext:
    profile = user.profile
    budget = profile.default_budget_paise if profile else None
    source: BudgetSource | None = "profile_default_budget" if budget is not None else None
    expires_at = None
    authorized = active_budget_authorization(cart, now)
    if authorized is not None and cart is not None:
        budget, source = authorized, "order_budget_authorization"
        expires_at = cart.budget_authorization_expires_at
    return CartContext(
        user=user,
        # Availability is its own check (step 4), so the filter skips it.
        criteria=replace(catalog_service.profile_safety_criteria(user), include_unavailable=True),
        address=profile_service.default_address(user),
        budget_paise=budget,
        now=now,
        settings=settings,
        eta=catalog_service.eta_model(settings),
        fees=fee_policy(settings),
        budget_source=source,
        budget_expires_at=expires_at,
    )


def checkout_context(user: User, settings: Settings, now: datetime, cart: Cart) -> CartContext:
    """The same rules the cart applies, for preview and place_order."""
    return _context(user, settings, now, cart)


# ---------------------------------------------------------------------------
# Loading and locking
# ---------------------------------------------------------------------------


def _active_cart_query(user_id: uuid.UUID) -> Any:
    return (
        select(Cart)
        .where(Cart.user_id == user_id, Cart.status == CartStatus.ACTIVE)
        .options(selectinload(Cart.items))
    )


def _lock_active_cart(session: Session, user_id: uuid.UUID) -> Cart | None:
    """Lock the user's active cart row until the transaction ends.

    This must be the transaction's FIRST statement. On SQLite a read before
    the write would pin an old snapshot, and the write could then fail with
    "database is locked" instead of waiting its turn.
    """
    if session.get_bind().dialect.name == "sqlite":
        # No row locks in SQLite: any write takes the database write lock
        # (waiting up to busy_timeout), which serialises writers just as well.
        carts = Cart.__table__
        session.execute(
            update(carts)
            .where(carts.c.user_id == user_id, carts.c.status == CartStatus.ACTIVE)
            .values(updated_at=carts.c.updated_at)
        )
        return session.scalars(_active_cart_query(user_id)).one_or_none()
    return session.scalars(_active_cart_query(user_id).with_for_update(of=Cart)).one_or_none()


def _load_dishes(session: Session, dish_ids: list[str]) -> dict[str, Dish]:
    if not dish_ids:
        return {}
    dishes = session.scalars(
        select(Dish)
        .where(Dish.id.in_(dish_ids))
        .options(selectinload(Dish.allergen_rows), selectinload(Dish.restaurant))
    ).all()
    return {dish.id: dish for dish in dishes}


def _load_dish(session: Session, dish_id: str) -> Dish:
    dish_id = catalog_service.normalize_id(dish_id)
    dish = _load_dishes(session, [dish_id]).get(dish_id)
    if dish is None:
        raise DishNotFoundError()
    return dish


def _find_item(cart: Cart, item_id: int) -> CartItem:
    # Only lines of THIS user's active cart can be found: another user's
    # item id (or an old cart's) is simply "not found".
    item = next((i for i in cart.items if i.id == item_id), None)
    if item is None:
        raise CartItemNotFoundError()
    return item


# ---------------------------------------------------------------------------
# The checks (steps 3 to 8 of the module docstring)
# ---------------------------------------------------------------------------


def _dish_problems(dish: Dish, ctx: CartContext) -> list[Problem]:
    """Steps 3-6 for one dish: restaurant open, available, diet, allergens."""
    problems: list[Problem] = []
    closed = catalog_service.closed_reason(dish.restaurant, ctx.now, ctx.settings)
    if closed:
        problems.append(Problem("restaurant_closed", closed, 409, "dish_id"))
    if not dish.is_available:
        problems.append(
            Problem("dish_unavailable", f"{dish.name} is not available right now.", 409, "dish_id")
        )
    reasons = dish_rejection_reasons(dish, ctx.criteria)
    if "diet" in reasons:
        problems.append(
            Problem(
                "diet_not_allowed",
                f"{dish.name} is not suitable for your {ctx.criteria.diet} diet.",
                422,
                "dish_id",
            )
        )
    contained = [r.split(":", 1)[1] for r in reasons if r.startswith("allergen:")]
    untracked = [r.split(":", 1)[1] for r in reasons if r.startswith("allergen_unverifiable:")]
    if contained:
        problems.append(
            Problem(
                "allergen_not_allowed",
                f"{dish.name} contains {' and '.join(contained)}, which your profile excludes.",
                422,
                "dish_id",
            )
        )
    elif "allergens_unknown" in reasons:
        problems.append(
            Problem(
                "allergen_not_allowed",
                f"{dish.name} has no declared allergen information, so it cannot be "
                "confirmed safe for your allergies.",
                422,
                "dish_id",
            )
        )
    elif untracked:
        problems.append(
            Problem(
                "allergen_not_allowed",
                f"Your profile lists {' and '.join(untracked)}, which the menu data does not "
                "track, so no dish can be confirmed safe (policy P12).",
                422,
                "dish_id",
            )
        )
    return problems


def _quantity_problem(quantity: int) -> Problem | None:
    if 1 <= quantity <= MAX_ITEM_QUANTITY:
        return None
    return Problem(
        "quantity_out_of_range",
        f"A cart line holds 1 to {MAX_ITEM_QUANTITY} portions; this change would make it "
        f"{quantity}.",
        422,
        "quantity",
    )


def _delivery_problem(restaurant: Restaurant, ctx: CartContext) -> Problem | None:
    if ctx.address is None:
        return Problem(
            "delivery_address_required",
            "Add a delivery address to your profile first (PATCH /api/profile).",
            422,
        )
    if restaurant.city != ctx.address.city:
        return Problem(
            "outside_delivery_city",
            f"{restaurant.name} is in {restaurant.city}, but your delivery address is in "
            f"{ctx.address.city}.",
            422,
            "dish_id",
        )
    return None


def _ensure_can_add(
    session: Session,
    dish: Dish,
    new_quantity: int,
    cart: Cart,
    ctx: CartContext,
    *,
    replacing: CartItem | None = None,
) -> None:
    """Raise the FIRST problem, in the documented order (steps 3 to 8)."""
    problems = _dish_problems(dish, ctx)
    for problem in (_quantity_problem(new_quantity), _delivery_problem(dish.restaurant, ctx)):
        if problem is not None:
            problems.append(problem)
    others = [i for i in cart.items if i is not replacing]
    if others and cart.restaurant_id != dish.restaurant_id:
        current = session.get(Restaurant, cart.restaurant_id)
        name = current.name if current else "another restaurant"
        problems.append(
            Problem(
                "cart_has_other_restaurant",
                f"Your cart has dishes from {name}. A cart holds one restaurant at a time: "
                "remove them or clear the cart first.",
                409,
                "dish_id",
            )
        )
    if problems:
        raise CartRuleError(problems[0])


# ---------------------------------------------------------------------------
# Delivery, price and ETA
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Delivery:
    in_city: bool | None
    distance_km: float | None
    travel_minutes: int | None
    problem: Problem | None


_NO_RESTAURANT = _Delivery(None, None, None, None)


def _delivery(restaurant: Restaurant, ctx: CartContext) -> _Delivery:
    problem = _delivery_problem(restaurant, ctx)
    if problem is not None:
        return _Delivery(None if ctx.address is None else False, None, None, problem)
    assert ctx.address is not None  # noqa: S101 - narrowed by _delivery_problem
    try:
        distance, travel = ctx.eta.travel(
            Coordinates(ctx.address.lat, ctx.address.lng),
            Coordinates(restaurant.lat, restaurant.lng),
        )
    except InvalidCoordinatesError:  # the CHECKs make this impossible; fail safe anyway
        bad = Problem("delivery_address_required", "The delivery location is invalid.", 422)
        return _Delivery(True, None, None, bad)
    return _Delivery(True, distance, travel, None)


def _price(
    items: list[CartItem], dishes: dict[str, Dish], delivery: _Delivery, ctx: CartContext
) -> CartPricing:
    lines = [PriceLine(dishes[i.dish_id].price_paise, i.quantity) for i in items]
    if not lines:
        return EMPTY_CART_PRICING
    if delivery.distance_km is None:
        # Not deliverable (flagged as an issue): food and tax only.
        subtotal = sum(line.total_paise for line in lines)
        return CartPricing(subtotal, ctx.fees.taxes_paise(subtotal), 0)
    return price_cart(lines, delivery.distance_km, ctx.fees)


def _total_paise(session: Session, cart: Cart, ctx: CartContext) -> int:
    items = list(cart.items)
    if not items:
        return 0
    dishes = _load_dishes(session, [i.dish_id for i in items])
    restaurant = session.get(Restaurant, cart.restaurant_id)
    delivery = _delivery(restaurant, ctx) if restaurant else _NO_RESTAURANT
    return _price(items, dishes, delivery, ctx).total_paise


def budget_message(
    pricing: CartPricing, budget_paise: int, source: BudgetSource | None, *, would: bool
) -> str:
    verb = "would be" if would else "is"
    head = (
        f"The total {verb} {_rupees(pricing.total_paise)} (food {_rupees(pricing.subtotal_paise)}"
        f" + GST {_rupees(pricing.taxes_paise)} + delivery {_rupees(pricing.delivery_fee_paise)})"
    )
    if source == "order_budget_authorization":
        return (
            f"{head}, above the budget of {_rupees(budget_paise)} you authorized for this "
            "order. To spend more, authorize a higher amount explicitly."
        )
    return (
        f"{head}, above your budget of {_rupees(budget_paise)}. To spend more, raise your "
        "default budget in your profile, or explicitly authorize a budget for this order "
        "(PUT /api/cart/budget-authorization)."
    )


# ---------------------------------------------------------------------------
# The response: the cart, re-checked now
# ---------------------------------------------------------------------------


def cart_out(session: Session, cart: Cart, ctx: CartContext) -> CartOut:
    items = sorted(cart.items, key=lambda i: i.id)
    dishes = _load_dishes(session, [i.dish_id for i in items])
    restaurant = session.get(Restaurant, cart.restaurant_id) if cart.restaurant_id else None
    issues: list[CartIssue] = []
    delivery = _NO_RESTAURANT
    brief = None
    if restaurant is not None:
        closed = catalog_service.closed_reason(restaurant, ctx.now, ctx.settings)
        if closed:
            issues.append(CartIssue(code="restaurant_closed", message=closed))
        delivery = _delivery(restaurant, ctx)
        if delivery.problem is not None:
            issues.append(CartIssue(code=delivery.problem.code, message=delivery.problem.message))  # type: ignore[arg-type]
        brief = RestaurantBrief(
            id=restaurant.id,
            name=restaurant.name,
            cuisine=restaurant.cuisine,
            city=restaurant.city,
            rating=restaurant.rating,
            price_band=restaurant.price_band,
            availability=catalog_service.restaurant_availability(
                restaurant, ctx.now, enforce_hours=ctx.settings.enforce_opening_hours
            ),
            delivery=DeliveryOut(
                in_your_city=delivery.in_city,
                distance_km=delivery.distance_km,
                travel_minutes=delivery.travel_minutes,
            ),
        )

    item_outs = []
    for item in items:
        dish = dishes[item.dish_id]
        problems = [p for p in _dish_problems(dish, ctx) if p.code != "restaurant_closed"]
        issues.extend(
            CartIssue(code=p.code, message=p.message, item_id=item.id, dish_id=dish.id)  # type: ignore[arg-type]
            for p in problems
        )
        allergens = dish.allergens
        item_outs.append(
            CartItemOut(
                id=item.id,
                dish_id=dish.id,
                name=dish.name,
                unit_price=paise_to_rupees(dish.price_paise),
                unit_price_paise=dish.price_paise,
                quantity=item.quantity,
                line_total=paise_to_rupees(dish.price_paise * item.quantity),
                line_total_paise=dish.price_paise * item.quantity,
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                suitable_diets=sorted(
                    suitable_diets(dish.veg_type, dish.jain_friendly),
                    key=DIET_STRICTNESS.__getitem__,
                ),
                spice_level=dish.spice_level,
                allergens=sorted(a.value for a in allergens) if allergens is not None else None,
                allergen_status=dish.allergen_status,
                prep_minutes=dish.prep_minutes,
                is_available=dish.is_available,
                issues=[p.code for p in problems],
            )
        )

    pricing = _price(items, dishes, delivery, ctx)
    budget = ctx.budget_paise
    within = None if budget is None else pricing.total_paise <= budget
    if within is False and budget is not None:
        issues.append(
            CartIssue(
                code="budget_exceeded",
                message=budget_message(pricing, budget, ctx.budget_source, would=False),
            )
        )

    eta = None
    if items and delivery.travel_minutes is not None and delivery.distance_km is not None:
        prep = cart_prep_minutes(
            [CartLine(dishes[i.dish_id].prep_minutes, i.quantity) for i in items],
            portions_per_batch=ctx.eta.portions_per_batch,
        )
        minutes = prep + delivery.travel_minutes
        eta = CartEtaOut(
            prep_minutes=prep,
            travel_minutes=delivery.travel_minutes,
            distance_km=delivery.distance_km,
            eta_minutes=minutes,
            estimated_delivery_at=to_ist(ctx.now + timedelta(minutes=minutes)),
            speed_kmh=ctx.eta.speed_kmh,
            portions_per_batch=ctx.eta.portions_per_batch,
        )

    tax_rule, delivery_rule = ctx.fees.describe()
    return CartOut(
        id=cart.id,
        version=cart.version,
        restaurant=brief,
        items=item_outs,
        line_count=len(items),
        item_count=sum(i.quantity for i in items),
        pricing=CartPricingOut(
            subtotal=paise_to_rupees(pricing.subtotal_paise),
            subtotal_paise=pricing.subtotal_paise,
            taxes=paise_to_rupees(pricing.taxes_paise),
            taxes_paise=pricing.taxes_paise,
            delivery_fee=paise_to_rupees(pricing.delivery_fee_paise),
            delivery_fee_paise=pricing.delivery_fee_paise,
            total=paise_to_rupees(pricing.total_paise),
            total_paise=pricing.total_paise,
            fee_policy=FeePolicyOut(
                tax=tax_rule,
                delivery=delivery_rule,
                tax_rate_percent=ctx.fees.tax_rate_percent,
                delivery_distance_km=delivery.distance_km,
            ),
        ),
        budget=CartBudgetOut(
            limit=paise_to_rupees(budget) if budget is not None else None,
            limit_paise=budget,
            source=ctx.budget_source if budget is not None else None,
            remaining=paise_to_rupees(budget - pricing.total_paise) if budget is not None else None,
            within_budget=within,
            authorization_expires_at=(
                to_ist(ctx.budget_expires_at) if ctx.budget_expires_at is not None else None
            ),
        ),
        eta=eta,
        requires_high_value_confirmation=pricing.total_paise > HIGH_VALUE_THRESHOLD_PAISE,
        issues=issues,
        ready_for_checkout=bool(items) and not issues,
        evaluated_at=to_ist(ctx.now),
    )


# ---------------------------------------------------------------------------
# Writing: lock, replay, change, version, confirmations, budget, remember
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CartMutation:
    cart: CartOut
    replayed: bool  # True: the stored result of an earlier identical request


Operation = Callable[[Session, Cart, CartContext], None]


def _is_retryable(error: Exception) -> bool:
    """A race with another request, not a bug: worth running again."""
    original = getattr(error, "orig", None)
    sqlstate = getattr(original, "sqlstate", None)
    text = str(original).lower()
    if isinstance(error, StaleDataError):
        return True
    if isinstance(error, IntegrityError):  # only UNIQUE: two requests creating the cart
        return sqlstate == "23505" or "unique constraint failed" in text
    if isinstance(error, OperationalError):  # deadlock, serialisation, SQLite busy
        return sqlstate in {"40001", "40P01"} or "database is locked" in text
    return False


def _with_retries[T](
    session: Session,
    user: User,
    attempt: Callable[[], T],
    conflict: Callable[[], AppError] = CartConflictError,
) -> T:
    """Run ``attempt``; on a race (see ``_is_retryable``) roll back and retry.

    After ``MAX_WRITE_ATTEMPTS`` races the client gets ``conflict()`` (409).
    """
    for number in range(1, MAX_WRITE_ATTEMPTS + 1):
        try:
            return attempt()
        except AppError:
            session.rollback()
            raise
        except (IntegrityError, OperationalError, StaleDataError) as error:
            session.rollback()
            if not _is_retryable(error):
                raise
            if number == MAX_WRITE_ATTEMPTS:
                logger.warning("write conflict, giving up", extra={"user_id": str(user.id)})
                raise conflict() from error
            logger.info("write conflict, retrying", extra={"user_id": str(user.id)})
    raise AssertionError("unreachable")  # pragma: no cover


def _invalidate_confirmations(session: Session, cart: Cart, stamp: datetime) -> None:
    """Mark the cart's open confirmations as unusable (D-047).

    The database requires ``invalidated_at >= created_at``. A confirmation
    may carry a ``created_at`` slightly AFTER this request's clock reading:
    the system clock stepped back (NTP), or another worker or host with a
    clock a little ahead issued it. Writing ``stamp`` as-is would then break
    that rule, and the non-retryable IntegrityError would turn every cart
    change into a 500 until the clock caught up. So the later of the two
    times is written; the rule itself stays exactly as strict.
    """
    confirmations = OrderConfirmation.__table__
    created_at = confirmations.c.created_at
    now = literal(stamp, type_=created_at.type)  # UTC conversion, as for the column
    session.execute(
        update(confirmations)
        .where(
            confirmations.c.cart_id == cart.id,
            confirmations.c.consumed_at.is_(None),
            confirmations.c.invalidated_at.is_(None),
        )
        .values(invalidated_at=case((created_at > now, created_at), else_=now))
    )


def _write(
    session: Session,
    user: User,
    settings: Settings,
    now: datetime,
    operation: Operation,
    idempotency: IdempotentRequest | None,
) -> CartMutation:
    user_id = user.id  # read now: after expire_all() it would cost a SELECT

    def attempt() -> CartMutation:
        session.commit()  # end the read transaction begun by authentication
        session.expire_all()  # re-read the profile and cart inside the lock
        cart = _lock_active_cart(session, user_id)
        # Read the clock only once we hold the lock, so timestamps follow
        # the order of the changes. (``now``, which tests may freeze, is
        # business time: opening hours and the ETA.)
        stamp = utc_now()
        if idempotency is not None:
            stored = idempotency_service.find_replay(session, user, idempotency, stamp)
            if stored is not None:
                session.commit()
                return CartMutation(CartOut.model_validate(stored), replayed=True)
        if cart is None:
            cart = Cart(user_id=user_id, status=CartStatus.ACTIVE)
            session.add(cart)
            session.flush()
        ctx = _context(user, settings, now, cart)
        total_before = _total_paise(session, cart, ctx)

        operation(session, cart, ctx)
        # The version goes up by exactly 1: UPDATE the cart row once, always.
        # flag_modified forces the UPDATE even when the new timestamp equals
        # the old one (two changes within one clock tick), because SQLAlchemy
        # skips the UPDATE, and so the version, when no value changed.
        cart.updated_at = stamp
        flag_modified(cart, "updated_at")
        session.flush()
        _invalidate_confirmations(session, cart, stamp)

        # The operation may have changed the budget authorization itself.
        ctx = _context(user, settings, now, cart)
        out = cart_out(session, cart, ctx)
        # Step 9: the complete payable total, compared with the budget. A
        # change that lowers the total is always allowed (it fixes things).
        budget = ctx.budget_paise
        total_after = out.pricing.total_paise
        if budget is not None and total_after > budget and total_after > total_before:
            pricing = CartPricing(
                out.pricing.subtotal_paise, out.pricing.taxes_paise, out.pricing.delivery_fee_paise
            )
            raise CartRuleError(
                Problem(
                    "budget_exceeded",
                    budget_message(pricing, budget, ctx.budget_source, would=True),
                    422,
                )
            )
        if idempotency is not None:
            idempotency_service.remember(
                session,
                user,
                idempotency,
                200,
                out.model_dump(mode="json"),
                stamp,
                timedelta(hours=settings.idempotency_ttl_hours),
            )
        session.commit()
        return CartMutation(out, replayed=False)

    return _with_retries(session, user, attempt)


# --- the operations ------------------------------------------------------------


def _remove_line(session: Session, cart: Cart, item: CartItem) -> None:
    cart.items.remove(item)  # delete-orphan: the row is deleted at flush
    # Delete the line BEFORE the cart row changes: the composite foreign key
    # (cart_id, restaurant_id) would refuse a restaurant change first (D-022).
    session.flush()
    if not cart.items:
        cart.restaurant_id = None  # an empty cart belongs to no restaurant


def _add_line(cart: Cart, dish: Dish, quantity: int, user: User) -> None:
    if not cart.items:
        cart.restaurant_id = dish.restaurant_id
    cart.items.append(
        CartItem(
            dish_id=dish.id,
            restaurant_id=dish.restaurant_id,
            quantity=quantity,
            added_by_user_id=user.id,
        )
    )


def _set_quantity(
    session: Session, cart: Cart, ctx: CartContext, item: CartItem, quantity: int
) -> None:
    if quantity == 0:  # only reachable through a negative delta
        _remove_line(session, cart, item)
        return
    if quantity > item.quantity:  # adding food: every check again
        _ensure_can_add(
            session, _load_dish(session, item.dish_id), quantity, cart, ctx, replacing=item
        )
    else:
        problem = _quantity_problem(quantity)
        if problem is not None:
            raise CartRuleError(problem)
    item.quantity = quantity


def _replace(
    session: Session, cart: Cart, ctx: CartContext, item: CartItem, dish_id: str, quantity: int
) -> None:
    dish = _load_dish(session, dish_id)
    if dish.id == item.dish_id:
        _set_quantity(session, cart, ctx, item, quantity)
        return
    # The new dish may already be another line: then the lines are merged.
    merged_into = next((i for i in cart.items if i is not item and i.dish_id == dish.id), None)
    new_quantity = quantity + (merged_into.quantity if merged_into else 0)
    _ensure_can_add(session, dish, new_quantity, cart, ctx, replacing=item)
    if dish.restaurant_id != cart.restaurant_id:
        # Only possible when this is the only line: the cart moves to the
        # new restaurant. Delete first, then insert (composite FK, D-022).
        _remove_line(session, cart, item)
        _add_line(cart, dish, quantity, ctx.user)
    elif merged_into is not None:
        merged_into.quantity = new_quantity
        cart.items.remove(item)
    else:  # same line, new dish: the item keeps its id
        item.dish_id = dish.id
        item.quantity = quantity


def _add_op(body: AddCartItemIn) -> Operation:
    def operation(session: Session, cart: Cart, ctx: CartContext) -> None:
        dish = _load_dish(session, body.dish_id)
        existing = next((i for i in cart.items if i.dish_id == dish.id), None)
        new_quantity = body.quantity + (existing.quantity if existing else 0)
        _ensure_can_add(session, dish, new_quantity, cart, ctx)
        if existing is not None:
            existing.quantity = new_quantity
            return
        if len(cart.items) >= MAX_CART_LINES:
            raise CartRuleError(
                Problem("cart_too_large", f"A cart holds at most {MAX_CART_LINES} dishes.", 422)
            )
        _add_line(cart, dish, body.quantity, ctx.user)

    return operation


def _update_op(item_id: int, body: UpdateCartItemIn) -> Operation:
    def operation(session: Session, cart: Cart, ctx: CartContext) -> None:
        item = _find_item(cart, item_id)
        if body.dish_id is not None:
            _replace(session, cart, ctx, item, body.dish_id, body.quantity or item.quantity)
        elif body.delta is not None:
            new_quantity = item.quantity + body.delta
            if new_quantity < 0:
                raise CartRuleError(_quantity_problem(new_quantity))  # type: ignore[arg-type]
            _set_quantity(session, cart, ctx, item, new_quantity)
        else:
            _set_quantity(session, cart, ctx, item, body.quantity)  # type: ignore[arg-type]

    return operation


def _remove_op(item_id: int) -> Operation:
    def operation(session: Session, cart: Cart, _ctx: CartContext) -> None:
        _remove_line(session, cart, _find_item(cart, item_id))

    return operation


def _set_authorization(cart: Cart, amount_paise: int | None, now: datetime, ttl: int) -> None:
    if amount_paise is None:
        cart.budget_authorized_paise = None
        cart.budget_authorized_at = None
        cart.budget_authorization_expires_at = None
        return
    cart.budget_authorized_paise = amount_paise
    cart.budget_authorized_at = now
    cart.budget_authorization_expires_at = now + timedelta(seconds=ttl)


def _clear_op(session: Session, cart: Cart, ctx: CartContext) -> None:
    for item in list(cart.items):
        cart.items.remove(item)
    session.flush()  # lines first, then the cart row (composite FK, D-022)
    cart.restaurant_id = None
    # Starting over ends an authorization given for the previous contents.
    _set_authorization(cart, None, ctx.now, 0)


def _authorize_op(amount_paise: int | None) -> Operation:
    def operation(_session: Session, cart: Cart, ctx: CartContext) -> None:
        _set_authorization(
            cart, amount_paise, ctx.now, ctx.settings.budget_authorization_ttl_seconds
        )

    return operation


# --- public functions (REST routes and, later, the MCP tools) ------------------


def get_cart(session: Session, user: User, settings: Settings, now: datetime) -> CartOut:
    """The user's active cart, created (empty) if there is none yet."""

    def attempt() -> Cart:
        cart = session.scalars(_active_cart_query(user.id)).one_or_none()
        if cart is None:
            begin_change(session)
            cart = Cart(user_id=user.id, status=CartStatus.ACTIVE)
            session.add(cart)
            session.commit()  # a racing request may win: IntegrityError -> retry
        return cart

    cart = _with_retries(session, user, attempt)
    return cart_out(session, cart, _context(user, settings, now, cart))


def add_item(
    session: Session,
    user: User,
    body: AddCartItemIn,
    settings: Settings,
    now: datetime,
    idempotency_key: str | None = None,
) -> CartMutation:
    request = idempotency_service.build_request(
        idempotency_key, "cart.add_item", None, body.model_dump(mode="json")
    )
    return _write(session, user, settings, now, _add_op(body), request)


def update_item(
    session: Session,
    user: User,
    item_id: int,
    body: UpdateCartItemIn,
    settings: Settings,
    now: datetime,
    idempotency_key: str | None = None,
) -> CartMutation:
    request = idempotency_service.build_request(
        idempotency_key,
        "cart.update_item",
        item_id,
        body.model_dump(mode="json", exclude_none=True),
    )
    return _write(session, user, settings, now, _update_op(item_id, body), request)


def remove_item(
    session: Session,
    user: User,
    item_id: int,
    settings: Settings,
    now: datetime,
    idempotency_key: str | None = None,
) -> CartMutation:
    request = idempotency_service.build_request(idempotency_key, "cart.remove_item", item_id, {})
    return _write(session, user, settings, now, _remove_op(item_id), request)


def clear_cart(
    session: Session,
    user: User,
    settings: Settings,
    now: datetime,
    idempotency_key: str | None = None,
) -> CartMutation:
    request = idempotency_service.build_request(idempotency_key, "cart.clear", None, {})
    return _write(session, user, settings, now, _clear_op, request)


def authorize_budget(
    session: Session,
    user: User,
    body: BudgetAuthorizationIn,
    settings: Settings,
    now: datetime,
    idempotency_key: str | None = None,
) -> CartMutation:
    """Explicitly allow THIS cart a payable total up to ``body.max_total`` (D-053).

    The only way to go above the default budget without editing the profile.
    It counts as a cart change (version +1, open confirmations invalidated),
    so a preview made under the old budget can never be used.
    """
    request = idempotency_service.build_request(
        idempotency_key, "cart.authorize_budget", None, body.model_dump(mode="json")
    )
    amount = decimal_rupees_to_paise(body.max_total)
    return _write(session, user, settings, now, _authorize_op(amount), request)


def revoke_budget_authorization(
    session: Session,
    user: User,
    settings: Settings,
    now: datetime,
    idempotency_key: str | None = None,
) -> CartMutation:
    """Go back to the profile's default budget for this cart."""
    request = idempotency_service.build_request(
        idempotency_key, "cart.revoke_budget_authorization", None, {}
    )
    return _write(session, user, settings, now, _authorize_op(None), request)


# --- shared with the order service (app/services/order_service.py) ------------

lock_active_cart = _lock_active_cart
load_dishes = _load_dishes
with_retries = _with_retries
invalidate_confirmations = _invalidate_confirmations
