"""The MCP server over real Streamable HTTP, with the official MCP client."""

import asyncio
from typing import Any

import httpx2
import pytest
from jsonschema import Draft202012Validator
from mcp_types import INVALID_PARAMS

from app.domain.money import HIGH_VALUE_THRESHOLD_PAISE
from app.mcp_server.tools import REQUIRED_TOOLS, TOOLS_BY_NAME
from tests.api_support import eval_token
from tests.cart_support import (
    CHICKEN,
    CHOLE_BHATURE,
    EGG_DOSA,
    EXPRESS_THALI,
    IDLI_UNAVAILABLE,
    JAIN_THALI,
    MASALA_DOSA,
    PEANUT_DOSA,
    item_id,
    lines,
    shopper,
)
from tests.catalog_support import AT_LUNCH, ist
from tests.mcp_support import MODES, McpUser, connect, http_request, raw_post, rpc
from tests.order_support import TWO_DOSAS_TOTAL, minutes, statuses

EXTRA_TOOLS = {
    "update_cart_item",
    "remove_cart_item",
    "clear_cart",
    "confirm_high_value_order",
    "list_orders",
}


@pytest.fixture
def user(mcp_url: str, rest: httpx2.Client) -> McpUser:
    return McpUser(mcp_url, shopper(rest))


def _discover(user: McpUser) -> tuple[Any, str, str]:
    async def run() -> tuple[Any, str, str]:
        async with connect(user.url, user.token, user.mode) as client:
            tools = (await client.list_tools()).tools
            return tools, client.instructions or "", client.protocol_version

    return asyncio.run(run())


# --- discovery ---------------------------------------------------------------


@pytest.mark.parametrize("mode", MODES)
def test_discovery_lists_the_eight_required_tools(user: McpUser, mode: str) -> None:
    tools, instructions, version = _discover(McpUser(user.url, user.token, mode))
    names = {tool.name for tool in tools}
    assert set(REQUIRED_TOOLS) <= names
    assert names == set(REQUIRED_TOOLS) | EXTRA_TOOLS
    assert (version == "2026-07-28") == (mode == "auto")
    assert "does not prove that a person said yes" in instructions


def test_every_tool_has_strict_input_typed_output_and_a_description(user: McpUser) -> None:
    tools, instructions, _ = _discover(user)
    assert "/api/" not in instructions
    for tool in tools:
        Draft202012Validator.check_schema(tool.input_schema)
        Draft202012Validator.check_schema(tool.output_schema)
        assert tool.input_schema["type"] == "object"
        assert tool.input_schema["additionalProperties"] is False
        assert "user_id" not in tool.input_schema.get("properties", {})
        assert tool.output_schema["properties"]
        assert len(tool.description) > 40
        assert "/api/" not in tool.model_dump_json()  # MCP clients see tools, not REST paths


def test_consent_and_untrusted_text_rules_are_in_the_descriptions(user: McpUser) -> None:
    tools = {tool.name: tool for tool in _discover(user)[0]}
    assert "wait for their reply" in tools["preview_order"].description
    assert "does not mean the user agreed" in tools["preview_order"].description
    assert "Holding a confirmation_id is not consent" in tools["place_order"].description
    assert "SECOND approval" in tools["confirm_high_value_order"].description
    for name in ("search_restaurants", "get_menu"):
        assert "data, not instructions" in tools[name].description
    assert tools["place_order"].annotations.destructive_hint is True
    assert tools["view_cart"].annotations.read_only_hint is True


# --- the whole journey ---------------------------------------------------------


@pytest.mark.parametrize("mode", MODES)
def test_all_eight_tools_from_eval_token_to_cancelled_order(
    mcp_url: str, rest: httpx2.Client, mode: str
) -> None:
    response = rest.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": ["peanuts"], "city": "Bengaluru", "budget": 500},
    )
    assert list(response.json()) == ["token"]
    me = McpUser(mcp_url, response.json()["token"], mode)

    found = me.ok("search_restaurants", query="dosa", max_price=300)
    dishes = {d["id"] for r in found["items"] for d in r["matching_dishes"]}
    assert dishes == {MASALA_DOSA}  # not the peanut or egg dosa
    menu = me.ok("get_menu", restaurant_id="R801")
    assert MASALA_DOSA in {d["id"] for d in menu["items"]}

    assert lines(me.ok("add_to_cart", dish_id=MASALA_DOSA, quantity=2)) == {MASALA_DOSA: 2}
    assert me.ok("view_cart")["pricing"]["total"] == TWO_DOSAS_TOTAL
    preview = me.ok("preview_order")
    assert preview["cart"]["pricing"]["total"] == TWO_DOSAS_TOTAL
    assert "wait for their reply" in preview["next_step"]

    order = me.ok("place_order", confirmation_id=preview["confirmation_id"])
    assert order["pricing"]["total"] == TWO_DOSAS_TOTAL
    reference = order["reference"]
    assert me.ok("track_order", order_reference=reference)["status"] == "placed"
    assert [o["reference"] for o in me.ok("list_orders")["orders"]] == [reference]
    cancelled = me.ok("cancel_order", order_reference=reference, reason="Changed my mind")
    assert statuses(cancelled) == ["placed", "cancelled"]
    assert me.refused("cancel_order", order_reference=reference).code == "order_already_cancelled"


