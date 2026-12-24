"""Conversations with the ordering agent, over real HTTP, SSE and MCP.

The model is scripted (tests/agent_support.py); everything it triggers is real.
"""

import asyncio
from typing import Any

import pytest

from app.agent.llm import Chunk, LlmError
from tests.agent_support import AgentLab, call
from tests.cart_support import (
    CHICKEN,
    EGG_DOSA,
    JAIN_THALI,
    MASALA_DOSA,
    PEANUT_DOSA,
    item_id,
    lines,
)
from tests.catalog_support import AT_LUNCH
from tests.order_support import TWO_DOSAS_TOTAL, minutes


def test_from_a_wish_to_a_tracked_order(agent: AgentLab) -> None:
    chat = agent.user(allergens=["peanuts"])
    found = chat.say(
        "I want a dosa under 300",
        call("search_restaurants", query="dosa"),
        "I found Masala Dosa for ₹120.",
    )
    assert found.tools == [("search_restaurants", None)]
    assert found.one("tool_call")["label"] == "Searching restaurants"
    assert found.one("tool_call")["arguments"]["max_price"] == 300
    assert found.text == "I found Masala Dosa for ₹120."

    added = chat.say(
        "add two of the first one",
        call("add_to_cart", dish_id=MASALA_DOSA, quantity=2),
        "Two dosas added.",
    )
    assert added.one("cart")["total"] == TWO_DOSAS_TOTAL
    assert added.one("cart")["items"][0]["quantity"] == 2

    preview = chat.preview()
    request = preview.one("confirmation_request")
    assert (request["step"], request["total"]) == ("order", TWO_DOSAS_TOTAL)
    assert request["address"]
    assert "₹298.00" in preview.text and "Shall I place this order?" in preview.text
    assert preview.state == "awaiting_confirmation"
    assert chat.orders() == []

    placed = chat.say("yes")  # no model call: code decides
    order = placed.one("order")
    assert placed.tools == [("place_order", None)]
    assert placed.state == "order_placed"
    assert order["reference"] in placed.text
    assert [o["reference"] for o in chat.orders()] == [order["reference"]]

    agent.set_now(AT_LUNCH + minutes(3))
    tracked = chat.say(
        "Where is my order?",
        lambda _c: call("track_order", order_reference=agent.llm.context()["last_order_reference"]),
        "It is being prepared.",
    )
    assert tracked.tools == [("track_order", None)]
    assert agent.llm.last_answers()[0]["result"]["status"] == "preparing"


# --- multi-turn editing -----------------------------------------------------------


def test_make_it_two(agent: AgentLab) -> None:
    chat = agent.user()
    chat.add(MASALA_DOSA)
    reply = chat.say(
        "Make it two.",
        lambda _c: call(
            "update_cart_item",
            item_id=agent.llm.context()["cart"]["items"][0]["item_id"],
            quantity=2.0,  # a model may send a whole number as a float
        ),
        "Now two.",
    )
    assert reply.one("cart")["items"][0]["quantity"] == 2
    assert lines(chat.cart()) == {MASALA_DOSA: 2}


def test_swap_for_something_less_spicy_is_atomic(agent: AgentLab) -> None:
    chat = agent.user()
    chat.add(CHICKEN)
    line = item_id(chat.cart(), CHICKEN)
    reply = chat.say(
        "Swap the chicken for something less spicy.",
        call("get_menu", restaurant_id="R801", max_spice=2),
        call("update_cart_item", item_id=line, dish_id=JAIN_THALI),
        "Swapped for the thali.",
    )
    assert reply.tools == [("get_menu", None), ("update_cart_item", None)]
    assert lines(chat.cart()) == {JAIN_THALI: 1}


def test_remove_the_previous_item_and_show_my_cart(agent: AgentLab) -> None:
    chat = agent.user()
    chat.add(MASALA_DOSA)
    chat.add(JAIN_THALI)
    items = {}

    def remove_last(_contents: Any) -> Any:
        items["context"] = agent.llm.context()["cart"]["items"]
        return call("remove_cart_item", item_id=items["context"][-1]["item_id"])

    chat.say("Remove the previous item.", remove_last, "Removed.")
    assert [i["dish_id"] for i in items["context"]] == [MASALA_DOSA, JAIN_THALI]  # oldest first
    shown = chat.say("Show my cart.", call("view_cart"), "One dosa.")
    assert [i["dish_id"] for i in shown.one("cart")["items"]] == [MASALA_DOSA]


def test_the_model_sees_earlier_messages_and_shown_dishes(agent: AgentLab) -> None:
    chat = agent.user()
    chat.find("dosa")
    chat.say("the first one sounds nice", "It is mild.")
    sent = agent.llm.requests[-1]["messages"]
    assert [m["role"] for m in sent] == ["user", "assistant", "user"]
    assert sent[0]["content"] == "show me what you have"
    shown = agent.llm.context()["recently_shown_dishes"]
    assert {d["id"] for d in shown} == {MASALA_DOSA, PEANUT_DOSA, EGG_DOSA}


