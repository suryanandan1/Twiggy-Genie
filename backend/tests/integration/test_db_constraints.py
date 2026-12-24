"""The database itself refuses invalid data.

Every test here bypasses the (future) service layer and writes rows
directly, then checks that the DATABASE says no, and that it says no for
the expected reason: each refusal names the constraint that must fire.
Business rules in services are the first line of defence; these
constraints are the last one, so a bug or a raw SQL statement still cannot
store an impossible cart or order.

Error messages differ between the databases. A CHECK error names the
constraint on both. For UNIQUE, SQLite names the columns while PostgreSQL
names the constraint, and a SQLite FOREIGN KEY error names nothing, so
those patterns accept either form. PostgreSQL (CI) is the stricter run.
"""

from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import insert, literal_column
from sqlalchemy.exc import StatementError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.domain.money import HIGH_VALUE_THRESHOLD_PAISE
from app.models import (
    Cart,
    Conversation,
    ConversationMessage,
    Dish,
    DishAllergen,
    OrderItem,
    Restaurant,
    User,
    UserProfile,
)
from app.models.enums import (
    AccountType,
    AllergenStatus,
    CartStatus,
    ConfirmationStage,
    MessageRole,
    OrderStatus,
)
from app.models.user import MAX_DEFAULT_BUDGET_PAISE
from app.utils.time import utc_now
from tests.db_checks import foreign_key, raw_update, refused, unique
from tests.db_factory import (
    add_address,
    add_cart,
    add_cart_item,
    add_catalog,
    add_confirmation,
    add_dish,
    add_order,
    add_profile,
    add_restaurant,
    add_user,
    digest,
)

# --- carts ------------------------------------------------------------------


def test_only_one_active_cart_per_user(db_session: Session) -> None:
    add_catalog(db_session)
    user = add_user(db_session)
    first = add_cart(db_session, user)
    refused(
        db_session,
        lambda: add_cart(db_session, user),
        unique("uq_carts_one_active_per_user", "carts.user_id"),
    )

    # Once the first cart is no longer active, a new active cart is fine.
    first.status = CartStatus.ABANDONED
    db_session.flush()
    add_cart(db_session, user)
    # And another user has their own active cart.
    add_cart(db_session, add_user(db_session))


@pytest.mark.parametrize("quantity", [0, -1, 51, 1000])
def test_cart_item_quantity_must_be_1_to_50(db_session: Session, quantity: int) -> None:
    _, _, dish, _, _ = add_catalog(db_session)
    cart = add_cart(db_session, add_user(db_session))
    refused(
        db_session,
        lambda: add_cart_item(db_session, cart, dish, quantity=quantity),
        "ck_cart_items_quantity_range",
    )


def test_cart_item_quantity_limits_are_inclusive(db_session: Session) -> None:
    _, _, d1, d2, _ = add_catalog(db_session)
    cart = add_cart(db_session, add_user(db_session))
    add_cart_item(db_session, cart, d1, quantity=1)
    add_cart_item(db_session, cart, d2, quantity=50)


def test_same_dish_cannot_appear_twice_in_one_cart(db_session: Session) -> None:
    _, _, dish, _, _ = add_catalog(db_session)
    cart = add_cart(db_session, add_user(db_session))
    add_cart_item(db_session, cart, dish, quantity=2)
    refused(
        db_session,
        lambda: add_cart_item(db_session, cart, dish, quantity=1),
        unique("uq_cart_items_cart_id_dish_id", "cart_items.cart_id, cart_items.dish_id"),
    )


def test_cart_cannot_mix_restaurants(db_session: Session) -> None:
    _, _, _, _, delhi_dish = add_catalog(db_session)
    cart = add_cart(db_session, add_user(db_session), restaurant_id="R001")
    # Honest restaurant id: the item's restaurant is not the cart's restaurant.
    refused(
        db_session,
        lambda: add_cart_item(db_session, cart, delhi_dish),
        foreign_key("fk_cart_items_cart_id_restaurant_id_carts"),
    )
    # Lying restaurant id: the dish does not belong to that restaurant.
    refused(
        db_session,
        lambda: add_cart_item(db_session, cart, delhi_dish, restaurant_id="R001"),
        foreign_key("fk_cart_items_dish_id_restaurant_id_dishes"),
    )