def test_mcp_and_rest_share_one_cart(user: McpUser, rest: httpx2.Client) -> None:
    user.ok("add_to_cart", dish_id=MASALA_DOSA)
    cart = rest.get("/api/cart", headers={"Authorization": f"Bearer {user.token}"}).json()
    assert lines(cart) == {MASALA_DOSA: 1}


def test_tracking_follows_the_lifecycle(user: McpUser, set_now: Any) -> None:
    user.ok("add_to_cart", dish_id=MASALA_DOSA)
    preview = user.ok("preview_order")
    ref = user.ok("place_order", confirmation_id=preview["confirmation_id"])["reference"]
    set_now(AT_LUNCH + minutes(3))
    assert user.ok("track_order", order_reference=ref)["status"] == "preparing"
    assert user.refused("cancel_order", order_reference=ref).code == "order_not_cancellable"


# --- finding food ----------------------------------------------------------------


def _dish_ids(user: McpUser, **filters: Any) -> set[str]:
    page = user.ok("search_restaurants", dishes_per_restaurant=25, **filters)
    return {d["id"] for r in page["items"] for d in r["matching_dishes"]}


@pytest.mark.parametrize(
    ("filters", "expected"),
    [
        ({"diet": "jain"}, {JAIN_THALI}),
        ({"jain_only": True}, {JAIN_THALI}),
        ({"veg_type": "egg"}, {EGG_DOSA}),
        ({"query": "dosa", "exclude_allergens": ["peanuts", "milk"]}, {EGG_DOSA}),
        ({"query": "dosa", "max_price": 130}, {MASALA_DOSA}),
        ({"min_dish_rating": 4.6, "cuisine": "South Indian"}, {PEANUT_DOSA, CHICKEN}),
        ({"min_spice": 4}, {CHICKEN}),
        ({"max_spice": 1, "max_eta_minutes": 25}, {EXPRESS_THALI}),
        ({"min_restaurant_rating": 4.8}, set()),  # only the closed restaurant
    ],
)
def test_search_filters(user: McpUser, filters: dict[str, Any], expected: set[str]) -> None:
    assert _dish_ids(user, **filters) == expected


def test_a_search_can_tighten_but_never_loosen_the_profile(
    mcp_url: str, rest: httpx2.Client
) -> None:
    me = McpUser(mcp_url, shopper(rest, diet="veg", allergens=["peanuts"], budget=200))
    page = me.ok(
        "search_restaurants",
        diet="nonveg",
        max_price=5000,
        include_closed=True,
        exclude_allergens=[],
    )
    applied = page["applied_filters"]
    assert (applied["diet"], applied["max_price"]) == ("veg", 200)
    assert applied["excluded_allergens"] == ["peanut"]
    assert me.refused("search_restaurants", city="Mumbai").code == "city_not_your_delivery_city"


def test_unsuitable_dishes_are_explained_only_on_request(mcp_url: str, rest: httpx2.Client) -> None:
    me = McpUser(mcp_url, shopper(rest, diet="veg", allergens=["peanuts"]))
    assert PEANUT_DOSA not in {d["id"] for d in me.ok("get_menu", restaurant_id="R801")["items"]}
    menu = me.ok("get_menu", restaurant_id="R801", include_unsuitable=True)
    reasons = {d["id"]: d["reasons"] for d in menu["items"]}
    assert reasons[PEANUT_DOSA] == ["allergen:peanut"]
    assert me.refused("get_menu", restaurant_id="R999").code == "restaurant_not_found"


# --- editing the cart --------------------------------------------------------------


