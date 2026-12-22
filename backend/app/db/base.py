"""The base class every database model inherits from."""

from datetime import datetime

from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.db.types import UTCDateTime
from app.utils.time import utc_now

# Predictable constraint names. Alembic needs names to drop or change
# constraints later, and SQLite cannot do that for unnamed ones.
# "column_0_N" joins ALL the columns of a multi-column constraint, so
# UNIQUE(order_id, dish_id) and UNIQUE(order_id, line_number) get different
# names instead of both becoming "uq_order_items_order_id".
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_N_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)

    # Any column annotated as Mapped[datetime] automatically uses UTCDateTime,
    # so every timestamp in the database is stored in UTC (project rule 15).
    type_annotation_map = {datetime: UTCDateTime}  # noqa: RUF012


class TimestampMixin:
    """Adds created_at / updated_at columns, set automatically in UTC."""

    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)