def test_cart_without_a_restaurant_cannot_hold_items(db_session: Session) -> None:
    _, _, dish, _, _ = add_catalog(db_session)
    cart = add_cart(db_session, add_user(db_session), restaurant_id=None)
    refused(
        db_session,
        lambda: add_cart_item(db_session, cart, dish),
        foreign_key("fk_cart_items_cart_id_restaurant_id_carts"),
    )


def test_cart_cannot_switch_restaurant_while_it_has_items(db_session: Session) -> None:
    _, _, dish, _, _ = add_catalog(db_session)
    cart = add_cart(db_session, add_user(db_session))
    add_cart_item(db_session, cart, dish)

    def switch() -> None:
        cart.restaurant_id = "R002"

    refused(db_session, switch, foreign_key("fk_cart_items_cart_id_restaurant_id_carts"))


def test_cart_version_increases_and_detects_concurrent_changes(db_session: Session) -> None:
    add_catalog(db_session)
    cart = add_cart(db_session, add_user(db_session))
    assert cart.version == 1
    cart.restaurant_id = "R002"
    db_session.flush()
    assert cart.version == 2

    # Another request changes the cart behind this session's back...
    raw_update(db_session, Cart, cart.id, version="3")
    # ...so this session's UPDATE ... WHERE version = 2 matches no row.
    cart.restaurant_id = "R001"
    with pytest.raises(StaleDataError), db_session.begin_nested():
        db_session.flush()


def test_checked_out_cart_needs_a_timestamp(db_session: Session) -> None:
    add_catalog(db_session)
    cart = add_cart(db_session, add_user(db_session))
    refused(
        db_session,
        lambda: raw_update(db_session, Cart, cart.id, status="'checked_out'"),
        "ck_carts_checked_out_has_timestamp",
    )


# --- enums and allergens: VARCHAR + CHECK -------------------------------------


@pytest.mark.parametrize(
    ("model", "column", "bad_value", "constraint"),
    [
        (Cart, "status", "'deleted'", "ck_carts_status"),
        (UserProfile, "diet", "'vegan'", "ck_user_profiles_diet"),
        (UserProfile, "city", "'Gurugram'", "ck_user_profiles_city"),
        (Dish, "veg_type", "'fish'", "ck_dishes_veg_type"),
        (Restaurant, "city", "'London'", "ck_restaurants_city"),
    ],
)
def test_unknown_enum_values_are_refused_by_the_database(
    db_session: Session, model: type, column: str, bad_value: str, constraint: str
) -> None:
    add_catalog(db_session)
    user = add_user(db_session)
    profile = add_profile(db_session, user)
    cart = add_cart(db_session, user)
    row_id = {Cart: cart.id, UserProfile: profile.user_id, Dish: "D0001", Restaurant: "R001"}
    refused(
        db_session,
        lambda: raw_update(db_session, model, row_id[model], **{column: bad_value}),
        constraint,
    )


def test_unknown_allergen_is_refused(db_session: Session) -> None:
    add_catalog(db_session)
    statement = insert(DishAllergen.__table__).values(
        dish_id="D0002", allergen=literal_column("'fish'")
    )
    refused(db_session, lambda: db_session.execute(statement), "ck_dish_allergens_allergen")


def test_orm_refuses_unknown_enum_strings_before_sql(db_session: Session) -> None:
    user = add_user(db_session)
    with pytest.raises(StatementError, match="vegan"), db_session.begin_nested():
        add_profile(db_session, user, diet="vegan")


# --- users, profiles, addresses ----------------------------------------------


def test_registered_user_needs_email_and_password(db_session: Session) -> None:
    why = "ck_users_registered_user_has_credentials"
    refused(db_session, lambda: add_user(db_session, email=None, password_hash=None), why)
    refused(db_session, lambda: db_session.add(User(email="a@example.com")), why)


def test_eval_user_needs_no_credentials(db_session: Session) -> None:
    user = User(account_type=AccountType.EVAL)
    db_session.add(user)
    db_session.flush()
    assert user.email is None


