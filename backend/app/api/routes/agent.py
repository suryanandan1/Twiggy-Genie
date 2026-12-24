"""The ordering agent: conversations, messages and approvals. Login required.

``POST .../messages`` and ``POST .../confirmation`` answer with Server-Sent
Events: one ``event:`` name and one JSON ``data:`` line per event. Problems
found before the stream starts (no login, someone else's conversation, too
many messages) are normal JSON errors with the right status code.
"""

import asyncio
import json
import logging
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials

from app.agent.checkout import AWAITING, Checkout, ConfirmationVault, ConversationContext
from app.agent.llm import AgentNotConfiguredError, Llm
from app.agent.orchestrator import AgentTurn, confirmation_request
from app.api.deps import (
    AppSettings,
    CurrentUser,
    DbSession,
    Limiters,
    Now,
    bearer_scheme,
    get_now,
)
from app.models import Conversation
from app.models.enums import ConversationState
from app.schemas.agent import (
    ConfirmationActionIn,
    ConversationDetailOut,
    ConversationListOut,
    ConversationOut,
    MessageOut,
    SendMessageIn,
)
from app.schemas.errors import ErrorResponse
from app.services import conversation_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/agent", tags=["agent"])

KEEP_ALIVE_SECONDS = 15
LEASE_MARGIN_SECONDS = 60

_ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "Missing or invalid token"},
    404: {"model": ErrorResponse, "description": "Unknown conversation"},
    409: {"model": ErrorResponse, "description": "Still answering the previous message"},
    429: {"model": ErrorResponse, "description": "Too many messages"},
    503: {"model": ErrorResponse, "description": "No AI key configured"},
}
_SSE: dict[int | str, dict[str, Any]] = {
    **_ERRORS,
    200: {"content": {"text/event-stream": {}}, "description": "A stream of events"},
}


def get_llm(request: Request) -> Llm | None:
    return request.app.state.llm


def get_vault(request: Request) -> ConfirmationVault:
    return request.app.state.confirmation_vault


AgentLlm = Annotated[Llm | None, Depends(get_llm)]
Vault = Annotated[ConfirmationVault, Depends(get_vault)]
Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)]


def _conversation_out(c: Conversation) -> ConversationOut:
    return ConversationOut(
        id=c.id, title=c.title, state=c.state, created_at=c.created_at, updated_at=c.updated_at
    )


@router.post("/conversations", status_code=201, responses=_ERRORS)
def create_conversation(user: CurrentUser, db: DbSession) -> ConversationOut:
    return _conversation_out(conversation_service.create(db, user))


@router.get("/conversations", responses=_ERRORS)
def list_conversations(
    user: CurrentUser,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0, le=10_000)] = 0,
) -> ConversationListOut:
    found = conversation_service.list_for_user(db, user, limit, offset)
    return ConversationListOut(conversations=[_conversation_out(c) for c in found])


@router.get("/conversations/{conversation_id}", responses=_ERRORS)
def get_conversation(
    conversation_id: uuid.UUID, user: CurrentUser, db: DbSession, now: Now
) -> ConversationDetailOut:
    """The messages, and the preview still waiting for approval, if any."""
    c = conversation_service.get(db, user, conversation_id)
    context = ConversationContext.model_validate(c.context)
    checkout = Checkout(c.state, context)
    pending = checkout.pending
    waiting = pending is not None and checkout.state in AWAITING and pending.expires_at > now
    second = checkout.state is ConversationState.AWAITING_HIGH_VALUE_CONFIRMATION
    return ConversationDetailOut(
        **_conversation_out(c).model_dump(),
        request_limits=context.limits.model_dump(mode="json", exclude_none=True),
        confirmation_request=confirmation_request(pending, "high_value" if second else "order")
        if waiting and pending
        else None,
        messages=[MessageOut.model_validate(m, from_attributes=True) for m in c.messages],
    )


