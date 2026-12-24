"""Helpers for the Phase 6B order tests.

They use the Phase 5 test catalogue (``cat`` fixture, clock at 13:00 IST);
see tests/cart_support.py for its dishes. Two masala dosas from R801 cost
₹298.00 (food 240 + GST 12 + delivery 46); prep 12 min + travel 16 min.

``purge_order_history`` is TEST-ONLY clean-up. Orders are permanent: the
database triggers refuse to delete them, and a user with orders cannot be
deleted (RESTRICT). Tests that commit orders through the API must still
leave an empty database behind, so this switches the triggers off inside ONE
transaction, deletes the order rows, and switches them back on before
committing. It checks that every trigger is back. Nothing in the app ever
does this.
"""

from datetime import timedelta
from typing import Any

from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from tests.api_support import bearer

ORDER_TABLES = ("orders", "order_items", "order_status_events")
TWO_DOSAS_TOTAL = 298.0


def _headers(token: str, key: str | None = None) -> dict[str, str]:
    headers = bearer(token)
    if key is not None:
        headers["Idempotency-Key"] = key
    return headers


def preview(client: TestClient, token: str, **body: Any) -> Response:
    return client.post("/api/orders/preview", json=body, headers=bearer(token))


def previewed(client: TestClient, token: str, **body: Any) -> dict:
    response = preview(client, token, **body)
    assert response.status_code == 201, response.text
    return response.json()


def place(client: TestClient, token: str, confirmation_id: Any, key: str | None = None) -> Response:
    return client.post(
        "/api/orders", json={"confirmation_id": confirmation_id}, headers=_headers(token, key)
    )


def placed(client: TestClient, token: str, confirmation_id: str) -> dict:
    response = place(client, token, confirmation_id)
    assert response.status_code == 201, response.text
    return response.json()


def confirm_high_value(
    client: TestClient, token: str, confirmation_id: str, total: Any
) -> Response:
    return client.post(
        "/api/orders/confirm-high-value",
        json={"confirmation_id": confirmation_id, "total": total},
        headers=bearer(token),
    )


def track(client: TestClient, token: str, reference: str) -> Response:
    return client.get(f"/api/orders/{reference}", headers=bearer(token))


def tracked(client: TestClient, token: str, reference: str) -> dict:
    response = track(client, token, reference)
    assert response.status_code == 200, response.text
    return response.json()


def history(client: TestClient, token: str, **params: Any) -> dict:
    response = client.get("/api/orders", params=params, headers=bearer(token))
    assert response.status_code == 200, response.text
    return response.json()


def cancel(
    client: TestClient, token: str, reference: str, key: str | None = None, **body: Any
) -> Response:
    return client.post(
        f"/api/orders/{reference}/cancel", json=body or None, headers=_headers(token, key)
    )


def authorize(client: TestClient, token: str, max_total: Any) -> Response:
    return client.put(
        "/api/cart/budget-authorization", json={"max_total": max_total}, headers=bearer(token)
    )


def statuses(order: dict) -> list[str]:
    return [event["status"] for event in order["timeline"]]


def minutes(count: float) -> timedelta:
    return timedelta(minutes=count)


def _trigger_names(session: Session) -> set[str]:
    if session.get_bind().dialect.name == "sqlite":
        sql = "SELECT name FROM sqlite_master WHERE type = 'trigger'"
    else:
        sql = "SELECT DISTINCT trigger_name FROM information_schema.triggers"
    return set(session.execute(text(sql)).scalars())


def purge_order_history(engine: Engine) -> None:
    """Delete every order row (TEST clean-up only; see the module docstring)."""
    with Session(engine) as session:
        before = _trigger_names(session)
        sqlite = session.get_bind().dialect.name == "sqlite"
        saved: list[str] = []
        if sqlite:
            # SQLite cannot switch a trigger off: drop it and re-create it
            # from its stored SQL, in the same transaction.
            rows = session.execute(
                text("SELECT name, sql FROM sqlite_master WHERE type = 'trigger'")
            ).all()
            for name, sql in rows:
                saved.append(sql)
                session.execute(text(f"DROP TRIGGER {name}"))
        else:
            for table in ORDER_TABLES:
                session.execute(text(f"ALTER TABLE {table} DISABLE TRIGGER USER"))
        for table in ("order_status_events", "order_items", "orders", "order_confirmations"):
            session.execute(text(f"DELETE FROM {table}"))  # noqa: S608 - fixed names
        if sqlite:
            for sql in saved:
                session.execute(text(sql))
        else:
            for table in ORDER_TABLES:
                session.execute(text(f"ALTER TABLE {table} ENABLE TRIGGER USER"))
        assert _trigger_names(session) == before
        session.commit()
