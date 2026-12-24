"""conversation checkout state

Revision ID: a41c0f6b72de
Revises: 629ce2d60047
Create Date: 2026-12-23 14:00:00.000000+00:00

Phase 8 (the ordering agent). ``conversations`` gets:

- ``state``: where the conversation is in checkout (VARCHAR + CHECK, D-026);
- ``context``: request limits, the open preview and recently shown dishes;
- ``busy_until``: a lease, so one conversation handles one message at a time.

Existing rows start as ``shopping`` with an empty context. No trigger is
attached to this table, so SQLite's table rebuild loses nothing.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a41c0f6b72de"
down_revision: str | Sequence[str] | None = "629ce2d60047"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STATES = (
    "shopping",
    "preview_ready",
    "awaiting_confirmation",
    "awaiting_high_value_confirmation",
    "order_placed",
)


def upgrade() -> None:
    allowed = ", ".join(f"'{state}'" for state in _STATES)
    with op.batch_alter_table("conversations") as batch:
        batch.add_column(
            sa.Column("state", sa.String(length=32), nullable=False, server_default="shopping")
        )
        batch.add_column(sa.Column("context", sa.JSON(), nullable=False, server_default="{}"))
        batch.add_column(sa.Column("busy_until", sa.DateTime(timezone=True), nullable=True))
        batch.create_check_constraint(op.f("ck_conversations_state"), f"state IN ({allowed})")


def downgrade() -> None:
    with op.batch_alter_table("conversations") as batch:
        batch.drop_constraint(op.f("ck_conversations_state"), type_="check")
        batch.drop_column("busy_until")
        batch.drop_column("context")
        batch.drop_column("state")
