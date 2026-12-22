"""Custom column types."""

from datetime import UTC, datetime

from sqlalchemy import DateTime
from sqlalchemy.engine import Dialect
from sqlalchemy.types import TypeDecorator


class UTCDateTime(TypeDecorator[datetime]):
    """A datetime column that is always stored and returned in UTC.

    Why it exists: PostgreSQL keeps time zones, but SQLite does not. Without
    this type, SQLite would hand back "naive" datetimes with no time zone, and
    comparing those with timezone-aware ones raises errors or gives wrong
    answers (for example when checking whether a confirmation ID expired).

    Rules:
    - writing a naive datetime is refused, because it is ambiguous;
    - every value is converted to UTC before storing;
    - every value read back is a timezone-aware UTC datetime.
    """

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("Naive datetimes are not allowed; use app.utils.time.utc_now()")
        value = value.astimezone(UTC)
        if dialect.name == "sqlite":
            return value.replace(tzinfo=None)
        return value

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)
