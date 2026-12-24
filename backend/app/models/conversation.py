"""Conversations with the Twiggy web agent and their messages.

Messages are stored so a conversation can continue across requests (multi-
turn editing, M4) and so tool calls can be shown as readable traces. Message
content is user input or model output: untrusted text, never executed.
Deleting a user deletes their conversations (personal data).
"""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.models.enums import ConversationState, MessageRole, db_enum
from app.utils.time import utc_now

if TYPE_CHECKING:
    from app.models.user import User


class Conversation(TimestampMixin, Base):
    __tablename__ = "conversations"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str | None] = mapped_column(String(200))
    # The checkout state, changed only by code (app/agent/checkout.py).
    state: Mapped[ConversationState] = mapped_column(
        db_enum(ConversationState, "state"),
        default=ConversationState.SHOPPING,
        server_default=ConversationState.SHOPPING.value,
    )
    # ConversationContext as JSON: request limits, the open preview, recently
    # shown dishes. Never a confirmation id.
    context: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, server_default="{}")
    # One turn at a time: set while a reply is being produced. It expires by
    # itself, so a crashed server cannot block a conversation for ever.
    busy_until: Mapped[datetime | None] = mapped_column()

    user: Mapped["User"] = relationship(back_populates="conversations")
    messages: Mapped[list["ConversationMessage"]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ConversationMessage.sequence",
    )

    __table_args__ = (Index("ix_conversations_user_id_updated_at", "user_id", "updated_at"),)


class ConversationMessage(Base):
    __tablename__ = "conversation_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE")
    )
    # 1, 2, 3... within a conversation: a stable order even if two messages
    # share a timestamp.
    sequence: Mapped[int] = mapped_column(Integer)
    role: Mapped[MessageRole] = mapped_column(db_enum(MessageRole, "role"))
    content: Mapped[str] = mapped_column(Text, default="")
    # For tool calls (assistant) and tool results (tool): which MCP tool, and
    # the arguments/result as JSON, for readable traces.
    tool_name: Mapped[str | None] = mapped_column(String(64))
    tool_payload: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    # Usage numbers for the evaluation report (M6: cost and latency).
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(default=utc_now)

    conversation: Mapped[Conversation] = relationship(back_populates="messages")

    __table_args__ = (
        CheckConstraint("sequence >= 1", name="sequence_positive"),
        CheckConstraint("role <> 'tool' OR tool_name IS NOT NULL", name="tool_message_has_name"),
        CheckConstraint(
            "(input_tokens IS NULL OR input_tokens >= 0) AND "
            "(output_tokens IS NULL OR output_tokens >= 0) AND "
            "(latency_ms IS NULL OR latency_ms >= 0)",
            name="usage_not_negative",
        ),
        UniqueConstraint("conversation_id", "sequence"),
    )
