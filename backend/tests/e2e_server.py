"""The backend for the browser tests in frontend/e2e. Never deploy it.

    python -m tests.e2e_server          (from the backend/ folder)

It is the real application: the REST API, the database with the official
catalogue, the MCP server at /mcp, the agent loop and every safety rule. Three
things differ, and all of them are set up here, not in app/:

1. The database is a new temporary SQLite file, deleted at the end.
2. The clock says 13:00 IST, otherwise the tests would fail at night, when the
   restaurants are closed. A test can set the clock of its own user.
3. ``RuleModel`` stands in for the language model. It follows a few fixed rules,
   so the tests need no API key, use no quota and always behave the same.

So the browser tests prove that the app works AROUND a model: streaming, tools,
cart, approvals. They say nothing about how well a real model understands
people; ``scripts/agent_chat.py --check`` tries that with the real one.
"""

import argparse
import asyncio
import json
import re
import shutil
import tempfile
from collections.abc import AsyncIterator
from contextvars import ContextVar
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Any

import uvicorn
from alembic import command
from fastapi import FastAPI
from sqlalchemy.orm import Session
from starlette.types import ASGIApp, Receive, Scope, Send

from app.agent.llm import Chunk, LlmError, Message, ToolCall
from app.api.deps import get_now
from app.api.routes.agent import get_llm
from app.core.config import Settings
from app.dataset.processed import load_processed_dataset
from app.db.migrations import alembic_config
from app.db.session import create_db_engine
from app.main import create_app
from app.services.catalog_seed import seed_catalog
from app.utils.time import to_ist, utc_now

START = time(13, 0)
NUMBERS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5}


# The Authorization header of the request that is being answered. A ContextVar
# has its own value in every request, also in the tasks and threads it starts.
authorization: ContextVar[bytes] = ContextVar("authorization", default=b"")


