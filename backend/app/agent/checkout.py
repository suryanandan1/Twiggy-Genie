"""The checkout state of one conversation, and the secret it must not leak.

    shopping
      └─ preview_order ─► preview_ready
           └─ shown to the user ─► awaiting_confirmation
                ├─ user approves, total ≤ ₹2,000 ─► order_placed
                └─ user approves, total > ₹2,000 ─► awaiting_high_value_confirmation
                     └─ user approves AGAIN ─► order_placed

Back to shopping from anywhere: the cart, limits, profile or address changed,
the preview expired, the user declined, or the server refused the order.

Only code moves the state (``move``), and only along these arrows.
"""

import threading
import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.agent.constraints import RequestLimits
from app.agent.text import Language
from app.models.enums import ConversationState as S

_ALLOWED: dict[S, frozenset[S]] = {
    S.SHOPPING: frozenset({S.SHOPPING, S.PREVIEW_READY}),
    S.PREVIEW_READY: frozenset({S.SHOPPING, S.PREVIEW_READY, S.AWAITING_CONFIRMATION}),
    S.AWAITING_CONFIRMATION: frozenset(
        {S.SHOPPING, S.PREVIEW_READY, S.AWAITING_HIGH_VALUE_CONFIRMATION, S.ORDER_PLACED}
    ),
    S.AWAITING_HIGH_VALUE_CONFIRMATION: frozenset({S.SHOPPING, S.PREVIEW_READY, S.ORDER_PLACED}),
    S.ORDER_PLACED: frozenset({S.SHOPPING, S.PREVIEW_READY}),
}
AWAITING = frozenset({S.AWAITING_CONFIRMATION, S.AWAITING_HIGH_VALUE_CONFIRMATION})


class IllegalTransitionError(RuntimeError):
    """A bug in our code, never something a user can cause."""


class PendingApproval(BaseModel):
    """The preview the user is being asked about. Holds NO confirmation id."""

    model_config = ConfigDict(extra="ignore")

    preview_ref: str = Field(default_factory=lambda: uuid.uuid4().hex)  # public, not a secret
    cart_id: str
    cart_version: int
    total: float
    high_value: bool
    expires_at: datetime
    profile_fingerprint: str
    # A typed "yes" counts only while the approval question is the last thing
    # Twiggy said. After any other answer, "yes" could mean something else.
    question_open: bool = False
    # place_order was sent but its answer was lost: the order may exist.
    result_unknown: bool = False
    summary: dict[str, Any] = Field(default_factory=dict)  # what the user was shown


class ConversationContext(BaseModel):
    """What a conversation remembers besides its messages (stored as JSON)."""

    model_config = ConfigDict(extra="ignore")

    language: Language = "en"
    limits: RequestLimits = Field(default_factory=RequestLimits)
    pending: PendingApproval | None = None
    # Dishes from recent search results, newest first: "the first one", and
    # the only dishes the model may put in the cart.
    shown_dishes: list[dict[str, Any]] = Field(default_factory=list)
    last_order_reference: str | None = None


class Checkout:
    """The state machine. ``pending`` exists exactly while a preview is open."""

    def __init__(self, state: S, context: ConversationContext) -> None:
        self.state = state
        self.context = context
        if (context.pending is None) == (state in AWAITING or state is S.PREVIEW_READY):
            self.reset()  # inconsistent stored data: fail closed

    @property
    def pending(self) -> PendingApproval | None:
        return self.context.pending

    def move(self, to: S) -> None:
        if to not in _ALLOWED[self.state]:
            raise IllegalTransitionError(f"{self.state.value} -> {to.value}")
        self.state = to

    def previewed(self, pending: PendingApproval) -> None:
        self.move(S.PREVIEW_READY)
        self.context.pending = pending

    def presented(self) -> None:
        """The preview has been sent to the user: approval may now be given."""
        self.move(S.AWAITING_CONFIRMATION)
        self._pending().question_open = True

    def first_approval(self) -> None:
        self.move(S.AWAITING_HIGH_VALUE_CONFIRMATION)
        self._pending().question_open = True

    def placed(self, reference: str) -> None:
        self.move(S.ORDER_PLACED)
        self.context.pending = None
        self.context.last_order_reference = reference
        self.context.limits = self.context.limits.after_order()
        self.context.shown_dishes = []

    def reset(self) -> None:
        """Forget the pending approval (always allowed: it is the safe direction)."""
        self.context.pending = None
        if self.state is not S.ORDER_PLACED:
            self.state = S.SHOPPING

    def _pending(self) -> PendingApproval:
        if self.context.pending is None:
            raise IllegalTransitionError("no pending preview")
        return self.context.pending


class ConfirmationVault:
    """Confirmation ids, in this process's memory only.

    The database keeps just their SHA-256 (D-028), so the raw id cannot be
    saved with the conversation, and it must never reach the model, the
    browser or a log. If the process restarts, the id is gone and the user is
    simply asked again: that fails in the safe direction.
    """

    def __init__(self) -> None:
        self._ids: dict[uuid.UUID, tuple[str, str, datetime]] = {}
        self._lock = threading.Lock()

    def put(
        self, conversation_id: uuid.UUID, ref: str, confirmation_id: str, expires_at: datetime
    ) -> None:
        with self._lock:
            self._ids[conversation_id] = (ref, confirmation_id, expires_at)

    def get(self, conversation_id: uuid.UUID, ref: str, now: datetime) -> str | None:
        with self._lock:
            self._ids = {k: v for k, v in self._ids.items() if v[2] > now}
            entry = self._ids.get(conversation_id)
            return entry[1] if entry is not None and entry[0] == ref else None

    def discard(self, conversation_id: uuid.UUID) -> None:
        with self._lock:
            self._ids.pop(conversation_id, None)
