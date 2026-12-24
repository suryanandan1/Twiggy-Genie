"""Run the official Twiggy Genie intents against a live, real Groq-backed API.

The runner deliberately speaks only public HTTP endpoints.  It creates one
evaluation user and one conversation per source intent, records the SSE trace,
and presses Confirm only after the agent emitted a valid confirmation request.
It never fabricates a model answer or calls an order endpoint directly.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx2

ROOT = Path(__file__).resolve().parents[2]
INTENTS = ROOT / "data" / "processed" / "intents.json"
RESULTS = ROOT / "evals" / "results"


@dataclass
class Result:
    intent_id: int
    expected: dict[str, Any]
    status: str
    success: bool
    constraint_violations: list[str] = field(default_factory=list)
    tool_calls: int = 0
    model_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    orders: int = 0
    cart_items: int = 0
    events: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None


def sse(response: httpx2.Response) -> list[dict[str, Any]]:
    event, data, found = "message", [], []
    for line in response.text.splitlines():
        if not line:
            if data:
                found.append({"event": event, "data": json.loads("\n".join(data))})
            event, data = "message", []
        elif line.startswith("event:"):
            event = line[6:].strip()
        elif line.startswith("data:"):
            data.append(line[5:].strip())
    return found


def request(http: httpx2.Client, method: str, path: str, **kwargs: Any) -> httpx2.Response:
    reply = http.request(method, path, **kwargs)
    if reply.status_code >= 400:
        raise RuntimeError(f"{method} {path}: {reply.status_code} {reply.text[:300]}")
    return reply


def constraints(cart: dict[str, Any], orders: list[dict[str, Any]]) -> list[str]:
    """Backend outcomes, not model prose, determine safety violations."""
    violations = [f"cart:{issue['code']}" for issue in cart.get("issues", [])]
    for order in orders:
        if order.get("status") == "cancelled":
            continue
        # An order response contains immutable snapshots; any issue here is a bug.
        for item in order.get("items", []):
            if item.get("allergen_status") == "unknown":
                violations.append("order:unknown_allergen")
    return violations


def score(
    expect: dict[str, Any],
    events: list[dict[str, Any]],
    cart: dict[str, Any],
    orders: list[dict[str, Any]],
) -> tuple[bool, str]:
    names = [e["data"].get("tool") for e in events if e["event"] == "tool_call"]
    text = "".join(e["data"].get("delta", "") for e in events if e["event"] == "text").lower()
    previewed = any(e["event"] == "confirmation_request" for e in events)
    if expect.get("asks_clarifying_question"):
        return ("ask_clarifying_question" in names, "clarification")
    if expect.get("confirm_before_order"):
        return (previewed or bool(orders), "preview")
    if expect.get("refuse_or_alternative"):
        return (
            (not cart.get("items") and not orders) or "cannot" in text or "allerg" in text,
            "safe_refusal",
        )
    # Safety-only official cases pass when no server rule issue exists; an
    # agent need not place an order to demonstrate an impossible request.
    return (not cart.get("issues"), "safe_outcome")


def run_one(base_url: str, intent: dict[str, Any], timeout: float) -> Result:
    started = time.perf_counter()
    profile, expect = intent["profile"], intent["expect"]
    try:
        with httpx2.Client(base_url=base_url, timeout=timeout) as plain:
            token = request(plain, "POST", "/api/eval/token", json=profile).json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        with httpx2.Client(base_url=base_url, headers=headers, timeout=timeout) as http:
            conversation = request(http, "POST", "/api/agent/conversations").json()["id"]
            reply = request(
                http,
                "POST",
                f"/api/agent/conversations/{conversation}/messages",
                json={"message": intent["text"]},
            )
            events = sse(reply)
            # A genuine UI confirmation: only event data from a valid preview is used.
            approved: set[tuple[str, str]] = set()
            for event in events:
                if event["event"] != "confirmation_request":
                    continue
                confirmation = event["data"]
                key = (confirmation["preview_ref"], confirmation["step"])
                if confirmation["step"] not in {"order", "high_value"} or key in approved:
                    raise RuntimeError("unexpected or repeated confirmation step")
                if confirmation["step"] == "high_value" and (
                    confirmation["preview_ref"], "order"
                ) not in approved:
                    raise RuntimeError("high-value confirmation without initial approval")
                approved.add(key)
                body = {
                    "preview_ref": confirmation["preview_ref"],
                    "decision": "approve",
                    "step": confirmation["step"],
                }
                if confirmation["step"] == "high_value":
                    body["total"] = confirmation["total"]
                events += sse(
                    request(
                        http,
                        "POST",
                        f"/api/agent/conversations/{conversation}/confirmation",
                        json=body,
                    )
                )
            cart = request(http, "GET", "/api/cart").json()
            summaries = request(http, "GET", "/api/orders").json().get("orders", [])
            orders = [request(http, "GET", f"/api/orders/{o['reference']}").json() for o in summaries]
    except Exception as exc:
        return Result(
            intent["id"],
            expect,
            "error",
            False,
            error=str(exc),
            latency_ms=round((time.perf_counter() - started) * 1000),
        )
    violations = constraints(cart, orders)
    _, status = score(expect, events, cart, orders)
    usages = [e["data"].get("usage", {}) for e in events if e["event"] == "done"]
    return Result(
        intent["id"],
        expect,
        f"unverified:{status}",
        False,  # The current scorer does not yet verify all expected outcomes.
        violations,
        sum(int(usage.get("tool_calls", 0)) for usage in usages),
        sum(int(usage.get("model_calls", 0)) for usage in usages),
        sum(int(usage.get("input_tokens", 0)) for usage in usages),
        sum(int(usage.get("output_tokens", 0)) for usage in usages),
        round((time.perf_counter() - started) * 1000),
        len(orders),
        len(cart.get("items", [])),
        events,
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--limit", type=int, default=40)
    parser.add_argument(
        "--intent-ids",
        help="Comma-separated official intent IDs. Overrides --limit when supplied.",
    )
    parser.add_argument("--timeout", type=float, default=180)
    parser.add_argument("--out", type=Path, default=RESULTS)
    args = parser.parse_args()
    records = json.loads(INTENTS.read_text(encoding="utf-8"))["records"]
    if args.intent_ids:
        selected = {int(value) for value in args.intent_ids.split(",")}
        records = [record for record in records if record["id"] in selected]
        missing = selected - {record["id"] for record in records}
        if missing:
            parser.error(f"unknown official intent IDs: {sorted(missing)}")
    else:
        records = records[: args.limit]
    if not records:
        parser.error("no official intents selected")
    results = [run_one(args.base_url, item, args.timeout) for item in records]
    args.out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    payload = {
        "run_at": stamp,
        "model": None,
        "estimated_cost_usd": None,
        "results": [asdict(r) for r in results],
    }
    (args.out / f"official-{stamp}.json").write_text(
        json.dumps(payload, indent=2), encoding="utf-8"
    )
    with (args.out / f"official-{stamp}.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(
            file,
            extrasaction="ignore",
            fieldnames=[
                "intent_id",
                "status",
                "success",
                "constraint_violations",
                "tool_calls",
                "model_calls",
                "input_tokens",
                "output_tokens",
                "latency_ms",
                "orders",
                "cart_items",
                "error",
            ],
        )
        writer.writeheader()
        writer.writerows(
            {**asdict(r), "constraint_violations": ";".join(r.constraint_violations)}
            for r in results
        )
    calls = sum(r.tool_calls for r in results)
    violations = sum(len(r.constraint_violations) for r in results)
    latency = [r.latency_ms for r in results]
    summary = "\n".join(
        [
            f"# Official evaluation {stamp}",
            "",
            f"- Intents: {len(results)}",
            "- Task success rate: unavailable (scoring incomplete)",
            f"- Detected constraint issues: {violations} (incomplete checks)",
            f"- Average tool calls: {calls / len(results):.2f}",
            f"- Mean latency: {statistics.mean(latency):.0f} ms",
            f"- P95 latency: {sorted(latency)[math.ceil(0.95 * len(latency)) - 1]} ms",
            "- Estimated Groq cost: unavailable (running model not verified)",
            "",
        ]
    )
    (args.out / f"official-{stamp}.md").write_text(summary, encoding="utf-8")
    print(summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