# --- ask or act ---------------------------------------------------------------------


def test_an_ambiguous_request_gets_one_focused_question(agent: AgentLab) -> None:
    chat = agent.user()
    question = "What are you in the mood for?"
    reply = chat.say(
        "something nice",
        call("ask_clarifying_question", question=question, options=["Dosa", "Thali"]),
    )
    assert reply.one("clarification") == {"question": question, "options": ["Dosa", "Thali"]}
    assert reply.text == question
    assert reply.tools == []
    # The answer continues the conversation, with the question in its history.
    chat.say("Dosa", call("search_restaurants", query="dosa"), "Here you go.")
    history = agent.llm.requests[-1]["messages"]
    assert history[1]["content"] == question


def test_two_questions_at_once_are_refused(agent: AgentLab) -> None:
    reply = agent.user().say(
        "something nice",
        call("ask_clarifying_question", question="Which cuisine? And how spicy?"),
        call("ask_clarifying_question", question="Which cuisine?"),
    )
    assert reply.text == "Which cuisine?"
    assert len(reply.all("clarification")) == 1


# --- limits that hold across turns ------------------------------------------------------


def test_limits_from_the_first_message_apply_to_every_later_search(agent: AgentLab) -> None:
    chat = agent.user()
    chat.say(
        "something under 300 in 60 minutes, no peanuts, I am vegetarian",
        call("search_restaurants"),
        "Some options.",
    )
    reply = chat.say(
        "show me others",
        call("search_restaurants", max_price=5000, diet="nonveg", exclude_allergens=["soy"]),
        "More options.",
    )
    arguments = reply.one("tool_call")["arguments"]
    assert arguments["max_price"] == 300
    assert arguments["max_eta_minutes"] == 60
    assert arguments["diet"] == "veg"
    assert arguments["exclude_allergens"] == ["peanut", "soy"]
    assert chat.detail()["request_limits"] == {
        "max_total": 300.0,
        "max_eta_minutes": 60,
        "diet": "veg",
        "allergens": ["peanut"],
    }


@pytest.mark.parametrize(
    ("limit", "dish"),
    [
        ("no peanuts please", PEANUT_DOSA),
        ("I am vegetarian", CHICKEN),
        ("I want jain food", MASALA_DOSA),
        ("deliver within 30 minutes", CHICKEN),  # 41 minutes
        ("mungfali nahi chahiye", PEANUT_DOSA),
        ("मूंगफली नहीं", PEANUT_DOSA),
    ],
)
def test_a_dish_against_the_request_is_refused_by_code(
    agent: AgentLab, limit: str, dish: str
) -> None:
    """The saved profile allows these dishes: only the request does not."""
    chat = agent.user()
    chat.find()
    chat.say(limit, "Noted.")
    reply = chat.say("get me that one", call("add_to_cart", dish_id=dish), "I cannot add that.")
    assert reply.tools == [("add_to_cart", "request_limit_broken")]
    assert chat.cart()["items"] == []


def test_the_spending_limit_counts_the_payable_total(agent: AgentLab) -> None:
    chat = agent.user()
    chat.say("under 290 please", call("search_restaurants", query="dosa"), "Here.")
    reply = chat.say(
        "two of those",
        call("add_to_cart", dish_id=MASALA_DOSA, quantity=2),  # food 240, payable 298
        call("preview_order"),
        "That is above your ₹290 limit.",
    )
    assert reply.tools == [("add_to_cart", None), ("preview_order", "request_limit_exceeded")]
    assert reply.all("confirmation_request") == []
    assert reply.state == "shopping"
    # The user raises it in their own words; then it fits.
    chat.preview("ok, under 300 is fine")
    assert chat.detail()["state"] == "awaiting_confirmation"


def test_a_cart_filled_before_the_limit_is_checked_too(agent: AgentLab) -> None:
    chat = agent.user()
    chat.add(PEANUT_DOSA)
    reply = chat.say(
        "order it, but I am allergic to peanuts",
        call("preview_order"),
        "The dosa contains peanut.",
    )
    assert reply.tools == [("preview_order", "request_limit_broken")]
    assert reply.state == "shopping"


