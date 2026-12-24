"""One user message in, a stream of events out.

    begin (lease, history, profile)          conversation_service
      └─ connect to /mcp with the user's token, read the cart
      └─ is a preview waiting, and is it still valid?
           ├─ the user's words are a clear yes / no  -> CODE decides (approve / decline)
           └─ anything else                          -> the model loop
      └─ save messages and state, release the lease, send ``done``

The model loop offers the model a fixed set of tools and runs its requests
through ``tools.prepare_call``. The model can end a turn by answering, by
asking one question, or by asking for a preview. It can never approve.

``place_order`` appears in exactly one method, ``_place``, reached only from
``_approve``, which needs (a) a preview that was shown and is still valid and
(b) a yes from ``classify_reply`` on this request's message or from the
authenticated confirmation endpoint.
"""

import json
import logging
import math
import re
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

import anyio
import anyio.to_thread

from app.agent import prompts, tools
from app.agent.approval import Reply, classify_reply
from app.agent.checkout import (
    AWAITING,
    Checkout,
    ConfirmationVault,
    ConversationContext,
    PendingApproval,
)
from app.agent.constraints import (
    RequestLimits,
    SetRequestLimitsArgs,
    cart_problems,
    change_limits,
    read_limits,
)
from app.agent.llm import Chunk, Llm, LlmError, Message, ToolCall, ToolDefinition
from app.agent.mcp_gateway import GatewayError, McpGateway, ToolOutcome, connect
from app.agent.text import detect_language
from app.core.config import Settings
from app.core.errors import AppError
from app.db.session import session_scope
from app.mcp_server.schemas import parse
from app.models.enums import ConversationState, MessageRole
from app.schemas.agent import ConfirmationActionIn
from app.services import conversation_service
from app.services.conversation_service import NewMessage, TurnStart

logger = logging.getLogger(__name__)

Emit = Callable[[str, dict[str, Any]], Awaitable[None]]

MAX_CALLS_PER_STEP = 6
MAX_FAILURES = 5
MAX_USELESS_REPLIES = 2
MAX_HISTORY_CHARS = 800

# After these refusals the order itself may still be fine: show it again.
_STALE = {
    "confirmation_expired": "expired",
    "confirmation_invalidated": "changed",
    "confirmation_not_found": "changed",
    "cart_changed": "changed",
    "address_changed": "changed",
    "profile_changed": "changed",
    "menu_changed": "changed",
    "prices_changed": "changed",
    "high_value_total_mismatch": "changed",
}

# "Your order is placed" from the model, when no order exists.
_CLAIMS_ORDER = re.compile(
    r"order(?:\s+\S+)?\s+(?:is|has been|was|have been)\s+(?:successfully\s+)?(?:placed|confirmed)"
    r"|order\s+(?:place\s+)?ho\s+gaya|ऑर्डर\s+हो\s+गया",
    re.IGNORECASE,
)


@dataclass
class _ModelReply:
    calls: list[ToolCall] = field(default_factory=list)
    text: str = ""
    finish: str | None = None


class _EndTurn(Exception):  # noqa: N818 - control flow, not an error
    """The turn is complete; nothing more goes to the model."""


