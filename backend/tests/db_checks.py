"""Assertions for "the database must refuse this" tests.

Error messages differ between the databases. A CHECK error names the
constraint on both. For UNIQUE, SQLite names the columns while PostgreSQL
names the constraint, and a SQLite FOREIGN KEY error names nothing, so the
patterns below accept either form. PostgreSQL (CI) is the stricter run.
"""

import re
from collections.abc import Callable
from typing import Any

import pytest
from sqlalchemy import literal_column, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session


def unique(constraint: str, *columns: str) -> str:
    """Pattern for a UNIQUE / primary-key violation on either database."""
    return "|".join(re.escape(text) for text in (constraint, *columns))


def foreign_key(constraint: str) -> str:
    """Pattern for a FOREIGN KEY violation on either database."""
    return f"{re.escape(constraint)}|FOREIGN KEY constraint failed"


def refused(session: Session, action: Callable[[], Any], why: str) -> None:
    """Assert that the database rejects what ``action`` writes, because of ``why``
    (a regex for the error message: usually the constraint's name).

    The work runs in a SAVEPOINT that is rolled back, so the session stays
    usable for the rest of the test."""
    with pytest.raises(IntegrityError, match=why), session.begin_nested():
        action()
        session.flush()


def raw_update(session: Session, model: type, row_id: Any, **sql_values: str) -> None:
    """UPDATE one row with raw SQL expressions, skipping every Python-side check."""
    table = model.__table__  # type: ignore[attr-defined]
    [key] = table.primary_key.columns
    values = {name: literal_column(sql) for name, sql in sql_values.items()}
    session.execute(update(table).where(key == row_id).values(**values))
