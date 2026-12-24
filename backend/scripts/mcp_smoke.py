"""Check a running Twiggy Genie server the way an external AI client uses it.

    python scripts/mcp_smoke.py                                  # local server
    python scripts/mcp_smoke.py https://your-host.example        # deployed

It gets a token for a FRESH evaluation user, connects to /mcp with the
official MCP client over Streamable HTTP, and calls the eight required tools:
search, menu, add, view, preview, place, track, cancel. The order is simulated
and is cancelled at the end. Starting this script is the consent for that one
test order; a real client must ask its user after the preview.

Exit code: 0 all good, 1 something failed, 2 nothing can be ordered right now
(for example at night, when restaurants are closed).
"""

import argparse
import asyncio
import json
import sys
from typing import Any

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp_types import CallToolResult

REQUIRED = {
    "search_restaurants", "get_menu", "add_to_cart", "view_cart",
    "preview_order", "place_order", "track_order", "cancel_order",
}  # fmt: skip
PROFILE = {"diet": "veg", "allergens": ["peanuts"], "city": "Bengaluru", "budget": 1000}


class SmokeError(Exception):
    pass


def check(condition: bool, message: str) -> None:
    if not condition:
        raise SmokeError(message)
    print(f"  ok   {message}")


def error_code(result: CallToolResult) -> str | None:
    return json.loads(result.content[0].text)["error"]["code"] if result.is_error else None


async def smoke(base_url: str) -> int:
    url = f"{base_url}/mcp"
    async with httpx2.AsyncClient(timeout=60) as http:
        reply = await http.post(url, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        check(reply.status_code == 401, "no token: refused with 401")
        reply = await http.post(f"{base_url}/api/eval/token", json=PROFILE)
        check(reply.status_code == 200, "evaluation token issued")
        check(list(reply.json()) == ["token"], 'the reply is exactly {"token": ...}')
        http.headers["Authorization"] = f"Bearer {reply.json()['token']}"

        async with Client(streamable_http_client(url, http_client=http)) as client:
            print(f"  ..   connected, MCP protocol {client.protocol_version}")

            async def call(tool: str, **arguments: Any) -> dict[str, Any]:
                result = await client.call_tool(tool, arguments)
                check(not result.is_error, f"{tool} {error_code(result) or ''}".rstrip())
                return result.structured_content or {}

            names = {tool.name for tool in (await client.list_tools()).tools}
            check(names >= REQUIRED, f"tools/list: {len(names)} tools, all 8 required ones")

            found = await call("search_restaurants", max_price=400)
            if not found["items"]:
                print(
                    "  stop no restaurant can take an order now:", found["applied_filters"]["notes"]
                )
                return 2
            restaurant = found["items"][0]
            await call("get_menu", restaurant_id=restaurant["id"])
            await call("add_to_cart", dish_id=restaurant["matching_dishes"][0]["id"])
            await call("view_cart")
            confirmation = (await call("preview_order"))["confirmation_id"]
            order = await call("place_order", confirmation_id=confirmation)
            replay = await client.call_tool("place_order", {"confirmation_id": confirmation})
            check(
                error_code(replay) == "confirmation_already_used",
                "the same confirmation id is refused the second time",
            )
            await call("track_order", order_reference=order["reference"])
            cancelled = await call("cancel_order", order_reference=order["reference"])
            check(cancelled["status"] == "cancelled", f"order {order['reference']} cancelled")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke-test a running Twiggy Genie MCP server.")
    parser.add_argument("base_url", nargs="?", default="http://localhost:8000")
    base_url = parser.parse_args().base_url.rstrip("/").removesuffix("/mcp")
    print(f"MCP smoke test: {base_url}/mcp")
    try:
        code = asyncio.run(smoke(base_url))
    except (SmokeError, httpx2.HTTPError) as error:
        print(f"  FAIL {error or type(error).__name__}")
        return 1
    print({0: "All checks passed.", 2: "Incomplete: nothing could be ordered."}[code])
    return code


if __name__ == "__main__":
    sys.exit(main())
