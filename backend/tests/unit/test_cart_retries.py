"""The cart's retry rule: races are retried, bugs are not (no database)."""

from typing import Any

import pytest
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm.exc import StaleDataError

from app.core.errors import AppError
from app.services.cart_service import (
    MAX_WRITE_ATTEMPTS,
    CartConflictError,
    _is_retryable,
    _with_retries,
)


class _DriverError(Exception):
    def __init__(self, text: str, sqlstate: str | None = None) -> None:
        super().__init__(text)
        self.sqlstate = sqlstate


class _FakeSession:
    def __init__(self) -> None:
        self.rollbacks = 0

    def rollback(self) -> None:
        self.rollbacks += 1


class _User:
    id = "u1"


def _integrity(text: str, sqlstate: str | None = None) -> IntegrityError:
    return IntegrityError("INSERT", {}, _DriverError(text, sqlstate))


def _operational(text: str, sqlstate: str | None = None) -> OperationalError:
    return OperationalError("UPDATE", {}, _DriverError(text, sqlstate))


@pytest.mark.parametrize(
    ("error", "retry"),
    [
        (StaleDataError("version mismatch"), True),
        (_integrity("duplicate key", "23505"), True),  # PostgreSQL unique
        (_integrity("UNIQUE constraint failed: carts.user_id"), True),  # SQLite
        (_integrity("FOREIGN KEY constraint failed"), False),  # a bug
        (_integrity("check constraint", "23514"), False),
        (_operational("database is locked"), True),
        (_operational("deadlock detected", "40P01"), True),
        (_operational("could not serialize access", "40001"), True),
        (_operational("no such table: carts"), False),
    ],
)
def test_what_is_retried(error: Exception, retry: bool) -> None:
    assert _is_retryable(error) is retry


def test_a_race_is_retried_until_it_succeeds() -> None:
    session, failures = _FakeSession(), [_operational("database is locked")] * 2

    def attempt() -> str:
        if failures:
            raise failures.pop()
        return "done"

    assert _with_retries(session, _User(), attempt) == "done"  # type: ignore[arg-type]
    assert session.rollbacks == 2


def test_a_persistent_race_becomes_409() -> None:
    session, calls = _FakeSession(), []

    def attempt() -> Any:
        calls.append(1)
        raise StaleDataError("lost")

    with pytest.raises(CartConflictError) as caught:
        _with_retries(session, _User(), attempt)  # type: ignore[arg-type]
    assert (caught.value.status_code, caught.value.code) == (409, "cart_conflict")
    assert len(calls) == session.rollbacks == MAX_WRITE_ATTEMPTS


@pytest.mark.parametrize(
    "error", [AppError("refused"), _integrity("FOREIGN KEY constraint failed")]
)
def test_rule_errors_and_bugs_are_not_retried(error: Exception) -> None:
    session, calls = _FakeSession(), []

    def attempt() -> Any:
        calls.append(1)
        raise error

    with pytest.raises(type(error)):
        _with_retries(session, _User(), attempt)  # type: ignore[arg-type]
    assert len(calls) == session.rollbacks == 1
