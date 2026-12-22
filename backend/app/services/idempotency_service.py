"""Idempotency keys for retryable writes (D-046).

How it is used (inside the caller's transaction, AFTER the cart row is
locked, so two retries of the same request cannot both run):

    replay = find_replay(session, user, request, now)
    if replay is not None:
        return replay                       # stored result, nothing changes
    ...do the write...
    remember(session, user, request, status, body, now, ttl)

``IdempotentRequest`` carries the client's key and a fingerprint of what
was asked (operation + target + body). The same key with a different
fingerprint is refused, so a key cannot be reused for a different change.
"""

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models import IdempotencyRecord, User
from app.models.idempotency import MAX_IDEMPOTENCY_KEY_LENGTH

# Printable ASCII without spaces or quotes: UUIDs, ULIDs and similar fit.
_KEY_RE = re.compile(rf"[A-Za-z0-9._:\-]{{1,{MAX_IDEMPOTENCY_KEY_LENGTH}}}")


class InvalidIdempotencyKeyError(AppError):
    status_code = 422
    code = "invalid_idempotency_key"

    def __init__(self) -> None:
        super().__init__(
            f"Idempotency-Key must be 1-{MAX_IDEMPOTENCY_KEY_LENGTH} characters from "
            "A-Z a-z 0-9 . _ : -",
            details=[
                {"field": "header.Idempotency-Key", "message": "invalid format", "type": "format"}
            ],
        )


class IdempotencyKeyReusedError(AppError):
    status_code = 422
    code = "idempotency_key_reused"

    def __init__(self) -> None:
        super().__init__(
            "This Idempotency-Key was already used for a different request. "
            "Use a new key for a new change."
        )


@dataclass(frozen=True)
class IdempotentRequest:
    key: str
    operation: str
    fingerprint: str


def build_request(
    key: str | None, operation: str, target: str | int | None, body: dict[str, Any]
) -> IdempotentRequest | None:
    """None when the client sent no key (the write simply runs)."""
    if key is None:
        return None
    if not _KEY_RE.fullmatch(key):
        raise InvalidIdempotencyKeyError()
    canonical = json.dumps(
        {"operation": operation, "target": target, "body": body},
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    fingerprint = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return IdempotentRequest(key=key, operation=operation, fingerprint=fingerprint)


def find_replay(
    session: Session, user: User, request: IdempotentRequest, now: datetime
) -> dict[str, Any] | None:
    """The stored response body, or None if this key is new (or expired)."""
    record = session.scalars(
        select(IdempotencyRecord).where(
            IdempotencyRecord.user_id == user.id,
            IdempotencyRecord.idempotency_key == request.key,
        )
    ).one_or_none()
    if record is None:
        return None
    if record.expires_at <= now:
        session.delete(record)
        session.flush()
        return None
    if record.request_fingerprint != request.fingerprint:
        raise IdempotencyKeyReusedError()
    return record.response_body


def remember(
    session: Session,
    user: User,
    request: IdempotentRequest,
    status: int,
    body: dict[str, Any],
    now: datetime,
    ttl: timedelta,
) -> None:
    """Store a successful result (same transaction as the write itself)."""
    # Opportunistic clean-up of this user's expired keys.
    session.execute(
        delete(IdempotencyRecord).where(
            IdempotencyRecord.user_id == user.id, IdempotencyRecord.expires_at <= now
        )
    )
    session.add(
        IdempotencyRecord(
            user_id=user.id,
            idempotency_key=request.key,
            operation=request.operation,
            request_fingerprint=request.fingerprint,
            response_status=status,
            response_body=body,
            created_at=now,
            expires_at=now + ttl,
        )
    )