def test_email_is_unique_and_lowercase(db_session: Session) -> None:
    add_user(db_session, email="asha@example.com")
    refused(
        db_session,
        lambda: add_user(db_session, email="asha@example.com"),
        unique("uq_users_email", "users.email"),
    )
    refused(
        db_session,
        lambda: add_user(db_session, email="Asha@Example.com"),
        "ck_users_email_is_lowercase",
    )


@pytest.mark.parametrize("budget", [0, -100, MAX_DEFAULT_BUDGET_PAISE + 1])
def test_default_budget_must_be_positive_and_bounded(db_session: Session, budget: int) -> None:
    user = add_user(db_session)
    refused(
        db_session,
        lambda: add_profile(db_session, user, default_budget_paise=budget),
        "ck_user_profiles_default_budget_range",
    )


def test_one_default_address_per_user(db_session: Session) -> None:
    user = add_user(db_session)
    add_address(db_session, user, is_default=True)
    add_address(db_session, user, is_default=False, label="Office")
    refused(
        db_session,
        lambda: add_address(db_session, user, is_default=True),
        unique("uq_delivery_addresses_one_default_per_user", "delivery_addresses.user_id"),
    )
    add_address(db_session, add_user(db_session), is_default=True)  # another user: fine


@pytest.mark.parametrize(
    ("overrides", "constraint"),
    [
        ({"lat": 91.0}, "ck_delivery_addresses_lat_range"),
        ({"lng": -181.0}, "ck_delivery_addresses_lng_range"),
        ({"pincode": "123"}, "ck_delivery_addresses_pincode_length"),
        ({"line1": ""}, "ck_delivery_addresses_line1_not_empty"),
    ],
)
def test_address_values_are_checked(
    db_session: Session, overrides: dict[str, Any], constraint: str
) -> None:
    user = add_user(db_session)
    refused(db_session, lambda: add_address(db_session, user, **overrides), constraint)


# --- catalogue ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("overrides", "constraint"),
    [
        ({"price_paise": 0}, "ck_dishes_price_positive"),
        ({"price_paise": -500}, "ck_dishes_price_positive"),
        ({"spice_level": 6}, "ck_dishes_spice_level_range"),
        ({"prep_minutes": 0}, "ck_dishes_prep_minutes_range"),
        ({"rating": 5.1}, "ck_dishes_rating_range"),
        ({"jain_friendly": True, "veg_type": "nonveg"}, "ck_dishes_jain_requires_veg"),
        ({"jain_friendly": True, "veg_type": "egg"}, "ck_dishes_jain_requires_veg"),
    ],
)
def test_dish_values_are_checked(
    db_session: Session, overrides: dict[str, Any], constraint: str
) -> None:
    add_restaurant(db_session)
    refused(db_session, lambda: add_dish(db_session, "D0009", **overrides), constraint)


@pytest.mark.parametrize(
    ("overrides", "constraint"),
    [
        ({"rating": -0.1}, "ck_restaurants_rating_range"),
        ({"price_band": 5}, "ck_restaurants_price_band_range"),
        ({"lat": 100.0}, "ck_restaurants_lat_range"),
        ({"opens_at": utc_now().time().replace(microsecond=0)}, "opening_hours_complete"),
    ],
)
def test_restaurant_values_are_checked(
    db_session: Session, overrides: dict[str, Any], constraint: str
) -> None:
    refused(db_session, lambda: add_restaurant(db_session, "R009", **overrides), constraint)


def test_official_ids_are_unique_primary_keys(db_session: Session) -> None:
    add_catalog(db_session)
    db_session.expunge_all()  # fresh objects with existing ids, as a buggy import would make
    refused(
        db_session,
        lambda: add_restaurant(db_session, "R001"),
        unique("pk_restaurants", "restaurants.id"),
    )
    refused(db_session, lambda: add_dish(db_session, "D0001"), unique("pk_dishes", "dishes.id"))


# --- confirmations ------------------------------------------------------------


