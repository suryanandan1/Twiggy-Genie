"""Order endpoints. Login required; every rule lives in app/services/order_service.py.

The workflow: preview (get a confirmation id) -> [above ₹2,000: confirm the
amount] -> place. Then track, list and cancel. Orders are addressed by their
reference (e.g. ``TG-7KQ29XMB``), looked up only among the caller's own
orders: another user's reference is "not found".
"""

from typing import Annotated

from fastapi import APIRouter, Path, Query, Response

from app.api.deps import AppSettings, CurrentUser, DbSession, Now
from app.api.routes.cart import IdempotencyKey
from app.schemas.errors import ErrorResponse
from app.schemas.order import (
    CancelOrderIn,
    ConfirmationOut,
    ConfirmHighValueIn,
    OrderListOut,
    OrderOut,
    OrderPreviewOut,
    PlaceOrderIn,
    PreviewOrderIn,
)
from app.services import order_service

router = APIRouter(prefix="/api/orders", tags=["orders"])

# Generous bounds; the service then accepts only the exact TG-XXXXXXXX format.
OrderReference = Annotated[str, Path(min_length=1, max_length=20)]

_ERRORS = {
    401: {"model": ErrorResponse, "description": "Missing or invalid token"},
    404: {"model": ErrorResponse, "description": "Unknown confirmation id or order"},
    409: {
        "model": ErrorResponse,
        "description": "Confirmation used, invalidated or expired; second confirmation "
        "missing; cart, address, profile, menu or prices changed; restaurant closed; "
        "order not cancellable; concurrent request (retry)",
    },
    422: {
        "model": ErrorResponse,
        "description": "Empty cart, diet, allergen, city, budget or request-limit rule, "
        "or invalid input",
    },
}


def _replayed(response: Response, replayed: bool) -> None:
    if replayed:
        response.headers["Idempotency-Replayed"] = "true"


@router.post("/preview", status_code=201, responses=_ERRORS)
def preview_order(
    user: CurrentUser,
    db: DbSession,
    settings: AppSettings,
    now: Now,
    body: PreviewOrderIn | None = None,
) -> OrderPreviewOut:
    """Check the whole cart now and issue a confirmation id for exactly this order.

    The body is optional: ``{"max_total": 300}`` adds a limit for this order only.
    """
    preview_body = body if body is not None else PreviewOrderIn()  # no body: no extra limit
    return order_service.preview_order(db, user, preview_body, settings, now)


@router.post("/confirm-high-value", responses=_ERRORS)
def confirm_high_value(
    body: ConfirmHighValueIn, user: CurrentUser, db: DbSession, settings: AppSettings, now: Now
) -> ConfirmationOut:
    """The second confirmation of an order above ₹2,000: repeat the exact total."""
    return order_service.confirm_high_value(db, user, body, settings, now)


@router.post("", status_code=201, responses=_ERRORS)
def place_order(
    body: PlaceOrderIn,
    response: Response,
    user: CurrentUser,
    db: DbSession,
    settings: AppSettings,
    now: Now,
    idempotency_key: IdempotencyKey = None,
) -> OrderOut:
    """Place the previewed order. Simulated: no payment is taken, no food is bought."""
    result = order_service.place_order(db, user, body, settings, now, idempotency_key)
    _replayed(response, result.replayed)
    return result.order


@router.get("", responses={401: _ERRORS[401]})
def list_orders(
    user: CurrentUser,
    db: DbSession,
    now: Now,
    limit: Annotated[int, Query(ge=1, le=order_service.MAX_ORDERS_PAGE)] = 20,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
) -> OrderListOut:
    """Your orders, newest first."""
    return order_service.list_orders(db, user, now, limit, offset)


@router.get("/{reference}", responses={401: _ERRORS[401], 404: _ERRORS[404]})
def track_order(reference: OrderReference, user: CurrentUser, db: DbSession, now: Now) -> OrderOut:
    """One of your orders, with its status brought up to date and its full timeline."""
    return order_service.get_order(db, user, reference, now)


@router.post("/{reference}/cancel", responses=_ERRORS)
def cancel_order(
    reference: OrderReference,
    response: Response,
    user: CurrentUser,
    db: DbSession,
    settings: AppSettings,
    now: Now,
    idempotency_key: IdempotencyKey = None,
    body: CancelOrderIn | None = None,
) -> OrderOut:
    """Cancel while the order is placed or accepted (before the kitchen starts)."""
    result = order_service.cancel_order(
        db, user, reference, body or CancelOrderIn(), settings, now, idempotency_key
    )
    _replayed(response, result.replayed)
    return result.order