@router.delete("/conversations/{conversation_id}", status_code=204, responses=_ERRORS)
def delete_conversation(
    conversation_id: uuid.UUID, user: CurrentUser, db: DbSession, vault: Vault
) -> Response:
    conversation_service.delete(db, user, conversation_id)
    vault.discard(conversation_id)
    return Response(status_code=204)


class _TurnStarter:
    """What the two streaming endpoints share, as one dependency."""

    def __init__(
        self,
        request: Request,
        user: CurrentUser,
        db: DbSession,
        settings: AppSettings,
        limiters: Limiters,
        now: Now,
        vault: Vault,
        llm: AgentLlm,
        credentials: Credentials,
    ) -> None:
        self._app = request.app
        self._user = user
        self._db = db
        self._settings = settings
        self._limiters = limiters
        self._now = now
        self._vault = vault
        self.llm = llm
        self._token = credentials.credentials if credentials else ""

    async def stream(
        self,
        conversation_id: uuid.UUID,
        user_text: str,
        run: Callable[[AgentTurn], Awaitable[None]],
    ) -> StreamingResponse:
        self._limiters.agent_messages.hit(self._user.id)
        start = await run_in_threadpool(self._begin, conversation_id, user_text)
        events: asyncio.Queue[tuple[str, dict[str, Any]] | None] = asyncio.Queue()

        async def emit(event: str, data: dict[str, Any]) -> None:
            events.put_nowait((event, data))

        overrides = self._app.dependency_overrides
        turn = AgentTurn(
            start=start,
            token=self._token,
            settings=self._settings,
            llm=self.llm,
            vault=self._vault,
            clock=lambda: overrides.get(get_now, get_now)(),
            emit=emit,
        )

        async def work() -> None:
            try:
                await run(turn)
            finally:
                events.put_nowait(None)

        # A task of its own: if the browser disconnects, the turn still ends
        # properly, so an order being placed is recorded in the conversation.
        task = asyncio.create_task(work())
        tasks: set[asyncio.Task[None]] = self._app.state.agent_tasks
        tasks.add(task)
        task.add_done_callback(tasks.discard)
        return StreamingResponse(
            _sse(events),
            media_type="text/event-stream",
            # X-Accel-Buffering: nginx must pass events on at once.
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )

    def _begin(self, conversation_id: uuid.UUID, user_text: str) -> conversation_service.TurnStart:
        lease = self._settings.agent_turn_timeout_seconds + LEASE_MARGIN_SECONDS
        start = conversation_service.begin_turn(
            self._db, self._user, conversation_id, user_text, self._now, lease
        )
        self._db.close()  # do not hold a connection while streaming
        return start


async def _sse(events: asyncio.Queue[tuple[str, dict[str, Any]] | None]) -> AsyncIterator[str]:
    while True:
        try:
            item = await asyncio.wait_for(events.get(), KEEP_ALIVE_SECONDS)
        except TimeoutError:
            yield ": keep-alive\n\n"  # a comment; proxies close silent streams
            continue
        if item is None:
            return
        event, data = item
        # json.dumps escapes newlines, so data can never forge another event.
        yield f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


Turn = Annotated[_TurnStarter, Depends()]


@router.post(
    "/conversations/{conversation_id}/messages", responses=_SSE, response_class=StreamingResponse
)
async def send_message(
    conversation_id: uuid.UUID, body: SendMessageIn, turn: Turn
) -> StreamingResponse:
    """Say something to Twiggy. The reply is a stream of events."""
    if turn.llm is None:
        raise AgentNotConfiguredError()
    return await turn.stream(conversation_id, body.message, lambda t: t.run_message(body.message))


@router.post(
    "/conversations/{conversation_id}/confirmation",
    responses=_SSE,
    response_class=StreamingResponse,
)
async def confirm(
    conversation_id: uuid.UUID, body: ConfirmationActionIn, turn: Turn
) -> StreamingResponse:
    """The Confirm / Cancel button under a preview. Does not involve the model."""
    text = "[Pressed Confirm]" if body.decision == "approve" else "[Pressed Cancel]"
    return await turn.stream(conversation_id, text, lambda t: t.run_confirmation(body))