def test_high_value_stage_must_match_the_total(db_session: Session) -> None:
    add_catalog(db_session)
    user = add_user(db_session)
    cart = add_cart(db_session, user)
    above = HIGH_VALUE_THRESHOLD_PAISE + 1
    why = "ck_order_confirmations_high_value_stage_matches_total"
    refused(
        db_session,
        lambda: add_confirmation(db_session, user, cart, above, stage=ConfirmationStage.STANDARD),
        why,
    )
    refused(
        db_session,
        lambda: add_confirmation(
            db_session,
            user,
            cart,
            HIGH_VALUE_THRESHOLD_PAISE,  # exactly ₹2,000 is a standard order
            stage=ConfirmationStage.HIGH_VALUE_PENDING,
        ),
        why,
    )
    add_confirmation(db_session, user, cart, above)  # high_value_pending: fine
    add_confirmation(db_session, user, cart, HIGH_VALUE_THRESHOLD_PAISE)  # standard: fine


def test_high_value_confirmed_stage_needs_a_timestamp(db_session: Session) -> None:
    add_catalog(db_session)
    user = add_user(db_session)
    cart = add_cart(db_session, user)
    total = HIGH_VALUE_THRESHOLD_PAISE + 500
    refused(
        db_session,
        lambda: add_confirmation(
            db_session, user, cart, total, stage=ConfirmationStage.HIGH_VALUE_CONFIRMED
        ),
        "ck_order_confirmations_high_value_confirmed_has_timestamp",
    )
    # One clock reading for every timestamp of the row (D-050): since Phase 6B
    # a CHECK requires high_value_confirmed_at >= created_at, and a value read
    # before the row is flushed is earlier than a defaulted created_at on a
    # microsecond clock (Linux), though usually equal on Windows.
    now = utc_now()
    add_confirmation(
        db_session,
        user,
        cart,
        total,
        stage=ConfirmationStage.HIGH_VALUE_CONFIRMED,
        high_value_confirmed_at=now,
        created_at=now,
        updated_at=now,
    )


@pytest.mark.parametrize(
    ("overrides", "constraint"),
    [
        ({"token_digest": "not-a-digest"}, "ck_order_confirmations_token_digest_length"),
        ({"cart_fingerprint": "short"}, "ck_order_confirmations_cart_fingerprint_length"),
        ({"cart_version": 0}, "ck_order_confirmations_cart_version_positive"),
        (
            {"expires_at": utc_now() - timedelta(minutes=1)},
            "ck_order_confirmations_expires_after_creation",
        ),
    ],
)
def test_confirmation_values_are_checked(
    db_session: Session, overrides: dict[str, Any], constraint: str
) -> None:
    add_catalog(db_session)
    user = add_user(db_session)
    cart = add_cart(db_session, user)
    refused(db_session, lambda: add_confirmation(db_session, user, cart, **overrides), constraint)


def test_confirmation_token_digest_is_unique(db_session: Session) -> None:
    add_catalog(db_session)
    user = add_user(db_session)
    cart = add_cart(db_session, user)
    token = digest("same token")
    add_confirmation(db_session, user, cart, token_digest=token)
    refused(
        db_session,
        lambda: add_confirmation(db_session, user, cart, token_digest=token),
        unique("uq_order_confirmations_token_digest", "order_confirmations.token_digest"),
    )


# --- orders -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("overrides", "constraint"),
    [
        ({"total_paise": 1}, "ck_orders_total_is_sum_of_parts"),
        ({"is_high_value": True}, "ck_orders_high_value_flag_matches_total"),
        ({"taxes_paise": -1}, "ck_orders_taxes_not_negative"),
        ({"delivery_fee_paise": -1}, "ck_orders_delivery_fee_not_negative"),
        ({"reference": "TG1"}, "ck_orders_reference_length"),
        ({"distance_km": -1.0}, "ck_orders_distance_not_negative"),
        ({"delivery_lat": -95.0}, "ck_orders_delivery_lat_range"),
        ({"cancellation_reason": "changed my mind"}, "ck_orders_reason_only_when_cancelled"),
        ({"status": OrderStatus.DELIVERED}, "ck_orders_delivered_has_timestamp"),
        ({"status": OrderStatus.CANCELLED}, "ck_orders_cancelled_has_timestamp"),
    ],
)
def test_order_values_are_checked(
    db_session: Session, overrides: dict[str, Any], constraint: str
) -> None:
    _, _, dish, _, _ = add_catalog(db_session)
    user = add_user(db_session)
    refused(db_session, lambda: add_order(db_session, user, [(dish, 2)], **overrides), constraint)


