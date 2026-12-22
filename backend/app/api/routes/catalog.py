"""Catalogue endpoints: cities, cuisines, restaurants, menus and dishes.

They work with or without a login. With a login (Bearer token) the user's
saved diet, allergens, budget, city and delivery address are applied and
cannot be weakened by query parameters. Rules: app/services/catalog_service.py.
"""

from typing import Annotated

from fastapi import APIRouter, Path, Query

from app.api.deps import AppSettings, DbSession, Now, OptionalUser
from app.schemas.catalog import (
    CityList,
    CuisineList,
    CuisineParams,
    DishDetail,
    DishPage,
    DishSearchParams,
    LocationParams,
    MenuPage,
    MenuParams,
    RestaurantDetail,
    RestaurantPage,
    RestaurantSearchParams,
)
from app.schemas.errors import ErrorResponse
from app.services import catalog_service

router = APIRouter(prefix="/api", tags=["catalogue"])

# Official ids look like R001 / D0001; anything else is refused before any
# database lookup (422), an unknown well-formed id is a 404.
RestaurantId = Annotated[
    str, Path(min_length=1, max_length=10, pattern=r"^[A-Za-z0-9_-]+$", examples=["R001"])
]
DishId = Annotated[
    str, Path(min_length=1, max_length=10, pattern=r"^[A-Za-z0-9_-]+$", examples=["D0001"])
]

_ERRORS = {
    401: {"model": ErrorResponse, "description": "A token was sent but is invalid"},
    422: {"model": ErrorResponse, "description": "Invalid parameters"},
}
_NOT_FOUND = {404: {"model": ErrorResponse, "description": "Unknown id"}}


@router.get("/cities")
def list_cities(db: DbSession) -> CityList:
    """The served cities, their aliases and restaurant counts."""
    return catalog_service.list_cities(db)


@router.get("/cuisines", responses=_ERRORS)
def list_cuisines(params: Annotated[CuisineParams, Query()], db: DbSession) -> CuisineList:
    return catalog_service.list_cuisines(db, params.city)


@router.get("/restaurants", responses=_ERRORS)
def search_restaurants(
    params: Annotated[RestaurantSearchParams, Query()],
    db: DbSession,
    user: OptionalUser,
    settings: AppSettings,
    now: Now,
) -> RestaurantPage:
    """Restaurants with at least one dish matching ALL dish filters at once."""
    return catalog_service.search_restaurants(db, user, params, settings, now)


@router.get("/restaurants/{restaurant_id}", responses={**_ERRORS, **_NOT_FOUND})
def get_restaurant(
    restaurant_id: RestaurantId,
    location: Annotated[LocationParams, Query()],
    db: DbSession,
    user: OptionalUser,
    settings: AppSettings,
    now: Now,
) -> RestaurantDetail:
    return catalog_service.get_restaurant(db, user, restaurant_id, location, settings, now)


@router.get("/restaurants/{restaurant_id}/menu", responses={**_ERRORS, **_NOT_FOUND})
def get_menu(
    restaurant_id: RestaurantId,
    params: Annotated[MenuParams, Query()],
    db: DbSession,
    user: OptionalUser,
    settings: AppSettings,
    now: Now,
) -> MenuPage:
    return catalog_service.get_menu(db, user, restaurant_id, params, settings, now)


@router.get("/dishes", responses=_ERRORS)
def search_dishes(
    params: Annotated[DishSearchParams, Query()],
    db: DbSession,
    user: OptionalUser,
    settings: AppSettings,
    now: Now,
) -> DishPage:
    return catalog_service.search_dishes(db, user, params, settings, now)


@router.get("/dishes/{dish_id}", responses={**_ERRORS, **_NOT_FOUND})
def get_dish(
    dish_id: DishId,
    location: Annotated[LocationParams, Query()],
    db: DbSession,
    user: OptionalUser,
    settings: AppSettings,
    now: Now,
) -> DishDetail:
    return catalog_service.get_dish(db, user, dish_id, location, settings, now)
