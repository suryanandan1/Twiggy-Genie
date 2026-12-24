"""Cart endpoints. Login required; every rule lives in app/services/cart_service.py.

Every successful change returns the whole updated cart (200). Send an
``Idempotency-Key`` header to make a change safe to retry: the same key
with the same request returns the stored result (``Idempotency-Replayed:
true``) instead of changing the cart again.
"""

from typing import Annotated

from fastapi import APIRouter, Header, Path, Response

from app.api.deps import AppSettings, CurrentUser, DbSession, Now
from app.schemas.cart import AddCartItemIn, BudgetAuthorizationIn, CartOut, UpdateCartItemIn
from app.schemas.errors import ErrorResponse
from app.services import cart_service
from app.services.cart_service import CartMutation

router = APIRouter(prefix="/api/cart", tags=["cart"])

IdempotencyKey = Annotated[
    str | None,
    Header(
        alias="Idempotency-Key",
        max_length=100,
        description="Optional. Reuse the same key to retry the same change safely.",
    ),
]
# Ids of lines in YOUR active cart (another user's id is simply "not found").
ItemId = Annotated[int, Path(ge=1, le=2_147_483_647)]

_WRITE_ERRORS = {
    401: {"model": ErrorResponse, "description": "Missing or invalid token"},
    404: {"model": ErrorResponse, "description": "Unknown dish or cart item"},
    409: {
        "model": ErrorResponse,
        "description": "Restaurant closed, dish unavailable, "
        "another restaurant in the cart, or a concurrent change (retry)",
    },
    422: {
        "model": ErrorResponse,
        "description": "Diet, allergen, quantity, city or budget rule, or invalid input",
    },
}


def _respond(result: CartMutation, response: Response) -> CartOut:
    if result.replayed:
        response.headers["Idempotency-Replayed"] = "true"
    return result.cart


@router.get("", responses={401: _WRITE_ERRORS[401]})
def get_cart(user: CurrentUser, db: DbSession, settings: AppSettings, now: Now) -> CartOut:
    """Your active cart (created empty if needed), re-checked now."""
    return cart_service.get_cart(db, user, settings, now)


@router.post("/items", responses=_WRITE_ERRORS)
def add_item(
    body: AddCartItemIn,
    response: Response,
    user: CurrentUser,
    db: DbSession,
    settings: AppSettings,
    now: Now,
    idempotency_key: IdempotencyKey = None,
) -> CartOut:
    """Add a dish (or more of a dish already in the cart)."""
    result = cart_service.add_item(db, user, body, settings, now, idempotency_key)
    return _respond(result, response)


@router.patch("/items/{item_id}", responses=_WRITE_ERRORS)
def update_item(
    item_id: ItemId,
    body: UpdateCartItemIn,
    response: Response,
    user: CurrentUser,
    db: DbSession,
    settings: AppSettings,
    now: Now,
    idempotency_key: IdempotencyKey = None,
) -> CartOut:
    """Set a quantity, change it by a delta, or replace the dish (atomically)."""
    result = cart_service.update_item(db, user, item_id, body, settings, now, idempotency_key)
    return _respond(result, response)


@router.delete("/items/{item_id}", responses=_WRITE_ERRORS)
def remove_item(
    item_id: ItemId,
    response: Response,
    user: CurrentUser,
    db: DbSession,
    settings: AppSettings,
    now: Now,
    idempotency_key: IdempotencyKey = None,
) -> CartOut:
    result = cart_service.remove_item(db, user, item_id, settings, now, idempotency_key)
    return _respond(result, response)


@router.delete("", responses=_WRITE_ERRORS)
def clear_cart(
    response: Response,
    user: CurrentUser,
    db: DbSession,
    settings: AppSettings,
    now: Now,
    idempotency_key: IdempotencyKey = None,
) -> CartOut:
    """Remove every item. The cart stays, empty, with a new version."""
    result = cart_service.clear_cart(db, user, settings, now, idempotency_key)
    return _respond(result, response)


@router.put("/budget-authorization", responses=_WRITE_ERRORS)
def authorize_budget(
    body: BudgetAuthorizationIn,
    response: Response,
    user: CurrentUser,
    db: DbSession,
    settings: AppSettings,
    now: Now,
    idempotency_key: IdempotencyKey = None,
) -> CartOut:
    """Explicitly allow THIS cart a payable total up to ``max_total`` rupees.

    Replaces the profile's default budget for this cart only, until it
    expires, the cart is cleared or an order is placed (D-053). Send it only
    after the user agreed to the amount: no other request ever raises the
    budget, and a large quantity is never taken as agreement.
    """
    result = cart_service.authorize_budget(db, user, body, settings, now, idempotency_key)
    return _respond(result, response)


@router.delete("/budget-authorization", responses=_WRITE_ERRORS)
def revoke_budget_authorization(
    response: Response,
    user: CurrentUser,
    db: DbSession,
    settings: AppSettings,
    now: Now,
    idempotency_key: IdempotencyKey = None,
) -> CartOut:
    """Go back to the profile's default budget for this cart."""
    result = cart_service.revoke_budget_authorization(db, user, settings, now, idempotency_key)
    return _respond(result, response)
