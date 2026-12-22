"""Stored results of retryable writes (``Idempotency-Key``, D-046).

A client that times out cannot know whether its "add 2 biryanis" request
was applied. If it sends the same request again with the same
``Idempotency-Key`` header, the server returns the stored result instead of
adding 2 more. Rules (enforced by app/services/idempotency_service.py):

- a key belongs to ONE user (unique per user) and ONE request
  (``request_fingerprint`` = SHA-256 of the operation, its target and its
  body). The same key with a different request is refused;
- only successful (2xx) results are stored. A refused request changed
  nothing, so retrying it simply runs it again;
- records expire (``expires_at``, 24 h by default) and are then ignored and
  replaced.

The REST cart endpoints use it today; the MCP tools will use the same table.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.utils.time import utc_now

MAX_IDEMPOTENCY_KEY_LENGTH = 100
FINGERPRINT_HEX_LENGTH = 64  # SHA-256 in hexadecimal


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_records"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    idempotency_key: Mapped[str] = mapped_column(String(MAX_IDEMPOTENCY_KEY_LENGTH))
    operation: Mapped[str] = mapped_column(String(40))  # e.g. "cart.add_item", for debugging
    request_fingerprint: Mapped[str] = mapped_column(String(FINGERPRINT_HEX_LENGTH))
    response_status: Mapped[int] = mapped_column(Integer)
    response_body: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    expires_at: Mapped[datetime] = mapped_column()

    __table_args__ = (
        UniqueConstraint("user_id", "idempotency_key"),
        CheckConstraint(
            f"length(idempotency_key) BETWEEN 1 AND {MAX_IDEMPOTENCY_KEY_LENGTH}",
            name="key_length",
        ),
        CheckConstraint(
            f"length(request_fingerprint) = {FINGERPRINT_HEX_LENGTH}", name="fingerprint_length"
        ),
        CheckConstraint("response_status BETWEEN 200 AND 299", name="success_only"),
        CheckConstraint("expires_at > created_at", name="expires_after_creation"),
        Index("ix_idempotency_records_expires_at", "expires_at"),
    )