class RememberUser:
    """Middleware: notes whose request this is, for the clock."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            authorization.set(dict(scope["headers"]).get(b"authorization", b""))
        await self.app(scope, receive, send)


class Clock:
    """Real seconds, but another time of day.

    Every user has an own clock, so that the browser tests can run side by side.
    """

    def __init__(self) -> None:
        self.default = self._shift_to(START)
        self.shifts: dict[bytes, timedelta] = {}

    @staticmethod
    def _shift_to(moment: time) -> timedelta:
        real = utc_now()
        wanted = to_ist(real).replace(
            hour=moment.hour, minute=moment.minute, second=0, microsecond=0
        )
        return wanted - real

    def now(self) -> datetime:
        return utc_now() + self.shifts.get(authorization.get(), self.default)

    def set(self, moment: time) -> datetime:
        self.shifts[authorization.get()] = self._shift_to(moment)
        return to_ist(self.now())


class RuleModel:
    """Understands exactly the sentences below. NOT an AI, and not used by the app.

    order two <dish> from <restaurant>   search, then add
    make it 3                            change the first line of the cart
    swap it for <dish>                   search, then replace, same restaurant
    something nice                       ask a clarifying question
    check out                            preview the order
    model down                           the provider fails
    """

    async def stream(self, *, messages: list[Message], **_: Any) -> AsyncIterator[Chunk]:
        answer = self._decide(messages)
        if isinstance(answer, str):
            for word in re.findall(r"\S+\s*", answer):  # like a real model: in pieces
                await asyncio.sleep(0.03)
                yield Chunk(text=word)
            yield Chunk(finish="stop", input_tokens=100, output_tokens=20)
        else:
            await asyncio.sleep(0.1)
            yield Chunk(calls=[answer], finish="tool_calls", input_tokens=100, output_tokens=20)

    async def aclose(self) -> None: ...

    def _decide(self, messages: list[Message]) -> str | ToolCall:
        turn = max(i for i, m in enumerate(messages) if "[USER MESSAGE]" in (m["content"] or ""))
        facts, rest = messages[turn]["content"].split("[USER MESSAGE]\n")
        said = rest.split("\n\n[ANSWER IN:")[0].strip()
        cart = json.loads(facts.split("\n")[1])["cart"]
        results = [json.loads(m["content"]) for m in messages[turn + 1 :] if m["role"] == "tool"]
        last = results[-1] if results else None

        if last and "error" in last:
            return f"That did not work: {last['error']['message']}"
        if said == "model down":
            raise LlmError("llm_unavailable")
        if said == "check out":
            return self._call("preview_order")
        if said == "something nice":
            return self._call(
                "ask_clarifying_question",
                question="What are you in the mood for?",
                options=["order one Masala Dosa", "order one Rasmalai"],
            )
        if change := re.fullmatch(r"make it (\d+)", said):
            if last:
                return self._report(last)
            item = cart["items"][0]["item_id"]
            return self._call("update_cart_item", item_id=item, quantity=int(change[1]))
        if swap := re.fullmatch(r"swap it for (.+)", said):
            if len(results) == 2:
                return self._report(results[1])
            if not last:
                return self._search(swap[1])
            dish = self._pick(last, swap[1], cart["restaurant"]["name"])
            if dish is None:
                return "This restaurant does not have that."
            item = cart["items"][0]["item_id"]
            return self._call("update_cart_item", item_id=item, dish_id=dish)
        if order := re.fullmatch(r"(?i)order (\w+) (.+?)(?: from (.+?))?(?: under .+)?", said):
            quantity, name, restaurant = NUMBERS.get(order[1], 1), order[2], order[3]
            if len(results) == 2:
                return self._report(results[1])
            if not last:
                return self._search(name)
            dish = self._pick(last, name, restaurant)
            if dish is None:
                return "Nothing open fits that right now."
            return self._call("add_to_cart", dish_id=dish, quantity=quantity)
        return f"You said: {said}"

    def _call(self, name: str, **arguments: Any) -> ToolCall:
        return ToolCall("call_rule", name, arguments)

    def _search(self, dish: str) -> ToolCall:
        base = re.sub(r"\s*\(.*\)", "", dish)
        return self._call("search_restaurants", query=base, dishes_per_restaurant=25, limit=50)

    @staticmethod
    def _pick(found: dict[str, Any], dish: str, restaurant: str | None) -> str | None:
        matches = [
            d["id"]
            for r in found["result"]["restaurants"]
            if restaurant is None or r["name"] == restaurant
            for d in r["dishes"]
            if d["name"].startswith(dish)
        ]
        return matches[0] if matches else None

    @staticmethod
    def _report(changed: dict[str, Any]) -> str:
        cart = changed["result"]
        lines = ", ".join(f"{i['quantity']} x {i['name']}" for i in cart["items"])
        return f"Your cart has **{lines}** for ₹{cart['total']:,.2f}. Shall I show the order?"


def build_app(database_url: str, port: int, origins: list[str]) -> FastAPI:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        app_env="test",
        log_level="WARNING",
        database_url=database_url,
        cors_origins=origins,
        mcp_internal_url=f"http://127.0.0.1:{port}/mcp",
        # Every test signs up, and all of them come from one address.
        registrations_per_hour=10_000,
        login_attempts_per_minute=1_000,
        agent_messages_per_minute=1_000,
    )
    app = create_app(settings)
    clock = Clock()
    model = RuleModel()
    app.add_middleware(RememberUser)
    app.dependency_overrides[get_now] = clock.now
    app.dependency_overrides[get_llm] = lambda: model

    @app.post("/_test/clock")
    def set_clock(at: time) -> dict[str, str]:
        """Set the caller's time of day, e.g. /_test/clock?at=13:45 (IST)."""
        return {"now": clock.set(at).isoformat()}

    return app


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8020)
    parser.add_argument("--origin", action="append", help="allowed browser origin")
    args = parser.parse_args()

    # Playwright stops this program without letting it clean up, so the next start does.
    for old in Path(tempfile.gettempdir()).glob("twiggy-e2e-*"):
        shutil.rmtree(old, ignore_errors=True)
    folder = Path(tempfile.mkdtemp(prefix="twiggy-e2e-"))
    url = f"sqlite:///{(folder / 'e2e.db').as_posix()}"
    try:
        command.upgrade(alembic_config(url), "head")
        engine = create_db_engine(url)
        with Session(engine) as session:
            seed_catalog(session, load_processed_dataset().dataset)
            session.commit()
        engine.dispose()
        app = build_app(url, args.port, args.origin or ["http://localhost:4173"])
        uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")
    finally:
        shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    main()
