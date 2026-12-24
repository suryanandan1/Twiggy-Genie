"""Helpers for the Phase 8 agent tests.

``ScriptedLlm`` stands in for the language model, and only for it: it plays back the
model's side of a conversation, including the behaviour of a confused or
hijacked model, which a real one cannot be told to show on demand. The rest is
real: HTTP, SSE, the agent, the MCP client and server, the services, the
database.
"""

import itertools
import json
import socket
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

import httpx2

from app.agent.llm import Chunk, Message, ToolCall
from app.api.deps import get_now
from app.api.routes.agent import get_llm
from app.core.config import Settings
from app.main import create_app
from tests.api_support import bearer
from tests.cart_support import shopper
from tests.catalog_support import AT_LUNCH

_ids = itertools.count(1)

Step = Any  # str | Chunk | ToolCall | list[ToolCall] | Exception | Callable[[list[Message]], Step]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def call(name: str, **args: Any) -> ToolCall:
    return ToolCall(f"call_{next(_ids)}", name, args)


@dataclass
class ScriptedLlm:
    steps: list[Step] = field(default_factory=list)
    requests: list[dict[str, Any]] = field(default_factory=list)

    async def stream(self, **request: Any) -> AsyncIterator[Chunk]:
        self.requests.append({**request, "messages": list(request["messages"])})
        if not self.steps:
            raise AssertionError("the script has no more steps: an unexpected model call")
        step = self.steps.pop(0)
        if callable(step):
            step = step(request["messages"])
        if hasattr(step, "__await__"):
            step = await step
        if isinstance(step, Exception):
            raise step
        if isinstance(step, Chunk):
            yield step
            return
        if isinstance(step, str):
            yield Chunk(text=step, finish="stop")
        else:
            calls = step if isinstance(step, list) else [step]
            yield Chunk(calls=calls, finish="tool_calls")
        yield Chunk(input_tokens=100, output_tokens=15)

    async def aclose(self) -> None: ...

    def last_answers(self) -> list[dict[str, Any]]:
        """The tool results the model was given in its latest request."""
        messages: list[Message] = self.requests[-1]["messages"]
        last_turn = max(i for i, m in enumerate(messages) if m["role"] == "assistant")
        return [json.loads(m["content"]) for m in messages[last_turn + 1 :]]

    def context(self, request: int = -1) -> dict[str, Any]:
        """The app context JSON in front of the user's message."""
        for message in reversed(self.requests[request]["messages"]):
            content = message["content"] or ""
            if content.startswith("[APP CONTEXT"):
                return json.loads(content.split("\n")[1])
        raise AssertionError("no context sent")


@dataclass
class Reply:
    """The parsed event stream of one turn."""

    events: list[tuple[str, dict[str, Any]]]
    raw: str

    def all(self, name: str) -> list[dict[str, Any]]:
        return [data for event, data in self.events if event == name]

    def one(self, name: str) -> dict[str, Any]:
        [data] = self.all(name)
        return data

    @property
    def text(self) -> str:
        return "".join(data["delta"] for data in self.all("text"))

    @property
    def state(self) -> str:
        return self.one("done")["state"]

    @property
    def tools(self) -> list[tuple[str, str | None]]:
        """(tool, error code or None) in order."""
        return [(e["tool"], e["error_code"]) for e in self.all("tool_result")]


def parse_sse(raw: str) -> Reply:
    events = []
    for block in raw.split("\n\n"):
        if not block or block.startswith(":"):
            continue
        event, data = block.split("\n")
        events.append((event.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return Reply(events, raw)


class AgentLab:
    http: httpx2.Client

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.llm = ScriptedLlm()
        self.app = create_app(settings)
        self.app.dependency_overrides[get_llm] = lambda: self.llm
        self.set_now(AT_LUNCH)

    def set_now(self, moment: Any) -> None:
        self.app.dependency_overrides[get_now] = lambda: moment

    def user(self, **profile: Any) -> "Chat":
        return Chat(self, shopper(self.http, **profile))  # type: ignore[arg-type]


class Chat:
    """One user in one conversation."""

    def __init__(self, lab: AgentLab, token: str) -> None:
        self.lab = lab
        self.token = token
        self.id = self.new_conversation()

    def new_conversation(self) -> str:
        response = self.request("POST", "/api/agent/conversations")
        assert response.status_code == 201, response.text
        return response.json()["id"]

    def request(self, method: str, path: str, **options: Any) -> httpx2.Response:
        return self.lab.http.request(method, path, headers=bearer(self.token), **options)

    def post(self, message: str) -> httpx2.Response:
        path = f"/api/agent/conversations/{self.id}/messages"
        return self.request("POST", path, json={"message": message})

    def say(self, message: str, *steps: Step) -> Reply:
        """Send a message while the model follows ``steps`` (all must be used)."""
        self.lab.llm.steps = list(steps)
        response = self.post(message)
        assert response.status_code == 200, response.text
        assert self.lab.llm.steps == [], "the model was asked fewer times than expected"
        return parse_sse(response.text)

    def press(self, **body: Any) -> Reply:
        self.lab.llm.steps = []
        path = f"/api/agent/conversations/{self.id}/confirmation"
        response = self.request("POST", path, json=body)
        assert response.status_code == 200, response.text
        return parse_sse(response.text)

    def detail(self) -> dict[str, Any]:
        response = self.request("GET", f"/api/agent/conversations/{self.id}")
        assert response.status_code == 200, response.text
        return response.json()

    def cart(self) -> dict[str, Any]:
        return self.request("GET", "/api/cart").json()

    def orders(self) -> list[dict[str, Any]]:
        return self.request("GET", "/api/orders").json()["orders"]

    def find(self, query: str | None = None) -> Reply:
        """Let the model search, so that dishes count as shown."""
        search = call("search_restaurants", dishes_per_restaurant=25)
        if query:
            search.arguments["query"] = query
        return self.say("show me what you have", search, "Here are some dishes.")

    def add(self, dish_id: str, quantity: int = 1) -> Reply:
        """Search, then add: the state most tests start from."""
        self.find()
        add = call("add_to_cart", dish_id=dish_id, quantity=quantity)
        return self.say("add that one", add, "Added.")

    def preview(self, message: str = "order it, thanks a lot") -> Reply:
        return self.say(message, call("preview_order"))
