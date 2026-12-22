"""Cart request models and idempotency fingerprints."""

import pytest
from pydantic import ValidationError

from app.schemas.cart import AddCartItemIn, UpdateCartItemIn
from app.services.idempotency_service import (
    InvalidIdempotencyKeyError,
    build_request,
)


def test_add_defaults_to_one_portion_and_normalises_the_id() -> None:
    body = AddCartItemIn(dish_id="d0001")
    assert (body.dish_id, body.quantity) == ("D0001", 1)


@pytest.mark.parametrize(
    "payload",
    [
        {"dish_id": "D0001", "quantity": 0},
        {"dish_id": "D0001", "quantity": 51},
        {"dish_id": "D0001", "quantity": -1},
        {"dish_id": "D0001", "quantity": "2"},  # strict: no strings
        {"dish_id": "D0001", "quantity": 2.5},
        {"dish_id": "D0001", "quantity": True},  # strict: no booleans
        {"dish_id": "D0001; DROP TABLE dishes"},
        {"dish_id": ""},
        {"dish_id": "D00011234567"},
        {},
        {"dish_id": "D0001", "price": 1},  # unknown fields are refused
        {"dish_id": "D0001", "budget": 5000},
        {"dish_id": "D0001", "allow_over_budget": True},
        {"dish_id": "D0001", "user_id": "x"},
    ],
)
def test_invalid_add_requests(payload: dict) -> None:
    with pytest.raises(ValidationError):
        AddCartItemIn.model_validate(payload)


@pytest.mark.parametrize(
    "payload",
    [
        {"quantity": 3},
        {"delta": 1},
        {"delta": -2},
        {"dish_id": "D0002"},
        {"dish_id": "D0002", "quantity": 2},
    ],
)
def test_valid_updates(payload: dict) -> None:
    UpdateCartItemIn.model_validate(payload)


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"delta": 0},
        {"delta": 1, "quantity": 2},
        {"delta": 1, "dish_id": "D0002"},
        {"delta": 51},
        {"delta": -51},
        {"quantity": 0},
        {"quantity": 51},
        {"quantity": None},
        {"restaurant_id": "R001"},
    ],
)
def test_invalid_updates(payload: dict) -> None:
    with pytest.raises(ValidationError):
        UpdateCartItemIn.model_validate(payload)


def test_no_key_means_no_idempotency() -> None:
    assert build_request(None, "cart.add_item", None, {"dish_id": "D0001"}) is None


def test_fingerprint_depends_on_operation_target_and_body_only() -> None:
    a = build_request("k1", "cart.add_item", None, {"dish_id": "D0001", "quantity": 1})
    b = build_request("k1", "cart.add_item", None, {"quantity": 1, "dish_id": "D0001"})
    assert a is not None and b is not None
    assert a.fingerprint == b.fingerprint  # key order does not matter
    others = [
        build_request("k1", "cart.add_item", None, {"dish_id": "D0001", "quantity": 2}),
        build_request("k1", "cart.update_item", 5, {"quantity": 1}),
        build_request("k1", "cart.update_item", 6, {"quantity": 1}),
        build_request("k1", "cart.clear", None, {}),
    ]
    fingerprints = {r.fingerprint for r in others if r} | {a.fingerprint}
    assert len(fingerprints) == 5
    assert len(a.fingerprint) == 64


@pytest.mark.parametrize("key", ["", " ", "a" * 101, "has space", 'quote"', "émoji😀", "a\nb"])
def test_invalid_keys(key: str) -> None:
    with pytest.raises(InvalidIdempotencyKeyError):
        build_request(key, "cart.clear", None, {})


@pytest.mark.parametrize(
    "key", ["a", "550e8400-e29b-41d4-a716-446655440000", "01HV6Z:retry.1_x", "a" * 100]
)
def test_valid_keys(key: str) -> None:
    assert build_request(key, "cart.clear", None, {}) is not None