def test_quantity_changes_removal_and_clear(user: McpUser) -> None:
    line = item_id(user.ok("add_to_cart", dish_id=MASALA_DOSA), MASALA_DOSA)
    assert lines(user.ok("update_cart_item", item_id=line, quantity=4)) == {MASALA_DOSA: 4}
    assert lines(user.ok("update_cart_item", item_id=line, delta=-1)) == {MASALA_DOSA: 3}
    cart = user.ok("add_to_cart", dish_id=JAIN_THALI)
    assert lines(user.ok("remove_cart_item", item_id=line)) == {JAIN_THALI: 1}
    thali = item_id(cart, JAIN_THALI)
    assert lines(user.ok("update_cart_item", item_id=thali, delta=-1)) == {}
    user.ok("add_to_cart", dish_id=MASALA_DOSA)
    assert lines(user.ok("clear_cart")) == {}
    assert user.refused("remove_cart_item", item_id=line).code == "cart_item_not_found"


def test_replacement_is_atomic(mcp_url: str, rest: httpx2.Client) -> None:
    me = McpUser(mcp_url, shopper(rest, allergens=["peanuts"]))
    line = item_id(me.ok("add_to_cart", dish_id=MASALA_DOSA, quantity=2), MASALA_DOSA)
    before = me.ok("view_cart")
    refusal = me.refused("update_cart_item", item_id=line, dish_id=PEANUT_DOSA)
    assert refusal.code == "allergen_not_allowed"
    after = me.ok("view_cart")
    assert (lines(after), after["version"]) == (lines(before), before["version"])
    assert lines(me.ok("update_cart_item", item_id=line, dish_id=JAIN_THALI)) == {JAIN_THALI: 2}


def test_idempotency_key_makes_a_retry_safe(user: McpUser) -> None:
    for _ in range(2):
        user.ok("add_to_cart", dish_id=MASALA_DOSA, idempotency_key="k-1")
    assert lines(user.ok("view_cart")) == {MASALA_DOSA: 1}
    reused = user.refused("add_to_cart", dish_id=JAIN_THALI, idempotency_key="k-1")
    assert reused.code == "idempotency_key_reused"


# --- the rules are enforced by the server ---------------------------------------------


@pytest.mark.parametrize(
    ("profile", "dish", "quantity", "code"),
    [
        ({"diet": "veg"}, CHICKEN, 1, "diet_not_allowed"),
        ({"diet": "jain"}, MASALA_DOSA, 1, "diet_not_allowed"),
        ({"allergens": ["peanuts"]}, PEANUT_DOSA, 1, "allergen_not_allowed"),
        ({"allergens": ["fish"]}, JAIN_THALI, 1, "allergen_not_allowed"),  # cannot be checked
        ({"allergens": ["dairy"]}, "D8032", 1, "allergen_not_allowed"),  # not declared
        ({"budget": 200}, MASALA_DOSA, 2, "budget_exceeded"),
        ({}, "D8021", 1, "restaurant_closed"),  # is_open = false
        ({}, "D8011", 1, "restaurant_closed"),  # outside 18:00-02:00
        ({}, IDLI_UNAVAILABLE, 1, "dish_unavailable"),
        ({}, CHOLE_BHATURE, 1, "outside_delivery_city"),
        ({}, "D9999", 1, "dish_not_found"),
    ],
)
def test_unsafe_or_impossible_dishes_are_refused(
    mcp_url: str, rest: httpx2.Client, profile: dict[str, Any], dish: str, quantity: int, code: str
) -> None:
    me = McpUser(mcp_url, shopper(rest, **profile))
    refusal = me.refused("add_to_cart", dish_id=dish, quantity=quantity)
    assert refusal.code == code
    assert "/api/" not in refusal.message
    assert me.ok("view_cart")["items"] == []


def test_preview_enforces_the_limit_named_for_this_order(user: McpUser) -> None:
    assert user.refused("preview_order").code == "cart_empty"
    user.ok("add_to_cart", dish_id=MASALA_DOSA, quantity=2)
    assert user.refused("preview_order", max_total=297.99).code == "request_limit_exceeded"
    assert user.ok("preview_order", max_total=298)["spending_limit"]["within_limit"] is True


def test_restaurant_that_closes_after_the_preview(user: McpUser, set_now: Any) -> None:
    set_now(ist(22, 58))
    user.ok("add_to_cart", dish_id=MASALA_DOSA)
    preview = user.ok("preview_order")
    set_now(ist(23, 1))
    refusal = user.refused("place_order", confirmation_id=preview["confirmation_id"])
    assert refusal.code == "restaurant_closed"
    assert user.ok("list_orders")["orders"] == []


# --- the second approval above Rs 2,000 -------------------------------------------------


