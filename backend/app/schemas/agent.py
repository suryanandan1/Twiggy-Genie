"""Requests and responses of the agent endpoints (/api/agent)."""

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from app.models.enums import ConversationState, MessageRole
from app.schemas.fields import reject_control_characters

MAX_MESSAGE_LENGTH = 1000


def _plain_message(value: str) -> str:
    for line in value.replace("\r\n", "\n").split("\n"):
        reject_control_characters(line)
    return value


MessageText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_MESSAGE_LENGTH),
    AfterValidator(_plain_message),
]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SendMessageIn(_Strict):
    message: MessageText = Field(examples=["something spicy under 300, no peanuts"])


class ConfirmationActionIn(_Strict):
    """A press on Confirm or Cancel under a preview.

    ``preview_ref`` names the preview the button belongs to and ``step`` the
    question it answers, so a repeated first click never counts as the second
    approval. The second approval must also repeat the exact total.
    """

    preview_ref: str = Field(pattern=r"^[0-9a-f]{32}$")
    decision: Literal["approve", "decline"]
    step: Literal["order", "high_value"] = "order"
    total: float | None = Field(default=None, gt=0, le=1_000_000)

    @model_validator(mode="after")
    def _second_step_names_the_amount(self) -> Self:
        if self.step == "high_value" and self.decision == "approve" and self.total is None:
            raise ValueError("total is required to approve the high_value step")
        return self


class ConversationOut(BaseModel):
    id: uuid.UUID
    title: str | None
    state: ConversationState
    created_at: datetime
    updated_at: datetime


class ConversationListOut(BaseModel):
    conversations: list[ConversationOut]


class MessageOut(BaseModel):
    sequence: int
    role: MessageRole
    content: str
    tool_name: str | None
    tool_payload: dict[str, Any] | None
    created_at: datetime


class ConversationDetailOut(ConversationOut):
    request_limits: dict[str, Any] = Field(description="Limits remembered for this request")
    confirmation_request: dict[str, Any] | None = Field(
        description="The preview waiting for approval, as in the confirmation_request event"
    )
    messages: list[MessageOut]
