"""Relationships between the tables, and what happens when rows are deleted.

Deletion policy (ARCHITECTURE.md, "Deletion policies"):

- A user WITHOUT orders can be deleted; their profile, allergens, addresses,
  carts, cart items, confirmations and conversations go with them (CASCADE).
- A user WITH orders cannot be deleted (RESTRICT): orders are permanent.
- Catalogue rows that anything refers to cannot be deleted (RESTRICT).
- A group-order contributor who is deleted leaves their cart items behind
  with ``added_by_user_id`` set to NULL.
"""

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import (
    Base,
    Cart,
    CartItem,
    Conversation,
    ConversationMessage,
    DeliveryAddress,
    Dish,
    DishAllergen,
    OrderConfirmation,
    Restaurant,
    User,
    UserAllergen,
    UserProfile,
)
from app.models.enums import Allergen, AllergenStatus, Diet, MessageRole
from tests.db_checks import foreign_key, refused
from tests.db_factory import (
    add_address,
    add_cart,
    add_cart_item,
    add_catalog,
    add_confirmation,
    add_dish,
    add_order,
    add_profile,
    add_user,
)


def _count(session: Session, model: type[Base]) -> int:
    return session.scalar(select(func.count()).select_from(model)) or 0


def _user_with_everything(session: Session) -> User:
    """A user who has every kind of user-owned row, but no order."""
    _, _, d1, d2, _ = add_catalog(session)
    user = add_user(session)
    profile = add_profile(session, user, diet=Diet.VEG, default_budget_paise=50_000)
    profile.allergen_rows = [UserAllergen(allergen=Allergen.PEANUT)]
    add_address(session, user, is_default=True)
    cart = add_cart(session, user)
    add_cart_item(session, cart, d1, quantity=2)
    add_cart_item(session, cart, d2, quantity=1)
    add_confirmation(session, user, cart)
    conversation = Conversation(user_id=user.id, title="Dinner")
    conversation.messages = [ConversationMessage(sequence=1, role=MessageRole.USER, content="hi")]
    session.add(conversation)
    session.flush()
    session.expire_all()
    return user


def test_relationships_load_in_both_directions(db_session: Session) -> None:
    user = _user_with_everything(db_session)

    assert user.profile is not None
    assert user.profile.diet is Diet.VEG
    assert user.profile.allergens == {Allergen.PEANUT}
    assert [a.is_default for a in user.addresses] == [True]
    [cart] = user.carts
    assert cart.user is user
    assert cart.restaurant is not None
    assert cart.restaurant.id == "R001"
    assert [(i.dish.id, i.quantity) for i in cart.items] == [("D0001", 2), ("D0002", 1)]
    assert [c.cart_id for c in user.confirmations] == [cart.id]
    [conversation] = user.conversations
    assert [m.content for m in conversation.messages] == ["hi"]

    restaurant = db_session.get(Restaurant, "R001")
    assert restaurant is not None
    assert sorted(d.id for d in restaurant.dishes) == ["D0001", "D0002"]


def test_dish_allergens_declared_empty_and_unknown(db_session: Session) -> None:
    _, _, d1, d2, _ = add_catalog(db_session)
    unknown = add_dish(db_session, "D0009", allergen_status=AllergenStatus.UNKNOWN)
    db_session.expire_all()
    assert d1.allergens == {Allergen.DAIRY}
    assert d2.allergens == set()  # declared: contains none of the 7 allergens
    assert unknown.allergens is None  # unknown: never "safe" (policy P08)


def test_order_relationships_keep_line_and_event_order(db_session: Session) -> None:
    _, _, d1, d2, _ = add_catalog(db_session)
    user = add_user(db_session)
    order = add_order(db_session, user, [(d2, 3), (d1, 1)])
    db_session.expire_all()

    assert [(i.line_number, i.dish_id) for i in order.items] == [(1, "D0002"), (2, "D0001")]
    assert [o.id for o in user.orders] == [order.id]
    assert order.confirmation.order is order
    assert order.confirmation.consumed_at is not None
    assert len(order.events) == 1


def test_deleting_a_user_without_orders_removes_all_their_rows(db_session: Session) -> None:
    user = _user_with_everything(db_session)
    owned = (
        UserProfile,
        UserAllergen,
        DeliveryAddress,
        Cart,
        CartItem,
        OrderConfirmation,
        Conversation,
        ConversationMessage,
    )
    assert all(_count(db_session, model) > 0 for model in owned)
    catalogue_before = (_count(db_session, Restaurant), _count(db_session, Dish))

    db_session.delete(user)
    db_session.flush()

    assert {model.__name__: _count(db_session, model) for model in owned} == dict.fromkeys(
        (model.__name__ for model in owned), 0
    )
    assert (_count(db_session, Restaurant), _count(db_session, Dish)) == catalogue_before


def test_cascade_also_happens_in_the_database_without_the_orm(db_session: Session) -> None:
    """The same deletion with raw SQL: ON DELETE CASCADE does the work."""
    user = _user_with_everything(db_session)
    db_session.execute(delete(User.__table__).where(User.__table__.c.id == user.id))
    db_session.expire_all()
    assert _count(db_session, CartItem) == 0
    assert _count(db_session, ConversationMessage) == 0
    assert _count(db_session, UserAllergen) == 0


def test_a_user_with_orders_cannot_be_deleted(db_session: Session) -> None:
    _, _, dish, _, _ = add_catalog(db_session)
    user = add_user(db_session)
    add_order(db_session, user, [(dish, 1)])
    db_session.expire_all()

    def delete_user() -> None:
        db_session.execute(delete(User.__table__).where(User.__table__.c.id == user.id))

    refused(db_session, delete_user, foreign_key("fk_orders_"))
    assert db_session.get(User, user.id) is not None


def test_catalogue_rows_in_use_cannot_be_deleted(db_session: Session) -> None:
    _, _, dish, _, _ = add_catalog(db_session)
    cart = add_cart(db_session, add_user(db_session))
    add_cart_item(db_session, cart, dish)
    restaurants, dishes = Restaurant.__table__, Dish.__table__
    refused(
        db_session,
        lambda: db_session.execute(delete(restaurants).where(restaurants.c.id == "R001")),
        foreign_key("fk_"),
    )
    refused(
        db_session,
        lambda: db_session.execute(delete(dishes).where(dishes.c.id == "D0001")),
        foreign_key("fk_cart_items_dish_id_restaurant_id_dishes"),
    )


def test_unused_dish_deletion_takes_its_allergen_rows(db_session: Session) -> None:
    add_catalog(db_session)
    dishes = Dish.__table__
    db_session.execute(delete(dishes).where(dishes.c.id == "D0001"))
    remaining = db_session.scalars(select(DishAllergen.dish_id)).all()
    assert "D0001" not in remaining


def test_group_order_contributor_deletion_keeps_their_items(db_session: Session) -> None:
    """Extension point for group ordering: items record who added them."""
    _, _, dish, _, _ = add_catalog(db_session)
    owner, friend = add_user(db_session), add_user(db_session)
    cart = add_cart(db_session, owner)
    item = add_cart_item(db_session, cart, dish, added_by_user_id=friend.id)

    db_session.execute(delete(User.__table__).where(User.__table__.c.id == friend.id))
    db_session.expire_all()
    assert item.added_by_user_id is None
    assert item.cart_id == cart.id