def test_the_model_cannot_relax_a_limit_by_itself(agent: AgentLab) -> None:
    chat = agent.user()
    chat.say("jain food, no dairy, under 100, in 20 minutes", "Let me look.")
    for change in (
        {"remove_allergens": ["dairy"]},
        {"diet": "nonveg"},
        {"remove": ["diet"]},
        {"max_total": 900},
        {"remove": ["max_total"]},
        {"max_eta_minutes": 90},
        {"remove": ["max_eta_minutes"]},
    ):
        reply = chat.say("anything there?", call("set_request_limits", **change), "Nothing fits.")
        assert reply.tools == [("set_request_limits", "limit_not_loosened")], change
    # The user names what may change: now it is allowed.
    chat.say("dairy is fine", call("set_request_limits", remove_allergens=["dairy"]), "Ok.")
    chat.say("make the budget 900", "Ok.")
    limits = chat.detail()["request_limits"]
    assert (limits["allergens"], limits["max_total"], limits["diet"]) == ([], 900, "jain")


def test_budget_and_eta_end_with_the_order_but_food_safety_stays(agent: AgentLab) -> None:
    chat = agent.user()
    chat.say("no peanuts, under 400, within 90 minutes", "Ok.")
    chat.add(MASALA_DOSA)
    chat.preview()
    assert chat.say("yes").state == "order_placed"
    assert chat.detail()["request_limits"] == {"allergens": ["peanut"]}


# --- languages ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("ask", "question", "yes", "placed"),
    [
        ("please order it now", "Shall I place this order?", "yes, go ahead", "is placed"),
        ("bhai order kar do yeh", "place kar doon?", "haan kar do", "place ho gaya"),
        ("यह ऑर्डर कर दीजिए", "क्या मैं यह ऑर्डर कर दूँ?", "हाँ", "हो गया"),
    ],
)
def test_preview_and_approval_in_the_users_language(
    agent: AgentLab, ask: str, question: str, yes: str, placed: str
) -> None:
    chat = agent.user()
    chat.add(MASALA_DOSA)
    assert question in chat.preview(ask).text
    done = chat.say(yes)
    assert done.state == "order_placed"
    assert placed in done.text


# --- failures ---------------------------------------------------------------------------------


def test_a_refused_tool_is_explained_to_the_model_which_recovers(agent: AgentLab) -> None:
    chat = agent.user(budget=200)
    chat.find()
    reply = chat.say(
        "two dosas",
        call("add_to_cart", dish_id=MASALA_DOSA, quantity=2),
        call("add_to_cart", dish_id=MASALA_DOSA),
        "Two are above your budget, so I added one.",
    )
    assert reply.tools == [("add_to_cart", "budget_exceeded"), ("add_to_cart", None)]
    assert lines(chat.cart()) == {MASALA_DOSA: 1}


def test_invalid_arguments_are_refused_before_mcp(agent: AgentLab) -> None:
    chat = agent.user()
    chat.find()
    for arguments in ({"dish_id": MASALA_DOSA, "quantity": 0}, {"quantity": 2}, {"dish": "x"}):
        reply = chat.say("add it", call("add_to_cart", **arguments), "Sorry.")
        assert reply.tools == [("add_to_cart", "validation_error")]
        assert agent.llm.last_answers()[0]["error"]["details"]


def test_a_model_that_never_stops_is_stopped(agent: AgentLab) -> None:
    chat = agent.user()
    steps = [call("view_cart") for _ in range(agent.settings.agent_max_steps)]
    reply = chat.say("loop please", *steps)
    assert reply.one("error")["code"] == "agent_gave_up"
    assert agent.llm.requests[-1]["allow_tools"] is False
    assert all(r["allow_tools"] for r in agent.llm.requests[:-1])
    assert reply.one("done")["usage"]["model_calls"] == agent.settings.agent_max_steps


def test_garbled_answers_are_asked_again_but_not_for_ever(agent: AgentLab) -> None:
    chat = agent.user()
    garbled = Chunk(finish="invalid_call")
    assert chat.say("hello there", garbled, garbled, "Hi!").text == "Hi!"
    assert "APP NOTE" in agent.llm.requests[-1]["messages"][-1]["content"]
    reply = chat.say("hello there", garbled, garbled, garbled)
    assert reply.one("error")["code"] == "agent_gave_up"


@pytest.mark.parametrize(
    ("message", "language"),
    [("show me dosas", "English"), ("dosa dikhao bhai", "Hinglish"), ("डोसा दिखाओ", "Hindi")],
)
def test_the_model_is_told_the_reply_language(agent: AgentLab, message: str, language: str) -> None:
    agent.user().say(message, "...")
    assert f"[ANSWER IN: {language}" in agent.llm.requests[-1]["messages"][-1]["content"]


def test_the_same_failing_call_is_not_repeated_for_ever(agent: AgentLab) -> None:
    bad = call("get_menu", restaurant_id="R999")
    reply = agent.user().say("the menu of R999?", bad, bad, bad, bad, bad)
    assert reply.tools == [("get_menu", "restaurant_not_found")] * 2  # then not even sent
    assert reply.one("error")["code"] == "agent_gave_up"