def test_eta_cannot_be_before_placement(db_session: Session) -> None:
    _, _, dish, _, _ = add_catalog(db_session)
    user = add_user(db_session)
    now = utc_now()
    refused(
        db_session,
        lambda: add_order(
            db_session,
            user,
            [(dish, 1)],
            placed_at=now,
            estimated_delivery_at=now - timedelta(minutes=1),
        ),
        "ck_orders_eta_after_placement",
    )


def test_order_reference_cart_and_confirmation_are_unique(db_session: Session) -> None:
    _, _, dish, _, _ = add_catalog(db_session)
    user = add_user(db_session)
    first = add_order(db_session, user, [(dish, 1)])
    first_cart = db_session.get(Cart, first.cart_id)
    refused(
        db_session,
        lambda: add_order(db_session, user, [(dish, 1)], reference=first.reference),
        unique("uq_orders_reference", "orders.reference"),
    )
    # One cart can produce at most one order (no double checkout)...
    refused(
        db_session,
        lambda: add_order(db_session, user, [(dish, 1)], cart=first_cart),
        unique("uq_orders_cart_id", "orders.cart_id"),
    )
    # ...and one confirmation can be used for at most one order (no replay).
    refused(
        db_session,
        lambda: add_order(db_session, user, [(dish, 1)], confirmation=first.confirmation),
        unique("uq_orders_confirmation_id", "orders.confirmation_id"),
    )


def test_order_item_line_total_must_equal_price_times_quantity(db_session: Session) -> None:
    _, _, dish, _, _ = add_catalog(db_session)
    order = add_order(db_session, add_user(db_session), [(dish, 1)])
    refused(
        db_session,
        lambda: db_session.add(
            OrderItem(
                order_id=order.id,
                line_number=2,
                dish_id="D0002",
                dish_name="Test",
                unit_price_paise=12_000,
                quantity=2,
                line_total_paise=20_000,  # should be 24,000
                allergen_status=AllergenStatus.DECLARED,
                allergens=[],
            )
        ),
        "ck_order_items_line_total_is_price_x_qty",
    )


def test_high_value_order_is_flagged(db_session: Session) -> None:
    _, _, dish, _, _ = add_catalog(db_session)  # ₹250 each
    order = add_order(db_session, add_user(db_session), [(dish, 9)])  # ₹2,250 + ₹30 fee
    assert order.total_paise == 228_000
    assert order.is_high_value is True


def test_timestamps_come_back_as_aware_utc(db_session: Session) -> None:
    _, _, dish, _, _ = add_catalog(db_session)
    order = add_order(db_session, add_user(db_session), [(dish, 1)])
    db_session.expire(order)
    for value in (order.placed_at, order.estimated_delivery_at, order.created_at):
        assert value.utcoffset() == timedelta(0)


# --- conversations ------------------------------------------------------------


def test_conversation_message_rules(db_session: Session) -> None:
    conversation = Conversation(user_id=add_user(db_session).id)
    db_session.add(conversation)
    db_session.flush()

    def message(sequence: int, role: MessageRole, **extra: Any) -> None:
        db_session.add(
            ConversationMessage(
                conversation_id=conversation.id, sequence=sequence, role=role, **extra
            )
        )

    message(1, MessageRole.USER, content="hi")
    db_session.flush()
    refused(
        db_session,
        lambda: message(2, MessageRole.TOOL, content="{}"),
        "ck_conversation_messages_tool_message_has_name",
    )
    refused(
        db_session,
        lambda: message(1, MessageRole.ASSISTANT, content="dup"),
        unique(
            "uq_conversation_messages_conversation_id_sequence",
            "conversation_messages.conversation_id, conversation_messages.sequence",
        ),
    )
    refused(
        db_session,
        lambda: message(0, MessageRole.USER),
        "ck_conversation_messages_sequence_positive",
    )
    refused(
        db_session,
        lambda: message(3, MessageRole.ASSISTANT, input_tokens=-1),
        "ck_conversation_messages_usage_not_negative",
    )
    message(2, MessageRole.TOOL, tool_name="search_restaurants", tool_payload={"ok": True})
    db_session.flush()