class AgentTurn:
    def __init__(
        self,
        *,
        start: TurnStart,
        token: str,
        settings: Settings,
        llm: Llm | None,
        vault: ConfirmationVault,
        clock: Callable[[], datetime],
        emit: Emit,
    ) -> None:
        self._start = start
        self._token = token
        self._settings = settings
        self._llm = llm
        self._vault = vault
        self._clock = clock
        self._emit = emit
        self._context = ConversationContext.model_validate(start.context)
        self._checkout = Checkout(start.state, self._context)
        self._mcp: McpGateway
        self._cart: dict[str, Any] = {}
        self._message = ""  # the user's words in THIS request
        self._text: list[str] = []
        self._messages: list[NewMessage] = []
        self._payload: dict[str, Any] | None = None
        self._input_tokens = 0
        self._output_tokens = 0
        self._tool_calls = 0
        self._model_calls = 0
        self._began = time.perf_counter()
        self._turn_id = uuid.uuid4().hex
        self._spoke = False

    # ------------------------------------------------------------------
    # Entry points
    # ------------------------------------------------------------------

    async def run_message(self, message: str) -> None:
        self._message = message
        self._context.language = detect_language(message, self._context.language)
        await self._run(self._handle_message)

    async def run_confirmation(self, action: ConfirmationActionIn) -> None:
        await self._run(lambda: self._handle_action(action))

    async def _run(self, handler: Callable[[], Awaitable[None]]) -> None:
        """Run a turn. Whatever happens, save it, free the lease, send ``done``."""
        await self._emit(
            "status",
            {"conversation_id": str(self._start.conversation_id), "state": self._checkout.state},
        )
        handled = False
        try:
            async with connect(
                self._settings.mcp_internal_url,
                self._token,
                self._settings.agent_tool_timeout_seconds,
            ) as self._mcp:
                # Errors are caught in here: the MCP client's task group would
                # wrap one that passes through it in an ExceptionGroup.
                await self._handle(handler)
                handled = True
        except Exception as exc:
            if handled:  # only closing the connection failed: nothing is lost
                logger.info("closing /mcp failed", extra={"error_type": type(exc).__name__})
            else:
                await self._trouble("tools_unavailable")
        finally:
            # Shielded: a shutdown must not lose an order's reference.
            with anyio.CancelScope(shield=True):
                await self._finish()

    async def _handle(self, handler: Callable[[], Awaitable[None]]) -> None:
        try:
            await handler()
        except _EndTurn:
            pass
        except GatewayError:
            await self._trouble("tools_unavailable")
        except LlmError as exc:
            if exc.wait_seconds is None:
                await self._trouble(exc.code)
            else:  # "please try again" would be bad advice for the next minutes
                minutes = math.ceil(exc.wait_seconds / 60)
                await self._error(exc.code, "ai_limit_reached", minutes=minutes)
        except Exception:
            logger.exception("agent turn crashed")
            await self._trouble("internal_error")

    async def _finish(self) -> None:
        latency = round((time.perf_counter() - self._began) * 1000)
        self._messages.append(
            NewMessage(
                MessageRole.ASSISTANT,
                "\n\n".join(t for t in self._text if t.strip()),
                tool_payload=self._payload,
                input_tokens=self._input_tokens,
                output_tokens=self._output_tokens,
                latency_ms=latency,
            )
        )
        await anyio.to_thread.run_sync(self._save)
        usage = {
            "model_calls": self._model_calls,
            "tool_calls": self._tool_calls,
            "input_tokens": self._input_tokens,
            "output_tokens": self._output_tokens,
            "latency_ms": latency,
        }
        logger.info("agent turn finished", extra={"state": self._checkout.state.value, **usage})
        await self._emit("done", {"state": self._checkout.state, "usage": usage})

    def _save(self) -> None:
        with session_scope() as session:
            conversation_service.finish_turn(
                session,
                self._start.conversation_id,
                self._checkout.state,
                self._context.model_dump(mode="json"),
                self._messages,
                self._clock(),
            )

    # ------------------------------------------------------------------
    # Deciding what a request is
    # ------------------------------------------------------------------

    async def _handle_message(self) -> None:
        await self._read_cart()
        pending = self._checkout.pending
        asked = pending is not None and pending.question_open and self._checkout.state in AWAITING
        reply = classify_reply(self._message, pending.total) if asked and pending else Reply.OTHER
        stale = await self._drop_stale_approval()

        if reply is Reply.DECLINE:
            await self._decline()
        elif reply is Reply.APPROVE:
            if stale:
                await self._say(prompts.say(stale, self._context.language))
                await self._preview_again()
            else:
                await self._approve()
        else:
            await self._understand()

    async def _handle_action(self, action: ConfirmationActionIn) -> None:
        await self._read_cart()
        pending = self._checkout.pending
        step = (
            "high_value"
            if self._checkout.state is ConversationState.AWAITING_HIGH_VALUE_CONFIRMATION
            else "order"
        )
        matches = (
            pending is not None
            and self._checkout.state in AWAITING
            and action.preview_ref == pending.preview_ref
            and action.step == step
            and (action.total is None or action.total == pending.total)
        )
        if not matches:
            await self._error("preview_not_current", "nothing_pending")
            return
        stale = await self._drop_stale_approval()
        if action.decision == "decline":
            await self._decline()
        elif stale:
            await self._say(prompts.say(stale, self._context.language))
            await self._preview_again()
        else:
            await self._approve()

    async def _read_cart(self) -> None:
        outcome = await self._mcp.call("view_cart", {})
        if not outcome.ok:
            raise GatewayError
        self._cart = outcome.data

    async def _drop_stale_approval(self) -> str | None:
        """Forget a pending approval that no longer fits. Returns why.

        This notices changes made elsewhere (another tab, the REST API). The
        server checks all of it again when the order is placed.
        """
        pending = self._checkout.pending
        if pending is None:
            return None
        if pending.result_unknown and pending.expires_at > self._clock():
            # The cart may be "changed" because our order was placed. Asking
            # the server again with the same key gives the true answer.
            return None
        if pending.expires_at <= self._clock():
            reason = "expired"
        elif (
            pending.cart_id != self._cart["id"]
            or pending.cart_version != self._cart["version"]
            or pending.profile_fingerprint != self._start.profile_fingerprint
        ):
            reason = "changed"
        else:
            return None
        await self._reset_approval(reason)
        return reason

    async def _reset_approval(self, reason: str) -> None:
        if self._checkout.pending is None:
            return
        self._checkout.reset()
        self._vault.discard(self._start.conversation_id)
        await self._emit("confirmation_reset", {"reason": reason})

    # ------------------------------------------------------------------
    # Approval: code only
    # ------------------------------------------------------------------

    async def _approve(self) -> None:
        pending = self._checkout.pending
        assert pending is not None  # noqa: S101 - both callers checked it
        first = self._checkout.state is ConversationState.AWAITING_CONFIRMATION
        if pending.high_value and first:
            self._checkout.first_approval()
            await self._ask_for_approval(pending, "high_value")
            question = prompts.say(
                "ask_high_value", self._context.language, total=prompts.rupees(pending.total)
            )
            await self._say(question)
            return
        await self._place(pending)

    async def _place(self, pending: PendingApproval) -> None:
        """The only place where an order is placed."""
        confirmation_id = self._vault.get(
            self._start.conversation_id, pending.preview_ref, self._clock()
        )
        if confirmation_id is None:  # e.g. the server restarted
            await self._after_refusal(ToolOutcome.refused("confirmation_expired", ""))
            return
        if pending.high_value and not pending.result_unknown:
            arguments = {"confirmation_id": confirmation_id, "total": pending.total}
            approved = await self._call_by_code("confirm_high_value_order", arguments)
            if not approved.ok:
                await self._after_refusal(approved)
                return
        outcome = await self._call_by_code(
            "place_order",
            {
                "confirmation_id": confirmation_id,
                # The same key on every attempt for this preview: a lost reply
                # can be retried without a second order.
                "idempotency_key": f"agent-{pending.preview_ref}",
            },
        )
        if not outcome.ok:
            pending.result_unknown = outcome.code == "tool_unavailable"
            await self._after_refusal(outcome)
            return
        order = outcome.data
        self._vault.discard(self._start.conversation_id)
        self._checkout.placed(order["reference"])
        await self._emit("order", tools.compact_order(order))
        await self._say(
            prompts.say(
                "placed",
                self._context.language,
                reference=order["reference"],
                total=prompts.rupees(order["pricing"]["total"]),
                eta=prompts.clock(order["delivery"]["estimated_delivery_at"]),
            )
        )

    async def _after_refusal(self, outcome: ToolOutcome) -> None:
        if outcome.code == "tool_unavailable":
            # We do not know whether the order exists. Keep the approval open:
            # confirming again repeats the same key, so it cannot order twice.
            pending = self._checkout.pending
            assert pending is not None  # noqa: S101
            pending.question_open = True
            await self._error("result_unknown", "unknown_result")
            return
        await self._reset_approval(outcome.code)
        if outcome.code in _STALE:
            await self._say(prompts.say(_STALE[outcome.code], self._context.language))
            await self._preview_again()
            return
        await self._emit(
            "error", {"code": outcome.code, "message": outcome.message, "retryable": False}
        )
        await self._say(prompts.say("refused", self._context.language, reason=outcome.message))

    async def _decline(self) -> None:
        await self._reset_approval("declined")
        await self._say(prompts.say("declined", self._context.language))

    async def _call_by_code(self, name: str, arguments: dict[str, Any]) -> ToolOutcome:
        """A call made by us, not the model. The trace never shows its ids."""
        call_id = await self._announce(name, {})
        outcome = await self._mcp.call(name, arguments)
        await self._report(call_id, name, {}, outcome)
        return outcome

    # ------------------------------------------------------------------
    # Previews
    # ------------------------------------------------------------------

    async def _preview_again(self) -> None:
        limit = self._context.limits.max_total
        outcome = await self._call_by_code(
            "preview_order", {} if limit is None else {"max_total": limit}
        )
        outcome = self._accept_preview(outcome)
        if outcome.ok:
            await self._present()
            return
        await self._emit(
            "error", {"code": outcome.code, "message": outcome.message, "retryable": False}
        )
        await self._say(prompts.say("refused", self._context.language, reason=outcome.message))

    def _accept_preview(self, outcome: ToolOutcome) -> ToolOutcome:
        """Check the preview against the request's limits and remember it."""
        if not outcome.ok:
            return outcome
        data = outcome.data
        cart = data["cart"]
        problems = cart_problems(cart, self._context.limits)
        if problems:
            # The id is dropped here: nobody ever holds it, and it expires.
            return ToolOutcome.refused(
                "request_limit_broken",
                "The cart breaks the user's limits for this request: " + "; ".join(problems) + ".",
            )
        self._cart = cart
        compact = tools.compact_cart(cart)
        pending = PendingApproval(
            cart_id=cart["id"],
            cart_version=cart["version"],
            total=cart["pricing"]["total"],
            high_value=data["requires_high_value_confirmation"],
            expires_at=data["expires_at"],
            profile_fingerprint=self._start.profile_fingerprint,
            summary={
                "restaurant": compact["restaurant"]["name"],
                "items": [
                    {k: i[k] for k in ("name", "quantity", "unit_price", "line_total")}
                    for i in compact["items"]
                ],
                **{k: compact[k] for k in ("subtotal", "taxes", "delivery_fee", "eta_minutes")},
                "estimated_delivery_at": cart["eta"]["estimated_delivery_at"],
                "address": data["delivery_address"]["text"],
            },
        )
        self._checkout.previewed(pending)
        self._vault.put(
            self._start.conversation_id,
            pending.preview_ref,
            data["confirmation_id"],
            pending.expires_at,
        )
        return ToolOutcome(ok=True)

    async def _present(self) -> None:
        """Show the preview. Only from here on can the user approve it."""
        pending = self._checkout.pending
        assert pending is not None  # noqa: S101
        await self._ask_for_approval(pending, "order")
        await self._say(prompts.preview_text(pending, self._context.language))
        self._checkout.presented()

    async def _ask_for_approval(
        self, pending: PendingApproval, step: Literal["order", "high_value"]
    ) -> None:
        self._payload = {"kind": "confirmation_request", "step": step, "total": pending.total}
        await self._emit("confirmation_request", confirmation_request(pending, step))

    # ------------------------------------------------------------------
    # The model loop
    # ------------------------------------------------------------------

    async def _understand(self) -> None:
        pending = self._checkout.pending
        if pending is not None:
            pending.question_open = False  # the model speaks next, so "yes" is ambiguous
        await self._use_limits(read_limits(self._message, self._context.limits))
        if self._llm is None:
            raise LlmError("llm_unavailable")
        try:
            with anyio.fail_after(self._settings.agent_turn_timeout_seconds):
                await self._model_loop(self._llm)
        except TimeoutError:
            raise LlmError("llm_timeout") from None

    async def _use_limits(self, limits: RequestLimits) -> None:
        if limits != self._context.limits:
            self._context.limits = limits
            await self._reset_approval("limits_changed")

    async def _model_loop(self, llm: Llm) -> None:
        declared = tools.declarations(await self._mcp.list_tools())
        messages = self._history()
        failures: dict[str, int] = {}
        useless = 0
        for step in range(self._settings.agent_max_steps):
            last_step = step == self._settings.agent_max_steps - 1
            reply = await self._ask_model(llm, messages, declared, allow_tools=not last_step)
            if not reply.calls:
                if reply.text.strip():
                    tools.order_as_listed(self._context, reply.text)
                    await self._correct_false_claim(reply.text)
                    return
                # An empty or garbled answer. Ask again, but not for ever: each
                # try costs tokens, and the same request often fails the same way.
                useless += 1
                if last_step or useless > MAX_USELESS_REPLIES or reply.finish == "length":
                    break
                messages.append({"role": "user", "content": prompts.TRY_AGAIN})
                continue
            messages.append(_as_message(reply))
            for number, call in enumerate(reply.calls):
                if number >= MAX_CALLS_PER_STEP or last_step:
                    outcome = ToolOutcome.refused("too_many_calls", "Too many calls at once.")
                    response = _error_response(outcome)
                else:
                    response = await self._run_call(call, f"{step}-{number}", failures)
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.id,
                        "content": json.dumps(
                            response, ensure_ascii=False, default=str, separators=(",", ":")
                        ),
                    }
                )
            if sum(failures.values()) >= MAX_FAILURES:
                break
        await self._trouble("agent_gave_up")

    def _history(self) -> list[Message]:
        """Earlier messages as plain text, then this message with its context.

        Old tool results are not replayed. What still matters of them (cart,
        shown dishes, limits) is in the context, fresh.
        """
        messages: list[Message] = []
        for role, content, payload in self._start.history:
            if role is MessageRole.ASSISTANT and (payload or {}).get("kind"):
                # The preview text holds the delivery address: not for the model.
                content = "[The app showed the order preview and asked for approval.]"
            if content.strip():
                name = "user" if role is MessageRole.USER else "assistant"
                messages.append({"role": name, "content": content[:MAX_HISTORY_CHARS]})
        facts = prompts.turn_context(
            self._context,
            self._checkout.state,
            tools.compact_cart(self._cart),
            self._start.profile,
            self._clock(),
        )
        language = prompts.LANGUAGE_NAMES[self._context.language]
        text = f"{facts}\n\n[USER MESSAGE]\n{self._message}\n\n[ANSWER IN: {language}]"
        return [*messages, {"role": "user", "content": text}]

    async def _ask_model(
        self,
        llm: Llm,
        messages: list[Message],
        declared: list[ToolDefinition],
        allow_tools: bool,
    ) -> _ModelReply:
        reply = _ModelReply()
        self._model_calls += 1
        stream = llm.stream(
            system=prompts.SYSTEM_PROMPT,
            messages=messages,
            tools=declared,
            allow_tools=allow_tools,
        )
        try:
            async for chunk in stream:
                await self._read_chunk(chunk, reply)
        finally:
            if reply.text:  # also what arrived before a failure
                self._text.append(reply.text)
        return reply

    async def _read_chunk(self, chunk: Chunk, reply: _ModelReply) -> None:
        self._input_tokens += chunk.input_tokens
        self._output_tokens += chunk.output_tokens
        reply.calls.extend(chunk.calls)
        reply.finish = chunk.finish or reply.finish
        if chunk.text:
            await self._emit_text(chunk.text, new_block=not reply.text)
            reply.text += chunk.text

    async def _run_call(
        self, call: ToolCall, number: str, failures: dict[str, int]
    ) -> dict[str, Any]:
        """Check and run one call the model asked for; the answer it gets back."""
        name, raw = call.name, call.arguments
        fingerprint = name + json.dumps(raw, sort_keys=True, default=str)
        if failures.get(fingerprint, 0) >= 2:
            outcome = ToolOutcome.refused(
                "repeated_call", "This exact call already failed twice. Do something else."
            )
            failures[fingerprint] += 1
            return _error_response(outcome)

        try:
            if name == tools.ASK:
                await self._clarify(parse(tools.AskArgs, raw))
            if name == tools.SET_LIMITS:
                return await self._set_limits(raw)
            arguments = tools.prepare_call(
                name,
                raw,
                self._context,
                self._cart,
                self._message,
                f"agent-{self._turn_id}-{number}",
            )
        except AppError as exc:
            outcome = ToolOutcome.refused(exc.code, exc.message)
            if name in tools.MCP_ALLOWLIST or name == tools.SET_LIMITS:
                call_id = await self._announce(name, {})
                await self._report(call_id, name, {}, outcome)
            else:
                logger.warning("agent refused a tool call", extra={"reason": exc.code})
            failures[fingerprint] = failures.get(fingerprint, 0) + 1
            return _error_response(outcome, exc.details)

        shown = {k: v for k, v in arguments.items() if k != "idempotency_key"}
        call_id = await self._announce(name, shown)
        outcome = await self._mcp.call(name, arguments)
        if name == "preview_order":
            outcome = self._accept_preview(outcome)
        await self._report(call_id, name, shown, outcome)
        if not outcome.ok:
            failures[fingerprint] = failures.get(fingerprint, 0) + 1
            return _error_response(outcome)
        if name == "preview_order":
            await self._present()
            raise _EndTurn
        return await self._use_result(name, outcome.data)

    async def _use_result(self, name: str, data: dict[str, Any]) -> dict[str, Any]:
        tools.remember_dishes(self._context, name, data)
        result = tools.for_model(name, data)
        if name in tools.CART_CHANGES or name == "view_cart":
            self._cart = data
            if name in tools.CART_CHANGES:
                await self._reset_approval("cart_changed")
            await self._emit("cart", tools.compact_cart(data))
            problems = cart_problems(data, self._context.limits)
            if problems:
                result["breaks_request_limits"] = problems
        return {"result": result}

    async def _clarify(self, args: tools.AskArgs) -> None:
        options = [o.strip()[:80] for o in args.options if o.strip()]
        await self._emit("clarification", {"question": args.question, "options": options})
        await self._say(args.question)
        raise _EndTurn

    async def _set_limits(self, raw: dict[str, Any]) -> dict[str, Any]:
        args = parse(SetRequestLimitsArgs, tools.clean_arguments(raw))
        await self._use_limits(change_limits(args, self._context.limits, self._message))
        limits = self._context.limits.model_dump(mode="json", exclude_none=True)
        call_id = await self._announce(tools.SET_LIMITS, limits)
        await self._report(call_id, tools.SET_LIMITS, limits, ToolOutcome(ok=True))
        return {"result": {"request_limits": limits}}

    async def _correct_false_claim(self, text: str) -> None:
        if self._context.last_order_reference is None and _CLAIMS_ORDER.search(text):
            logger.warning("the model claimed an order that does not exist")
            await self._say(prompts.say("not_placed_note", self._context.language))

    # ------------------------------------------------------------------
    # Events
    # ------------------------------------------------------------------

    async def _say(self, text: str) -> None:
        self._text.append(text)
        await self._emit_text(text, new_block=True)

    async def _emit_text(self, text: str, new_block: bool) -> None:
        separator = "\n\n" if new_block and self._spoke else ""
        self._spoke = True
        await self._emit("text", {"delta": separator + text})

    async def _announce(self, name: str, arguments: dict[str, Any]) -> str:
        self._tool_calls += 1
        call_id = f"call-{self._tool_calls}"
        event = {"id": call_id, "tool": name, "label": tools.LABELS[name], "arguments": arguments}
        await self._emit("tool_call", event)
        return call_id

    async def _report(
        self, call_id: str, name: str, arguments: dict[str, Any], outcome: ToolOutcome
    ) -> None:
        if not outcome.ok:
            summary = outcome.message
        elif name == tools.SET_LIMITS:
            summary = "Limits saved for this request"
        else:
            summary = tools.summary(name, outcome.data)
        event = {
            "id": call_id,
            "tool": name,
            "ok": outcome.ok,
            "summary": summary,
            "error_code": outcome.code or None,
        }
        await self._emit("tool_result", event)
        trace = {"arguments": arguments, "ok": outcome.ok, "error_code": outcome.code or None}
        self._messages.append(
            NewMessage(MessageRole.TOOL, summary, tool_name=name, tool_payload=trace)
        )

    async def _error(self, code: str, message_key: str, **values: Any) -> None:
        message = prompts.say(message_key, self._context.language, **values)
        await self._emit("error", {"code": code, "message": message, "retryable": True})
        await self._say(message)

    async def _trouble(self, code: str) -> None:
        await self._error(code, "trouble")


def confirmation_request(
    pending: PendingApproval, step: Literal["order", "high_value"]
) -> dict[str, Any]:
    """What the browser needs to draw the Confirm button. No confirmation id."""
    return {
        "step": step,
        "preview_ref": pending.preview_ref,
        "total": pending.total,
        "requires_second_approval": pending.high_value,
        "expires_at": pending.expires_at.isoformat(),
        **pending.summary,
    }


def _as_message(reply: _ModelReply) -> Message:
    """The model's own turn, as the API wants it back with the tool results."""
    calls = [
        {
            "id": c.id,
            "type": "function",
            "function": {"name": c.name, "arguments": json.dumps(c.arguments, ensure_ascii=False)},
        }
        for c in reply.calls
    ]
    return {"role": "assistant", "content": reply.text or None, "tool_calls": calls}


def _error_response(outcome: ToolOutcome, details: list[Any] | None = None) -> dict[str, Any]:
    error: dict[str, Any] = {"code": outcome.code, "message": outcome.message}
    if details:
        error["details"] = details
    return {"error": error}
