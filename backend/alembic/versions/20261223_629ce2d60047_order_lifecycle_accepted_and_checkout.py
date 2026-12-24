"""order lifecycle: accepted status, checkout budget and request limits

Revision ID: 629ce2d60047
Revises: c4d7d33d632a
Create Date: 2026-12-23 04:30:00.000000+00:00

Phase 6B (orders):

- ``orders.status`` and ``order_status_events.status`` accept the new
  ``accepted`` status (placed -> accepted -> preparing -> out_for_delivery ->
  delivered; cancelled is a separate terminal state). Enums are VARCHAR +
  CHECK (D-026), so this only replaces the two named CHECKs.
- ``order_status_events``: UNIQUE (order_id, status). The lifecycle never
  repeats a status, so a transition can never be recorded twice, even by two
  requests that read the same order at the same moment (D-055).
- ``carts``: an explicit, user-given budget authorization for this cart only
  (three columns, all set or all NULL), D-053.
- ``order_confirmations``: ``max_total_paise``, a spending limit stated in
  the request (the database refuses a total above it), and
  ``section_digests``, digests of what was previewed (D-052, D-054).

Existing rows are kept: every new column is NULL for them, and every
existing status is still allowed.

SQLite: changing a CHECK rebuilds the table (batch mode), and dropping a
table drops its triggers. The immutability triggers (D-025) are therefore
dropped first and created again at the end, with exactly the SQL of the
initial migration (copied: migrations must not import app code or each
other; tests/integration/test_migrations.py checks both column lists).
alembic/env.py turns foreign keys off during SQLite migrations (D-035), so
rows pointing at the rebuilt tables are kept. PostgreSQL alters the
constraints in place; its triggers are untouched.

Downgrade refuses to run while any order or status event uses ``accepted``:
the old schema cannot hold that history, and status events are append-only,
so the only alternative would be to rewrite or delete history silently.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "629ce2d60047"
down_revision: str | Sequence[str] | None = "c4d7d33d632a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OLD_STATUSES = ("placed", "preparing", "out_for_delivery", "delivered", "cancelled")
_NEW_STATUSES = (
    "placed",
    "accepted",
    "preparing",
    "out_for_delivery",
    "delivered",
    "cancelled",
)

# Same list as the initial migration (frozen order columns); unchanged by
# this migration because no order column is added or removed.
ORDER_SNAPSHOT_COLUMNS = (
    "id",
    "reference",
    "user_id",
    "cart_id",
    "confirmation_id",
    "restaurant_id",
    "restaurant_name",
    "delivery_address_text",
    "delivery_city",
    "delivery_lat",
    "delivery_lng",
    "delivery_location_source",
    "distance_km",
    "prep_minutes",
    "travel_minutes",
    "estimated_delivery_at",
    "subtotal_paise",
    "taxes_paise",
    "delivery_fee_paise",
    "total_paise",
    "is_high_value",
    "placed_at",
    "created_at",
)

# (trigger name, table, SQLite timing/event, message): as in the initial migration.
_REJECT_TRIGGERS = (
    ("trg_orders_no_delete", "orders", "BEFORE DELETE", "orders cannot be deleted"),
    ("trg_order_items_no_update", "order_items", "BEFORE UPDATE", "order_items are immutable"),
    ("trg_order_items_no_delete", "order_items", "BEFORE DELETE", "order_items are immutable"),
    (
        "trg_order_status_events_no_update",
        "order_status_events",
        "BEFORE UPDATE",
        "order_status_events are append-only",
    ),
    (
        "trg_order_status_events_no_delete",
        "order_status_events",
        "BEFORE DELETE",
        "order_status_events are append-only",
    ),
)
_ALL_TRIGGERS = [name for name, *_ in _REJECT_TRIGGERS] + ["trg_orders_snapshot_immutable"]


def _is_sqlite() -> bool:
    return op.get_bind().dialect.name == "sqlite"


def _status_check(statuses: Sequence[str]) -> str:
    quoted = ", ".join(f"'{status}'" for status in statuses)
    return f"status IN ({quoted})"


def _drop_sqlite_triggers() -> None:
    for name in _ALL_TRIGGERS:
        op.execute(f"DROP TRIGGER IF EXISTS {name}")


def _create_sqlite_triggers() -> None:
    for name, table, timing, message in _REJECT_TRIGGERS:
        op.execute(
            f"CREATE TRIGGER {name} {timing} ON {table} FOR EACH ROW "
            f"BEGIN SELECT RAISE(ABORT, '{message}'); END"
        )
    changed = " OR ".join(f"NEW.{col} IS NOT OLD.{col}" for col in ORDER_SNAPSHOT_COLUMNS)
    op.execute(
        "CREATE TRIGGER trg_orders_snapshot_immutable BEFORE UPDATE ON orders FOR EACH ROW "
        f"WHEN {changed} "
        "BEGIN SELECT RAISE(ABORT, 'order snapshot columns are immutable'); END"
    )


def _replace_status_checks(statuses: Sequence[str]) -> None:
    for table in ("orders", "order_status_events"):
        with op.batch_alter_table(table, schema=None) as batch_op:
            batch_op.drop_constraint(op.f(f"ck_{table}_status"), type_="check")
            batch_op.create_check_constraint(op.f(f"ck_{table}_status"), _status_check(statuses))


def upgrade() -> None:
    """Upgrade schema."""
    sqlite = _is_sqlite()
    if sqlite:
        _drop_sqlite_triggers()

    _replace_status_checks(_NEW_STATUSES)
    with op.batch_alter_table("order_status_events", schema=None) as batch_op:
        batch_op.create_unique_constraint(
            batch_op.f("uq_order_status_events_order_id_status"), ["order_id", "status"]
        )

    with op.batch_alter_table("carts", schema=None) as batch_op:
        batch_op.add_column(sa.Column("budget_authorized_paise", sa.Integer(), nullable=True))
        batch_op.add_column(
            sa.Column("budget_authorized_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.add_column(
            sa.Column("budget_authorization_expires_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.create_check_constraint(
            op.f("ck_carts_budget_authorization_complete"),
            "(budget_authorized_paise IS NULL) = (budget_authorized_at IS NULL) "
            "AND (budget_authorized_paise IS NULL) = (budget_authorization_expires_at IS NULL)",
        )
        batch_op.create_check_constraint(
            op.f("ck_carts_budget_authorization_positive"),
            "budget_authorized_paise IS NULL OR budget_authorized_paise > 0",
        )
        batch_op.create_check_constraint(
            op.f("ck_carts_budget_authorization_expires_after_grant"),
            "budget_authorization_expires_at IS NULL "
            "OR budget_authorization_expires_at > budget_authorized_at",
        )

    with op.batch_alter_table("order_confirmations", schema=None) as batch_op:
        batch_op.add_column(sa.Column("max_total_paise", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("section_digests", sa.JSON(), nullable=True))
        batch_op.create_check_constraint(
            op.f("ck_order_confirmations_high_value_confirmed_after_creation"),
            "high_value_confirmed_at IS NULL OR high_value_confirmed_at >= created_at",
        )
        batch_op.create_check_constraint(
            op.f("ck_order_confirmations_total_within_request_limit"),
            "max_total_paise IS NULL OR (max_total_paise > 0 AND total_paise <= max_total_paise)",
        )

    if sqlite:
        _create_sqlite_triggers()


def downgrade() -> None:
    """Downgrade schema (refused while history uses ``accepted``)."""
    bind = op.get_bind()
    in_use = sum(
        bind.execute(
            sa.text(f"SELECT count(*) FROM {table} WHERE status = 'accepted'")  # noqa: S608
        ).scalar_one()
        for table in ("orders", "order_status_events")
    )
    if in_use:
        raise RuntimeError(
            f"Cannot downgrade: {in_use} order or status-event row(s) use the status "
            "'accepted', which the older schema cannot store. Order history is "
            "append-only, so it is not rewritten automatically."
        )

    sqlite = _is_sqlite()
    if sqlite:
        _drop_sqlite_triggers()

    with op.batch_alter_table("order_confirmations", schema=None) as batch_op:
        batch_op.drop_constraint(
            op.f("ck_order_confirmations_total_within_request_limit"), type_="check"
        )
        batch_op.drop_constraint(
            op.f("ck_order_confirmations_high_value_confirmed_after_creation"), type_="check"
        )
        batch_op.drop_column("section_digests")
        batch_op.drop_column("max_total_paise")

    with op.batch_alter_table("carts", schema=None) as batch_op:
        batch_op.drop_constraint(
            op.f("ck_carts_budget_authorization_expires_after_grant"), type_="check"
        )
        batch_op.drop_constraint(op.f("ck_carts_budget_authorization_positive"), type_="check")
        batch_op.drop_constraint(op.f("ck_carts_budget_authorization_complete"), type_="check")
        batch_op.drop_column("budget_authorization_expires_at")
        batch_op.drop_column("budget_authorized_at")
        batch_op.drop_column("budget_authorized_paise")

    with op.batch_alter_table("order_status_events", schema=None) as batch_op:
        batch_op.drop_constraint(
            batch_op.f("uq_order_status_events_order_id_status"), type_="unique"
        )
    _replace_status_checks(_OLD_STATUSES)

    if sqlite:
        _create_sqlite_triggers()
