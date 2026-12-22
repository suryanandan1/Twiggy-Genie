# API Contract

> **Status:** endpoints marked ✅ are implemented and tested. The rest copies
> what the challenge requires. Request and response schemas for the other
> endpoints and the MCP tools are added in the phase that implements them, and
> must match the official challenge spec where it defines them. The live,
> generated schema is at `/docs` (Swagger UI) and `/openapi.json`.

## Conventions

- Money: Indian rupees (INR).
- Times shown to users: IST. Times stored in the database: UTC. API
  timestamps are ISO 8601 in UTC.
- Auth: `Authorization: Bearer <token>` for REST and MCP (from Phase 4, accounts).
- ✅ Every response carries an `X-Request-ID` header. A client may send its
  own (1–64 characters from `A-Z a-z 0-9 . _ -`). Anything else is replaced
  by a generated id.

## ✅ Error format (all endpoints)

```json
{
  "error": {
    "code": "validation_error",
    "message": "The request is invalid. Check the details and try again.",
    "details": [{"field": "body.budget", "message": "Input should be greater than 0", "type": "greater_than"}],
    "request_id": "3f2a9c..."
  }
}
```

| Field | Always present | Meaning |
|---|---|---|
| `code` | yes | Stable, machine-readable identifier |
| `message` | yes | Safe to show to a user |
| `details` | no | Extra information, e.g. which fields failed validation |
| `request_id` | yes | Same value as the `X-Request-ID` header; quote it in bug reports |

| Status | `code` |
|---|---|
| 400 | `bad_request` (default for app errors) |
| 401 | `unauthorized` |
| 403 | `forbidden` |
| 404 | `not_found` |
| 405 | `method_not_allowed` |
| 409 | `conflict` (or a specific code such as `restaurant_closed`) |
| 422 | `validation_error` |
| 500 | `internal_error`. The message is always generic; details go only to the server log |

Validation `details` never echo the submitted value, so passwords and tokens
are never reflected back.

## ✅ `GET /health`: liveness

Never touches the database. Always `200` while the process runs.

```json
{"status": "ok", "service": "twiggy-genie-backend", "version": "0.1.0"}
```

## ✅ `GET /ready`: readiness

Checks the database with `SELECT 1`.

- `200`: `{"status": "ready", "checks": {"database": "ok"}}`
- `503`: `{"status": "not_ready", "checks": {"database": "unavailable"}}`

## Required: `POST /api/eval/token`

Creates a **fresh, isolated user** for every valid request and returns a
token that works as an MCP bearer token on `/mcp`.

**Request body**

```json
{
  "diet": "veg",
  "allergens": ["peanuts"],
  "city": "Gurugram",
  "budget": 500
}
```

| Field | Type | Rule |
|---|---|---|
| `diet` | string | One of `veg`, `jain`, `eggetarian`, `nonveg` |
| `allergens` | array of strings | Allergens this user must never be served |
| `city` | string | The user's city |
| `budget` | number | The user's default budget in INR |

**Success response**: exactly this shape, with no extra fields:

```json
{"token": "..."}
```

Behaviour for invalid input (for example an unknown diet or a negative
budget) is defined and tested in Phase 6.

## Required: remote MCP server at `/mcp`

- Transport: Streamable HTTP, at exactly `/mcp`.
- Auth: bearer token per user.
- Built with the official Python MCP SDK.

| # | Tool | Purpose (schemas are added in Phase 6) |
|---|---|---|
| 1 | `search_restaurants` | Find restaurants by query, cuisine, rating, price, diet, distance |
| 2 | `get_menu` | List a restaurant's dishes with filters |
| 3 | `add_to_cart` | Add or change dishes in the user's cart (guards apply) |
| 4 | `view_cart` | Show the user's current cart |
| 5 | `preview_order` | Show the final order and issue an expiring confirmation ID |
| 6 | `place_order` | Place the order. Requires a valid confirmation ID |
| 7 | `track_order` | Show the simulated order status and ETA |
| 8 | `cancel_order` | Cancel an order while cancellation is allowed |

## Other REST endpoints

Auth, profile, catalog, cart, orders and agent (SSE) endpoints are documented
here as each phase implements them.