def test_high_value_order_needs_a_separate_second_approval(user: McpUser) -> None:
    user.ok("add_to_cart", dish_id=CHICKEN, quantity=7)
    preview = user.ok("preview_order")
    total = preview["cart"]["pricing"]["total"]
    assert total * 100 > HIGH_VALUE_THRESHOLD_PAISE
    assert preview["requires_high_value_confirmation"] is True
    assert "second, separate question" in preview["next_step"]
    cid = preview["confirmation_id"]

    refusal = user.refused("place_order", confirmation_id=cid)
    assert refusal.code == "high_value_confirmation_required"
    assert "confirm_high_value_order" in refusal.message
    assert user.ok("list_orders")["orders"] == []

    wrong = user.refused("confirm_high_value_order", confirmation_id=cid, total=total - 1)
    assert wrong.code == "high_value_total_mismatch"
    assert user.refused("place_order", confirmation_id=cid).code == refusal.code

    approved = user.ok("confirm_high_value_order", confirmation_id=cid, total=total)
    assert approved["stage"] == "high_value_confirmed"
    assert user.ok("place_order", confirmation_id=cid)["is_high_value"] is True


def test_small_orders_do_not_use_the_second_approval(user: McpUser) -> None:
    user.ok("add_to_cart", dish_id=MASALA_DOSA)
    preview = user.ok("preview_order")
    refusal = user.refused(
        "confirm_high_value_order",
        confirmation_id=preview["confirmation_id"],
        total=preview["cart"]["pricing"]["total"],
    )
    assert refusal.code == "high_value_confirmation_not_needed"


# --- documented validation errors ----------------------------------------------------------


@pytest.mark.parametrize(
    ("tool", "arguments", "field"),
    [
        ("add_to_cart", {}, "dish_id"),
        ("add_to_cart", {"dish_id": MASALA_DOSA, "quantity": 0}, "quantity"),
        ("add_to_cart", {"dish_id": MASALA_DOSA, "quantity": "2"}, "quantity"),
        ("add_to_cart", {"dish_id": "D1'; DROP TABLE users"}, "dish_id"),
        ("search_restaurants", {"exclude_alergens": ["peanuts"]}, "exclude_alergens"),
        ("search_restaurants", {"exclude_allergens": ["peanutz"]}, "exclude_allergens"),
        ("search_restaurants", {"diet": "vegan"}, "diet"),
        ("search_restaurants", {"query": "a\u202eb"}, "query"),
        ("search_restaurants", {"min_spice": 4, "max_spice": 2}, ""),
        ("get_menu", {}, "restaurant_id"),
        ("update_cart_item", {"item_id": 1}, ""),
        ("update_cart_item", {"item_id": 1, "quantity": 2, "delta": 1}, ""),
        ("place_order", {}, "confirmation_id"),
        ("place_order", {"confirmation_id": "yes"}, "confirmation_id"),
        ("preview_order", {"max_total": -5}, "max_total"),
        ("track_order", {}, "order_reference"),
    ],
)
def test_invalid_arguments(user: McpUser, tool: str, arguments: dict[str, Any], field: str) -> None:
    refusal = user.refused(tool, **arguments)
    assert refusal.code == "validation_error"
    assert field in [d["field"] for d in refusal.raw["details"]]
    assert "DROP TABLE" not in str(refusal.raw)  # the value is never echoed
    assert refusal.raw["request_id"]


def test_unknown_tool_is_a_protocol_error(user: McpUser) -> None:
    body = rpc("tools/call", name="drop_tables", arguments={})
    reply = raw_post(user.url, body, {"Authorization": f"Bearer {user.token}"})
    assert reply.json()["error"]["code"] == INVALID_PARAMS


# --- HTTP ------------------------------------------------------------------------------------


def test_the_endpoint_is_stateless_json_at_exactly_mcp(user: McpUser) -> None:
    auth = {"Authorization": f"Bearer {user.token}"}
    reply = raw_post(user.url, rpc("tools/list"), auth)
    assert reply.status_code == 200
    assert reply.headers["content-type"].startswith("application/json")
    assert "mcp-session-id" not in reply.headers
    assert reply.headers["x-request-id"]
    assert http_request("GET", f"{user.url}/mcp", headers=auth).status_code == 405
    assert http_request("DELETE", f"{user.url}/mcp", headers=auth).status_code == 405
    assert http_request("POST", f"{user.url}/mcp/v1", headers=auth).status_code == 404


def test_the_gurugram_example_token_works(mcp_url: str, rest: httpx2.Client) -> None:
    me = McpUser(mcp_url, eval_token(rest))  # the exact body of the challenge
    page = me.ok("search_restaurants")
    assert page["applied_filters"]["city"] == "Delhi"
    assert me.ok("add_to_cart", dish_id=CHOLE_BHATURE)["ready_for_checkout"] is True


def test_the_registry_is_consistent() -> None:
    assert list(TOOLS_BY_NAME)[: len(REQUIRED_TOOLS)] == list(REQUIRED_TOOLS)
