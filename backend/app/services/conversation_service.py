"""Conversations with the ordering agent: storage and ownership.

Every function takes the authenticated user and looks only among THAT user's
conversations: another user's id is "not found", like an unknown one.

One conversation handles one message at a time. ``begin_turn`` takes a lease
(``busy_until``) with a conditional UPDATE, so of two simultaneous messages
exactly one starts and the other gets 409. This also stops a double click
on Confirm from counting as two approvals.
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db.session import begin_change
from app.domain.money import paise_to_rupees
from app.models import Conversation, ConversationMessage, User
from app.models.enums import ConversationState, MessageRole
from app.services.order_service import profile_fingerprint

HISTORY_MESSAGES = 12  # what the model sees of earlier turns


class ConversationNotFoundError(AppError):
    status_code = 404
    code = "conversation_not_found"

    def __init__(self) -> None:
        super().__init__("You have no conversation with this id.")


class ConversationBusyError(AppError):
    status_code = 409
    code = "conversation_busy"

    def __init__(self) -> None:
        super().__init__("Twiggy is still answering your last message. Wait for it to finish.")


@dataclass(frozen=True)
class NewMessage:
    role: MessageRole
    content: str = ""
    tool_name: str | None = None
    tool_payload: dict[str, Any] | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    latency_ms: int | None = None


@dataclass(frozen=True)
class TurnStart:
    """Everything a turn needs, read once; no session stays open during it."""

    conversation_id: uuid.UUID
    state: ConversationState
    context: dict[str, Any]
    history: list[tuple[MessageRole, str, dict[str, Any] | None]]
    profile: dict[str, Any] = field(default_factory=dict)
    profile_fingerprint: str = ""


def create(session: Session, user: User) -> Conversation:
    begin_change(session)
    conversation = Conversation(user_id=user.id)
    session.add(conversation)
    session.commit()
    return conversation


def list_for_user(session: Session, user: User, limit: int, offset: int) -> list[Conversation]:
    query = (
        select(Conversation)
        .where(Conversation.user_id == user.id)
        .order_by(Conversation.updated_at.desc(), Conversation.id)
    )
    return list(session.scalars(query.limit(limit).offset(offset)))


def get(session: Session, user: User, conversation_id: uuid.UUID) -> Conversation:
    query = select(Conversation).where(
        Conversation.id == conversation_id, Conversation.user_id == user.id
    )
    conversation = session.scalars(query).one_or_none()
    if conversation is None:
        raise ConversationNotFoundError()
    return conversation


def delete(session: Session, user: User, conversation_id: uuid.UUID) -> None:
    begin_change(session)
    session.delete(get(session, user, conversation_id))
    session.commit()


def begin_turn(
    session: Session,
    user: User,
    conversation_id: uuid.UUID,
    message: str,
    now: datetime,
    lease_seconds: int,
) -> TurnStart:
    """Take the lease, save the user's message, and return what the turn needs."""
    get(session, user, conversation_id)  # 404 before anything else
    # A new transaction whose first statement is the write: SQLite cannot turn
    # a transaction that has read into a writing one if someone else wrote.
    user_id = user.id  # read before the rollback, which expires ``user``
    session.rollback()
    taken = session.execute(
        update(Conversation)
        .where(
            Conversation.id == conversation_id,
            Conversation.user_id == user_id,
            or_(Conversation.busy_until.is_(None), Conversation.busy_until <= now),
        )
        .values(busy_until=now + timedelta(seconds=lease_seconds), updated_at=now)
        .execution_options(synchronize_session=False)
    )
    if taken.rowcount != 1:  # type: ignore[attr-defined]
        session.rollback()
        raise ConversationBusyError()

    session.expire_all()  # read the row as it is now that we own it
    conversation = get(session, user, conversation_id)
    recent = session.scalars(
        select(ConversationMessage)
        .where(
            ConversationMessage.conversation_id == conversation_id,
            ConversationMessage.role != MessageRole.TOOL,
        )
        .order_by(ConversationMessage.sequence.desc())
        .limit(HISTORY_MESSAGES)
    ).all()
    history = [(m.role, m.content, m.tool_payload) for m in reversed(recent)]
    if conversation.title is None:
        conversation.title = " ".join(message.split())[:80]
    _append(session, conversation_id, [NewMessage(MessageRole.USER, message)], now)
    start = TurnStart(
        conversation_id=conversation_id,
        state=conversation.state,
        context=dict(conversation.context),
        history=history,
        profile=_profile_for_model(user),
        profile_fingerprint=profile_fingerprint(user),
    )
    session.commit()
    return start


def finish_turn(
    session: Session,
    conversation_id: uuid.UUID,
    state: ConversationState,
    context: dict[str, Any],
    messages: list[NewMessage],
    now: datetime,
) -> None:
    """Save the reply and the new state together, and give the lease back."""
    saved = session.execute(
        update(Conversation)
        .where(Conversation.id == conversation_id)
        .values(state=state, context=context, busy_until=None, updated_at=now)
        .execution_options(synchronize_session=False)
    )
    if saved.rowcount == 1:  # type: ignore[attr-defined]  # 0: deleted meanwhile
        _append(session, conversation_id, messages, now)
    session.commit()


def _append(
    session: Session, conversation_id: uuid.UUID, messages: list[NewMessage], now: datetime
) -> None:
    last = session.scalar(
        select(func.max(ConversationMessage.sequence)).where(
            ConversationMessage.conversation_id == conversation_id
        )
    )
    for sequence, message in enumerate(messages, start=(last or 0) + 1):
        session.add(
            ConversationMessage(
                conversation_id=conversation_id,
                sequence=sequence,
                role=message.role,
                content=message.content,
                tool_name=message.tool_name,
                tool_payload=message.tool_payload,
                input_tokens=message.input_tokens,
                output_tokens=message.output_tokens,
                latency_ms=message.latency_ms,
                created_at=now,
            )
        )


def _profile_for_model(user: User) -> dict[str, Any]:
    """What the model may know about the user: food facts, no name or address."""
    profile = user.profile
    if profile is None:
        return {}
    budget = profile.default_budget_paise
    return {
        "diet": profile.diet.value if profile.diet else None,
        "allergens": sorted(a.value for a in profile.allergens),
        "allergens_not_checkable": sorted(profile.untracked_allergens),
        "city": profile.city.value if profile.city else None,
        "budget_per_order": float(paise_to_rupees(budget)) if budget is not None else None,
    }