@pytest.mark.parametrize("code", ["llm_rate_limited", "llm_timeout", "llm_unavailable"])
def test_a_model_failure_is_a_clean_error_and_the_chat_goes_on(agent: AgentLab, code: str) -> None:
    chat = agent.user()
    chat.add(MASALA_DOSA)
    reply = chat.say("and now?", LlmError(code))
    assert reply.one("error")["code"] == code
    assert "cart is safe" in reply.text
    assert reply.state == "shopping"
    assert chat.say("hello again", "Hi!").text == "Hi!"


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("and now?", "in about 15 min"),
        ("aur kuch dikhao", "15 min baad"),
        ("और दिखाओ", "15 मिनट बाद"),
    ],
)
def test_a_used_up_ai_quota_says_when_to_come_back(
    agent: AgentLab, message: str, expected: str
) -> None:
    reply = agent.user().say(message, LlmError("llm_rate_limited", 854))
    assert reply.one("error")["code"] == "llm_rate_limited"
    assert expected in reply.text


def test_a_crash_shows_nothing_internal(agent: AgentLab) -> None:
    reply = agent.user().say("hi there", RuntimeError("password=hunter2 at C:/secret.py"))
    assert reply.one("error")["code"] == "internal_error"
    assert "hunter2" not in reply.raw


def test_a_slow_model_is_cut_off(agent: AgentLab) -> None:
    agent.settings.agent_turn_timeout_seconds = 1
    reply = agent.user().say("hi there", lambda _c: asyncio.sleep(30, "too late"))
    assert reply.one("error")["code"] == "llm_timeout"


def test_an_unreachable_mcp_server_is_a_clean_error(agent: AgentLab) -> None:
    chat = agent.user()
    agent.settings.mcp_internal_url = "http://127.0.0.1:9/mcp"
    reply = chat.say("hello")
    assert reply.one("error")["code"] == "tools_unavailable"
    assert reply.state == "shopping"


def test_a_claimed_order_that_does_not_exist_is_corrected(agent: AgentLab) -> None:
    reply = agent.user().say("order a dosa", "Great, your order has been placed!")
    assert "no order has been placed yet" in reply.text


# --- the stream and the saved conversation ---------------------------------------------------


def test_events_are_complete_and_the_conversation_is_saved(agent: AgentLab) -> None:
    chat = agent.user()
    reply = chat.find("dosa")
    names = [name for name, _ in reply.events]
    assert names == ["status", "tool_call", "tool_result", "text", "done"]
    usage = reply.one("done")["usage"]
    assert (usage["model_calls"], usage["tool_calls"]) == (2, 1)
    assert (usage["input_tokens"], usage["output_tokens"]) == (200, 30)

    detail = chat.detail()
    assert detail["title"] == "show me what you have"
    assert [m["role"] for m in detail["messages"]] == ["user", "tool", "assistant"]
    assert [m["sequence"] for m in detail["messages"]] == [1, 2, 3]
    assert detail["messages"][1]["tool_name"] == "search_restaurants"
    listed = chat.request("GET", "/api/agent/conversations").json()["conversations"]
    assert [c["id"] for c in listed] == [chat.id]


def test_a_waiting_preview_survives_a_page_reload(agent: AgentLab) -> None:
    chat = agent.user()
    chat.add(MASALA_DOSA)
    request = chat.preview().one("confirmation_request")
    assert chat.detail()["confirmation_request"] == request
    agent.set_now(AT_LUNCH + minutes(6))
    assert chat.detail()["confirmation_request"] is None  # expired


def test_delete_conversation(agent: AgentLab) -> None:
    chat = agent.user()
    path = f"/api/agent/conversations/{chat.id}"
    assert chat.request("DELETE", path).status_code == 204
    assert chat.request("GET", path).status_code == 404
    assert chat.post("hello").status_code == 404


def test_without_a_key_the_agent_says_so_and_never_pretends(agent: AgentLab) -> None:
    chat = agent.user()
    agent.llm = None  # type: ignore[assignment]
    response = chat.post("hello")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "agent_not_configured"


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"message": "  "},
        {"message": "x" * 1001},
        {"message": "a\u202eb"},
        {"message": "hi", "user_id": "1"},
    ],
)
def test_invalid_messages(agent: AgentLab, body: dict[str, Any]) -> None:
    chat = agent.user()
    path = f"/api/agent/conversations/{chat.id}/messages"
    assert chat.request("POST", path, json=body).status_code == 422


def test_message_rate_limit_is_per_user(agent: AgentLab) -> None:
    agent.app.state.rate_limiters.agent_messages.limit = 1
    first, second = agent.user(), agent.user()
    first.say("hello there", "Hi!")
    blocked = first.post("again")
    assert blocked.status_code == 429
    assert int(blocked.headers["retry-after"]) > 0
    second.say("hello there", "Hi!")
