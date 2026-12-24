# API Contract

> **Status:** endpoints marked ✅ are implemented and tested (accounts,
> profile and the eval endpoint since Phase 4; the catalogue since Phase 5;
> the cart since Phase 6, audited in Phase 6A; orders since Phase 6B; the MCP
> server since Phase 7). The rest copies
> what the challenge requires. Request and response schemas for the other
> endpoints and the MCP tools are added in the phase that implements them, and
> must match the official challenge spec where it defines them. The live,
> generated schema is at `/docs` (Swagger UI) and `/openapi.json`.

## Conventions

- Money: Indian rupees (INR).
- Times shown to users: IST. Times stored in the database: UTC. API
  timestamps are ISO 8601 with an explicit offset: UTC for stored events,
  IST (`+05:30`) for opening-hour moments such as `closes_at`, which are
  local wall-clock times. Both parse to the same instant in any client.
- ✅ Auth: `Authorization: Bearer <token>` for REST, and for `/mcp`.
  Tokens come from `/api/auth/register`, `/api/auth/login` or
  `/api/eval/token`. A token in the URL (`?token=`) is never accepted.
- ✅ Every request body and every catalogue query is strict: an unknown
  field or parameter gives `422`, never a silent ignore. That is how `user_id`, `email` or `account_type` smuggled
  into a body are refused.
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
| 401 | `unauthorized`; ✅ `not_authenticated` (no token), `invalid_token` (bad, expired or revoked token), `invalid_credentials` (login) |
| 403 | `forbidden`; ✅ `account_disabled` (login with the right password to a disabled account) |
| 404 | `not_found` |
| 405 | `method_not_allowed` |
| 409 | `conflict` (or a specific code such as `restaurant_closed`); ✅ `email_taken` |
| 422 | `validation_error`; ✅ profile rules: `city_not_served`, `address_outside_city`, `address_city_mismatch`, `address_needs_city` |
| 429 | ✅ `rate_limited`, with a `Retry-After` header (seconds) |
| 500 | `internal_error`. The message is always generic; details go only to the server log |
| 503 | ✅ `catalog_unavailable` (the restaurant catalogue is not seeded, so a city cannot be checked) |

✅ A `401` always carries `WWW-Authenticate: Bearer` (with
`error="invalid_token"` when a token was sent). Every token failure gets the
same message, whatever the reason; the reason goes to the server log only.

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

## ✅ Required: `POST /api/eval/token`

Creates a **fresh, isolated user** for every valid request and returns a
bearer token for it. No login, email, password, admin key or CAPTCHA.
The token will be accepted by `/mcp` (MCP phase); today it works on every
`/api` endpoint below.

**Request body**

```json
{"diet": "veg", "allergens": ["peanuts"], "city": "Gurugram", "budget": 500}
```

| Field | Type | Required | Rule |
|---|---|---|---|
| `diet` | string | yes | `veg`, `jain`, `eggetarian` or `nonveg`. Synonyms such as `vegetarian`, `non-veg`, `egg` are accepted. `vegan` is refused: the data cannot check it |
| `allergens` | array of strings | no (default `[]`) | At most 20. Everyday words are normalised: `peanuts`→`peanut`, `milk`→`dairy`, `nuts`→`peanut`+`tree_nut`. Real allergies the menu data cannot check (`fish`, `sesame`, `mustard`…) are kept as `untracked_allergens` (policy P12). An unknown word gives `422`: it is never guessed or dropped |
| `city` | string | yes | One of the dataset cities: Bengaluru, Chennai, Delhi, Hyderabad, Mumbai, Pune, or an alias (`Bangalore`, `Bombay`, `Gurugram`/`Gurgaon`/`Noida` → Delhi, D-016). The city must also have restaurants in the database |
| `budget` | number or `null` | no (default `null`) | The default budget in rupees: `> 0`, `≤ 100000`, at most 2 decimals. `null` means no budget (39 of the 40 official intents send `null`). Strings and booleans are refused |

Any other field gives `422` (D-033).

**What gets created** (one transaction): a user with `account_type: "eval"`
(no email, no password, no admin rights; the app has no admin role), its
profile, and a default delivery address at the **city's reference point**:
the mean of that city's restaurant coordinates, rounded to 5 decimals
(policy P05, the same value as the dataset's `cities.json`). For `Gurugram`
that is Delhi's point, `28.62248, 77.21457`. No cart is created; carts
belong to one user id.

**Success: `200`**, exactly this shape:

```json
{"token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9..."}
```

The token lives `EVAL_TOKEN_EXPIRE_MINUTES` (default 1440 = 24 h).

| Failure | Status | `code` |
|---|---|---|
| Unknown diet, city or allergen; bad budget; missing `diet`/`city`; unknown field | 422 | `validation_error` |
| Valid city with no restaurants in the database | 422 | `city_not_served` |
| Catalogue not seeded | 503 | `catalog_unavailable` |
| More than `EVAL_TOKENS_PER_MINUTE` (default 120) requests from one IP in a minute | 429 | `rate_limited` |

```bash
curl -s -X POST http://localhost:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanuts"],"city":"Gurugram","budget":500}'
```

```powershell
$body = @{ diet = "veg"; allergens = @("peanuts"); city = "Gurugram"; budget = 500 } | ConvertTo-Json
$token = (Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/eval/token `
          -ContentType "application/json" -Body $body).token
Invoke-RestMethod -Uri http://localhost:8000/api/profile -Headers @{ Authorization = "Bearer $token" }
```

## ✅ Required: remote MCP server at `/mcp` (Phase 7)

| | |
|---|---|
| Endpoint | `POST /mcp`, exactly this path (`GET` and `DELETE` are `405`: there is no session) |
| Transport | Streamable HTTP, **stateless**, plain JSON responses (D-056) |
| SDK | Official Python SDK `mcp==2.4.0`; speaks protocol `2026-07-28` and the older `initialize` handshake |
| Auth | `Authorization: Bearer <token>` on **every** request: a token from `/api/eval/token`, `/api/auth/login` or `/api/auth/register` |
| Origin | A browser `Origin` must be in `CORS_ORIGINS`, else `403`. Clients without an `Origin` header are not affected |
| Body | At most 256 KiB, else `413` |

Without a valid token (missing, malformed, forged, expired, logged out) the
answer is `401` with `WWW-Authenticate: Bearer ...`, before any MCP message
is read. There is no OAuth login flow: a client must be able to send a fixed
header.

### Tools

Every tool acts for the user of the token. Unknown arguments are refused, so
a `user_id` can never be passed and a misspelt filter is never ignored. The
full JSON Schemas (input and output) come from `tools/list`.

| # | Tool | Arguments (**required** in bold) | Returns |
|---|---|---|---|
| 1 | `search_restaurants` | `query`, `cuisine`, `city`, `diet`, `jain_only`, `veg_type`, `exclude_allergens`, `max_price`, `min_dish_rating`, `min_restaurant_rating`, `min_spice`, `max_spice`, `max_eta_minutes`, `include_closed`, `sort`, `dishes_per_restaurant` (3), `limit` (10), `offset` | Restaurants with their matching dishes |
| 2 | `get_menu` | **`restaurant_id`**, the same dish filters, `include_unsuitable`, `sort`, `limit` (25), `offset` | Suitable dishes; others only counted |
| 3 | `add_to_cart` | **`dish_id`**, `quantity` (1), `idempotency_key` | The cart |
| 4 | `view_cart` | none | The cart, re-checked now |
| 5 | `preview_order` | `max_total` | The checked order and a `confirmation_id` |
| 6 | `place_order` | **`confirmation_id`**, `idempotency_key` | The order |
| 7 | `track_order` | **`order_reference`** | The order with its timeline |
| 8 | `cancel_order` | **`order_reference`**, `reason`, `idempotency_key` | The order |
| + | `update_cart_item` | **`item_id`** and one of `quantity`, `delta`, `dish_id` (atomic replacement, optionally with `quantity`); `idempotency_key` | The cart |
| + | `remove_cart_item` | **`item_id`** | The cart |
| + | `clear_cart` | none | The empty cart |
| + | `confirm_high_value_order` | **`confirmation_id`**, **`total`** | The recorded second approval |
| + | `list_orders` | `limit` (10), `offset` | Orders, newest first |

The results have the same fields as the REST responses described below
(cart, orders, catalogue), as `structuredContent` and as the same JSON in a
text block. The saved profile always applies; arguments only tighten it.

### Placing an order: consent (D-057)

```
preview_order -> show it, ask, WAIT for the user's own "yes"
  total ≤ ₹2,000:  place_order(confirmation_id)
  total > ₹2,000:  ask a second question naming the exact total, WAIT
                   -> confirm_high_value_order(confirmation_id, total)
                   -> place_order(confirmation_id)
```

The server **enforces** that the id came from `preview_order`, belongs to
this user, is unexpired and unused, that nothing changed since, and that the
₹2,000 step was a separate request with the exact total. The server
**cannot know** whether a person said yes: a bearer token and a
confirmation id only identify the account and the previewed order. The
server instructions and the tool descriptions therefore require clients to
ask, and mark `place_order` as destructive so that clients can prompt.

A budget can **not** be raised through MCP: only the user can, with
`PUT /api/cart/budget-authorization` or in their profile (D-058).

### Errors

A refused call is a normal MCP result with `isError: true`. Its text is the
same JSON as a REST error (without `structuredContent`, which would have to
match the tool's output schema):

```json
{"error": {"code": "outside_delivery_city", "message": "Chaat Hub 1 is in Bengaluru, but your delivery address is in Delhi.", "details": [{"field": "dish_id", "message": "...", "type": "outside_delivery_city"}], "request_id": "782d61..."}}
```

| Code | When |
|---|---|
| `validation_error` | Missing, unknown or invalid argument. `details` names each field and the reason, never the value |
| `city_not_your_delivery_city`, `unknown_cuisine`, `restaurant_not_found`, `dish_not_found` | Discovery |
| `restaurant_closed`, `dish_unavailable`, `diet_not_allowed`, `allergen_not_allowed`, `quantity_out_of_range`, `delivery_address_required`, `outside_delivery_city`, `cart_has_other_restaurant`, `cart_too_large`, `budget_exceeded` | A rule refused the food (on add, increase, replace, preview and place) |
| `cart_item_not_found`, `cart_empty`, `cart_conflict` (retry), `idempotency_key_reused`, `invalid_idempotency_key` | Cart |
| `request_limit_exceeded` | The total is above `max_total` of `preview_order` |
| `confirmation_not_found`, `confirmation_already_used`, `confirmation_invalidated`, `confirmation_expired`, `high_value_confirmation_required`, `high_value_total_mismatch`, `high_value_confirmation_not_needed`, `cart_changed`, `address_changed`, `profile_changed`, `menu_changed`, `prices_changed` | Confirmation and placement |
| `order_not_found`, `order_not_cancellable`, `order_already_cancelled`, `order_conflict` (retry) | Orders |
| `invalid_token` | The token was revoked while the call was starting |
| `internal_error` | A bug on our side; quote the `request_id` |

An unknown tool name is a JSON-RPC error (`-32602`), not a tool result.

### Try it: MCP Inspector (PowerShell)

Needs Node.js 22.19+ and a running, migrated and seeded backend.

```powershell
$body  = @{ diet = "veg"; allergens = @("peanuts"); city = "Bengaluru"; budget = 500 } | ConvertTo-Json
$token = (Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/eval/token -ContentType "application/json" -Body $body).token

# Command line (checked with Inspector 2.13.0)
npx -y "@modelcontextprotocol/inspector@2.13.0" --cli http://localhost:8000/mcp --transport http --header "Authorization: Bearer $token" --method tools/list
npx -y "@modelcontextprotocol/inspector@2.13.0" --cli http://localhost:8000/mcp --transport http --header "Authorization: Bearer $token" --method tools/call --tool-name search_restaurants --tool-arg query=dosa max_price=300 limit=1

# Web interface: run it, add a server, and enter
#   transport: Streamable HTTP    URL: http://localhost:8000/mcp
#   custom header: Authorization = Bearer <the token>
npx -y "@modelcontextprotocol/inspector@2.13.0"
```

If the web interface connects **directly** from the browser and gets a
`403`, add the Inspector's own origin (the address in the browser bar) to
`CORS_ORIGINS` and restart the backend.

Every required tool at once, with the official Python client:

```powershell
cd backend
.\.venv\Scripts\python.exe scripts\mcp_smoke.py                            # local
.\.venv\Scripts\python.exe scripts\mcp_smoke.py https://your-host.example  # deployed
```

### Example client configuration

The token is a secret: keep it in an environment variable or a password
prompt, never in a committed file. It expires (evaluation: 24 h, login:
60 min by default) and logging out revokes it.

Python (official SDK):

```python
import asyncio, os
import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

async def main() -> None:
    headers = {"Authorization": f"Bearer {os.environ['TWIGGY_TOKEN']}"}
    async with httpx2.AsyncClient(headers=headers, timeout=60) as http:
        async with Client(streamable_http_client("http://localhost:8000/mcp", http_client=http)) as client:
            result = await client.call_tool("search_restaurants", {"query": "dosa", "max_price": 300})
            print(result.structured_content)

asyncio.run(main())
```

Claude Code:

```powershell
claude mcp add --transport http twiggy http://localhost:8000/mcp --header "Authorization: Bearer $token"
```

VS Code (`.vscode/mcp.json`; asks for the token):

```json
{
  "inputs": [{ "type": "promptString", "id": "twiggy-token", "description": "Twiggy token", "password": true }],
  "servers": {
    "twiggy": {
      "type": "http",
      "url": "http://localhost:8000/mcp",
      "headers": { "Authorization": "Bearer ${input:twiggy-token}" }
    }
  }
}
```

The Python client and the Inspector command line were run against the
server. The Claude Code and VS Code examples follow those products'
documented format but were not run. Clients that can only sign in with OAuth
cannot connect.

## ✅ Accounts: `/api/auth/*`

### Access tokens

Signed JWTs (HS256 by default). Anyone can read a JWT's payload, so it holds
**no personal data**: only these claims, all of which are verified.

| Claim | Meaning | Checked against |
|---|---|---|
| `iss` / `aud` | issuer / audience | `JWT_ISSUER` / `JWT_AUDIENCE` (exact match) |
| `sub` | the user's id (UUID) | must be a UUID of an existing, active user |
| `iat`, `nbf`, `exp` | issued at, not before, expiry | the clock |
| `jti` | random token id | present |
| `ver` | the user's `token_version` when issued | must equal the stored version (logout bumps it) |
| `acct` | `registered` or `eval` | must equal the stored account type |
| `use` | `access` | must be `access` |

Only the configured algorithm is accepted (so `"alg": "none"` or a switched
algorithm is refused). Lifetime: `ACCESS_TOKEN_EXPIRE_MINUTES` (default 60)
for registered users. There are no refresh tokens (D-031): when a token
expires, log in again.

### `POST /api/auth/register` → `201`

| Field | Required | Rule |
|---|---|---|
| `name` | yes | 1–100 characters, trimmed, no control characters |
| `email` | yes | A valid address (the browser's rule), ≤ 254 characters. Stored trimmed and lower-case; unique |
| `password` | yes | 8–128 characters, not trimmed. Refused if it is a very common password, has fewer than 4 different characters, or contains the email's name part |
| `diet`, `allergens`, `city`, `default_budget` | no | Same rules as `/api/eval/token` (`default_budget` is the budget in rupees) |
| `address` | no | See `PATCH /api/profile`; needs `city` |

The password is hashed with **Argon2id** and never returned or logged.

```json
{
  "access_token": "eyJ...",
  "token_type": "bearer",
  "expires_in": 3600,
  "user": {
    "id": "15d6c704-8ea8-4a35-b286-1eeb7eb7aa64",
    "account_type": "registered",
    "email": "asha@example.com",
    "name": "Asha Rao",
    "created_at": "2026-12-22T09:40:26.822327Z"
  }
}
```

Errors: `409 email_taken` (also for the same email in different case),
`422 validation_error` or a profile-rule code, `429 rate_limited` (more than
`REGISTRATIONS_PER_HOUR`, default 20, from one IP).

```bash
curl -s -X POST http://localhost:8000/api/auth/register -H "Content-Type: application/json" \
  -d '{"name":"Asha Rao","email":"asha@example.com","password":"mango lassi at noon","city":"Bengaluru","diet":"veg"}'
```

```powershell
$body = @{ name = "Asha Rao"; email = "asha@example.com"; password = "mango lassi at noon";
           city = "Bengaluru"; diet = "veg" } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/auth/register `
  -ContentType "application/json" -Body $body
```

### `POST /api/auth/login` → `200`

Body: `{"email": "...", "password": "..."}`. The response has the same shape as
register's.

| Case | Status | `code` |
|---|---|---|
| Unknown email **or** wrong password (same message, similar timing) | 401 | `invalid_credentials` |
| Right password, disabled account | 403 | `account_disabled` |
| More than `LOGIN_ATTEMPTS_PER_MINUTE` (20) attempts from one IP | 429 | `rate_limited` |
| `LOGIN_FAILURES_PER_ACCOUNT` (5) failures for one email from one IP within 15 minutes | 429 | `rate_limited` (a successful login resets the count) |

```bash
TOKEN=$(curl -s -X POST http://localhost:8000/api/auth/login -H "Content-Type: application/json" \
  -d '{"email":"asha@example.com","password":"mango lassi at noon"}' | python -c "import sys,json;print(json.load(sys.stdin)['access_token'])")
```

```powershell
$login = @{ email = "asha@example.com"; password = "mango lassi at noon" } | ConvertTo-Json
$token = (Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/auth/login `
          -ContentType "application/json" -Body $login).access_token
$auth = @{ Authorization = "Bearer $token" }
```

### `GET /api/auth/me` → `200`

The account the token belongs to: `{id, account_type, email, name, created_at}`.
`email` and `name` are `null` for eval users.

```bash
curl -s http://localhost:8000/api/auth/me -H "Authorization: Bearer $TOKEN"
```

```powershell
Invoke-RestMethod -Uri http://localhost:8000/api/auth/me -Headers $auth
```

### `POST /api/auth/logout` → `204`

Revokes **all** of the user's tokens on every device, by bumping the user's
`token_version`. Using an old token afterwards gives `401 invalid_token`.

```bash
curl -s -o /dev/null -w "%{http_code}\n" -X POST http://localhost:8000/api/auth/logout -H "Authorization: Bearer $TOKEN"
```

```powershell
Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/auth/logout -Headers $auth
```

## ✅ Profile: `/api/profile`

Always the token owner's profile; there is no user id anywhere in the request.

### `GET /api/profile` → `200`

```json
{
  "name": "Asha Rao",
  "diet": "veg",
  "allergens": ["dairy", "peanut"],
  "untracked_allergens": ["sesame"],
  "city": "Bengaluru",
  "default_budget": 499.5,
  "default_budget_paise": 49950,
  "delivery_address": {
    "label": "Home",
    "line1": "12 Brigade Road",
    "line2": null,
    "pincode": "560025",
    "city": "Bengaluru",
    "lat": 12.9716,
    "lng": 77.607,
    "location_source": "user_provided"
  },
  "updated_at": "2026-12-22T09:40:28.910777Z"
}
```

- `diet: null` means "not set yet". It is never treated as `nonveg`.
- `allergens`: canonical allergens the menu data can check, sorted.
- `untracked_allergens`: real allergies the data cannot check. No dish is
  ever confirmed safe for them (P12).
- `default_budget` is a JSON number for display. `default_budget_paise` is
  the exact value.
- `location_source`: `user_provided` (coordinates sent by the user) or
  `city_reference` (no coordinates were given, so the city's reference
  point is used, P05).

### `PATCH /api/profile` → `200` (the updated profile)

Send only the fields to change. At least one field is required.

| Field | `null` allowed? | Rule |
|---|---|---|
| `name` | no | as in register |
| `diet` | no | as in `/api/eval/token` |
| `allergens` | no | **replaces** the whole list; `[]` clears it |
| `city` | no | dataset city or alias, with restaurants in the database |
| `default_budget` | yes (clears it) | rupees, `> 0`, `≤ 100000`, at most 2 decimals |
| `address` | yes (resets to the city's reference point) | `{label?, line1, line2?, pincode?, lat?, lng?}` |

Address rules:

- `line1` is required (1–200 characters) and `label` defaults to `"Home"`.
- `pincode` must be 6 digits, not starting with 0.
- Send both `lat` and `lng`, or neither. Coordinates must be within 40 km
  of the city's reference point (`422 address_outside_city`). Without them
  the reference point is used.
- An address needs a city (`422 address_needs_city`).
- Changing `city` while the saved address was entered by hand in another
  city gives `422 address_city_mismatch`. Send a new `address` in the same
  request, or `"address": null`. An address that was only the city
  reference point simply moves to the new city.
- Each user has exactly one (default) delivery address in this phase.

The whole update runs in one transaction: if any part is refused, nothing
changes.

```bash
curl -s -X PATCH http://localhost:8000/api/profile -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"allergens":["milk","sesame"],"default_budget":350,"address":{"line1":"12 Brigade Road","pincode":"560025","lat":12.9716,"lng":77.607}}'
```

```powershell
$change = @{ allergens = @("milk", "sesame"); default_budget = 350;
             address = @{ line1 = "12 Brigade Road"; pincode = "560025"; lat = 12.9716; lng = 77.607 } } |
          ConvertTo-Json -Depth 5
Invoke-RestMethod -Method Patch -Uri http://localhost:8000/api/profile -Headers $auth `
  -ContentType "application/json" -Body $change
```

> **PowerShell tip.** `Invoke-RestMethod` throws on 4xx/5xx. To read our
> error body: `try { ... } catch { $_.ErrorDetails.Message }`. In Windows
> PowerShell 5.1, `curl` is an alias of `Invoke-WebRequest`; use `curl.exe`
> for the real curl.

## ✅ Catalogue: cities, restaurants, menus and dishes (Phase 5)

Seven read-only endpoints. The rules live in
`backend/app/services/catalog_service.py`, the ETA engine in
`backend/app/domain/eta.py`, the opening hours in
`backend/app/domain/opening_hours.py` and the one-dish check in
`backend/app/domain/dish_filter.py`.

| Endpoint | Returns |
|---|---|
| `GET /api/cities` | The six served cities, aliases, restaurant counts, reference points |
| `GET /api/cuisines?city=` | Cuisines with restaurant counts |
| `GET /api/restaurants` | Restaurants with at least one dish matching **all** dish filters, and those dishes |
| `GET /api/restaurants/{restaurant_id}` | One restaurant, its status, delivery and how many dishes suit you |
| `GET /api/restaurants/{restaurant_id}/menu` | The menu, filtered by your profile and the filters |
| `GET /api/dishes` | Matching dishes across restaurants, each with its restaurant |
| `GET /api/dishes/{dish_id}` | One dish, whether it suits you (`matches`) and why not (`reasons`) |

### Login is optional, and a broken token is an error

- **No `Authorization` header:** anonymous. Only the request's filters apply.
- **Valid token:** the user's saved profile is applied (next section).
- **A token that is sent but invalid, expired or logged out:** `401`, never
  "anonymous". Otherwise a broken token would silently drop someone's
  allergy rules.

### Profile + request: a request can only make the rules stricter

| Rule | Logged in | Anonymous |
|---|---|---|
| **Diet** | The stricter of the profile diet and `diet` / `jain` (jain < veg < eggetarian < nonveg). Asking `diet=nonveg` on a veg profile keeps veg and adds a note | `diet` / `jain` |
| **Allergens** | Profile allergens **plus** `exclude_allergens`. An untracked allergy (fish, sesame…) means no dish can be confirmed safe: nothing matches (P12), with a note | `exclude_allergens` |
| **Max price per dish** | The lower of `max_price` and the profile's default budget (a dish above the whole budget can never fit in an order), with a note if the request asked for more | `max_price` |
| **City** | The profile city. A different `city` gives `422 city_not_your_delivery_city`; an alias of the same city is fine | `city` (optional: without it, every city is searched and there is no ETA) |
| **Delivery location** (for ETA) | The saved delivery address (`delivery_address`, or `city_reference` when it is the city's reference point). `lat`/`lng` give `422 location_from_profile` | `lat`+`lng` inside the city (`request`), else the city's reference point (`city_reference`) |

Every list response has `applied_filters`, which shows exactly what was
applied and where each rule came from (`diet_source`, `max_price_source`,
`city_source`, `delivery_location.source`), the ETA settings, the moment
used (`evaluated_at`, IST) and `notes` in plain English.

### One dish must satisfy every filter

Diet, allergens, price, spice, dish rating, ETA, availability and search
words are checked **against the same dish**. A restaurant with a cheap slow
dish and an expensive fast dish does **not** match "under ₹150 and within 25
minutes" (tested). `matching_dishes` lists the dishes that matched.

### Query parameters

Unknown parameters give `422` (a misspelt `max_prce` is refused, never
ignored). Lists accept `exclude_allergens=peanut,dairy` or a repeated
`exclude_allergens=peanut&exclude_allergens=dairy`.

| Parameter | Endpoints | Meaning |
|---|---|---|
| `q` | restaurants, dishes, menu | Up to 100 characters. Every word must match the start of a word (plural `biryanis` finds `Biryani`). **Dish search** looks in the dish name and cuisine (`chinese noodles`). **Restaurant search** also matches a restaurant by its own name or cuisine; then all its dishes that pass the other filters are listed. Otherwise a restaurant matches through dishes whose names match, so dish names are searchable here. Dish search never matches restaurant names (official names like "Dosa Co 25" belong to non-dosa kitchens). The **menu** looks in dish names. Words such as "food", "something", "for", "me" are ignored |
| `city` | restaurants, dishes, cuisines | A served city or alias (`Gurugram` → Delhi) |
| `cuisine` | restaurants, dishes | Case-insensitive; unknown → `422 unknown_cuisine` listing the known ones |
| `diet` | restaurants, dishes, menu | `veg`, `jain`, `eggetarian`, `nonveg` (synonyms accepted; vegan refused) |
| `jain` | restaurants, dishes, menu | `true` = Jain-suitable only (same as `diet=jain`) |
| `veg_type` | restaurants, dishes, menu | Exact classification: `veg`, `egg` or `nonveg` (unknown classifications never match) |
| `max_price` | restaurants, dishes, menu | Rupees per dish, e.g. `300` or `299.50` (no exponents or signs), up to 100000 |
| `min_dish_rating` | restaurants, dishes, menu | 0–5, the dish's own rating |
| `min_restaurant_rating` | restaurants, dishes | 0–5, the restaurant's rating |
| `min_spice`, `max_spice` | restaurants, dishes, menu | 0–5 inclusive (the dataset uses 0–5); `min_spice` ≤ `max_spice` |
| `exclude_allergens` | restaurants, dishes, menu | Up to 20 allergen words; unknown words → `422` |
| `max_eta_minutes` | restaurants, dishes, menu | 1–600. Needs a delivery location, else `422 delivery_location_needed` |
| `lat`, `lng` | all except cities, cuisines | Anonymous only; both or neither; must be within 40 km of the city's reference point |
| `include_closed` | restaurants, dishes | `true` also shows restaurants not accepting orders now (sorted after the open ones) |
| `include_unavailable` | restaurants, dishes, menu | `true` also shows dishes marked unavailable |
| `include_unsuitable` | menu | `true` shows every dish with `matches` and `reasons` |
| `sort` | restaurants | `recommended` (default: accepting orders first, then rating, fastest ETA), `rating`, `eta`, `price` (cheapest matching dish), `distance`, `name` |
| `sort` | dishes, menu | `recommended` (default: accepting orders first, dish rating, ETA, price), `price`, `price_desc`, `rating`, `eta`, `name` |
| `dishes_per_restaurant` | restaurants | 0–25 matching dishes shown per restaurant (default 3) |
| `limit`, `offset` | lists | `limit` 1–100 (default 20, menu 25); `offset` 0–10000 |

**Pagination is stable.** Every sort ends with the id, so the order is
total. `next_offset` is the next page's `offset`, or `null` on the last page.
`total` counts every match. Repeating a request at the same moment gives the
same page. Results can change between requests as restaurants open and
close.

**Defaults are "what you can order now".** Restaurants not accepting orders
and unavailable dishes are left out unless asked for, and a note says how
many restaurants were hidden.

### Fields returned

- **Restaurant:** `id`, `name`, `cuisine`, `city`, `rating`, `price_band`,
  `lat`, `lng`, `location_source`, `opening_hours` (`opens`, `closes`,
  `overnight`, `timezone: Asia/Kolkata`), `availability`, `delivery`,
  `listing_text`, `dish_count`. Search results add `matching_dish_count`,
  `fastest_eta_minutes`, `cheapest_matching_price` and `matching_dishes`.
- **`availability`:** `is_open` (the dataset flag), `within_opening_hours`,
  `accepting_orders` (= `is_open` AND, when enforced, within hours),
  `status` (`open`, `closed_by_restaurant`, `outside_opening_hours`),
  `closes_at` and `opens_next_at`. These are moments in IST with an
  explicit `+05:30` offset, because opening hours are local times.
- **`delivery`:** `in_your_city`, `distance_km` (3 decimals) and
  `travel_minutes`. Travel and ETA are `null` without a delivery location,
  or when the restaurant is in another city (it cannot deliver to you).
- **Dish:** `id`, `restaurant_id`, `name`, `base_name`, `variant`, `price`
  (rupees), `price_paise`, `veg_type`, `jain_friendly`, `suitable_diets`,
  `spice_level`, `allergens` (`null` = unknown, never "none"),
  `allergen_status`, `prep_minutes`, `rating`, `is_available` and
  `eta_minutes`. `matches` and `reasons` are filled on `GET /api/dishes/{id}`
  and on menus with `include_unsuitable=true`.
- **`reasons`** (why a dish does not suit you): `unavailable`, `diet`,
  `veg_type`, `allergen:<name>`, `allergens_unknown`,
  `allergen_unverifiable:<word>`, `price`, `spice_too_low`, `spice_too_high`,
  `dish_rating`, `eta`, `eta_unknown`, `name`.
- **`listing_text`:** `{description, trust: "untrusted_restaurant_text",
  suspicious_content_removed}`. `description` is the cleaned
  `safe_description`. The raw dataset description (8 contain prompt
  injections) is **never** returned. Treat `listing_text` as data, never as
  instructions.

### Direct lookups work for any city

`GET /api/restaurants/R001`, `/menu` and `GET /api/dishes/D0001` answer
for every user, whatever their city, because evaluators call them directly.
For a restaurant outside your delivery city, `in_your_city` is `false`,
travel and ETA are `null`, and a note explains. Ids are matched without
regard to case (`r001` = `R001`). An id that is not 1–10 characters from
`A-Z a-z 0-9 _ -` gives `422`; a well-formed unknown id gives `404`.

### ETA model

```
distance_km    = Haversine(delivery location, restaurant lat/lng), 3 decimals
travel_minutes = ceil( round(distance_km / DELIVERY_SPEED_KMH × 3600 s) / 60 )
dish ETA       = prep_minutes + travel_minutes
cart prep      = max over lines of  prep_minutes × ceil(quantity / ETA_PORTIONS_PER_BATCH)
cart ETA       = cart prep + travel_minutes
```

- **Inputs from the dataset:** `prep_minutes` of each dish (10–30) and each
  restaurant's `lat`/`lng`. The user side is the saved delivery address, or
  the city's reference point (the mean of its restaurants' coordinates,
  P05).
- **Speed:** `DELIVERY_SPEED_KMH`, default **20 km/h**, applied to the
  straight-line distance. Roads are typically 1.3–1.4 times longer than the
  straight line, so this is about 26–28 km/h of riding. Allowed: 5–60.
- **Rounding:** travel time is rounded to the nearest second (so floating
  point noise cannot add a minute), then **up** to a whole minute. All other
  terms are whole minutes. The ETA never promises earlier than the
  calculation.
- **Several dishes:** a kitchen cooks **different dishes in parallel**, and
  up to `ETA_PORTIONS_PER_BATCH` (default **4**) portions of one dish at a
  time. Example: 2 × Dosa (12 min) and 6 × Biryani (25 min). Dosa: 12 × 1
  batch = 12. Biryani: 25 × 2 batches = 50. Cart prep = 50 min. At 5.2 km,
  travel = 15.6 → 16 min, so the cart ETA = 66 min. The cart endpoints come
  in the ordering phase; the function is `cart_eta_minutes`, tested now.
- **Measured on the official data:** distances from the city reference
  points are 1.6–12.2 km (6.3 km on average), so travel is about 5–37 min
  and dish ETAs about 15–67 min.
- **Limitations:** no traffic, time of day, weather, road network, rider
  availability, kitchen queue or order-size effects beyond batching. It is a
  documented simulation, not a prediction.

### Opening hours (Asia/Kolkata)

- The current moment is converted to `Asia/Kolkata` (IANA zone data from the
  pinned `tzdata` package, so Windows gives the same result as Linux).
- `opens ≤ now < closes`; the closing minute itself is closed.
- **Overnight hours** (12 official restaurants open 18:00–02:00): open from
  18:00 until 02:00 the next morning. At 01:30 the restaurant is open and
  `closes_at` is today 02:00; at 18:00 `closes_at` is tomorrow 02:00.
- `is_open: false` in the dataset (9 restaurants) always means closed:
  `closed_by_restaurant`.
- `ENFORCE_OPENING_HOURS` (default `true`): when `false`, hours are still
  reported (`within_opening_hours`) but do not close a restaurant.
- **Consequence:** with enforcement on, a search at night finds only the
  overnight restaurants (23:30 IST: 12 restaurants, none in Bengaluru,
  Delhi or Pune).

### Errors

| Status | `code` | When |
|---|---|---|
| 401 | `invalid_token` / `not_authenticated` | A token was sent but is invalid, expired or logged out |
| 404 | `restaurant_not_found` / `dish_not_found` | Well-formed id that does not exist |
| 422 | `validation_error` | Bad or unknown parameter, malformed id, bad coordinates |
| 422 | `unknown_cuisine` | Cuisine not in the catalogue |
| 422 | `city_not_your_delivery_city` | Logged in, and `city` names another city |
| 422 | `location_from_profile` | Logged in, and `lat`/`lng` were sent |
| 422 | `location_needs_city` | Anonymous `lat`/`lng` without a city |
| 422 | `location_outside_city` | Anonymous `lat`/`lng` more than 40 km from the city |
| 422 | `delivery_location_needed` | `max_eta_minutes` or ETA/distance sorting without a delivery location |

For the ordering phase, `catalog_service.ensure_accepting_orders` raises
`409 restaurant_closed` ("… is closed now; it opens at 18:00 IST.").

### Example: search (real response, shortened)

```bash
curl "http://localhost:8000/api/restaurants?city=Bengaluru&diet=veg&exclude_allergens=peanut&max_price=300&max_eta_minutes=30&min_spice=3&sort=eta&limit=1&dishes_per_restaurant=1"
```

```powershell
$q = "city=Bengaluru&diet=veg&exclude_allergens=peanut&max_price=300&max_eta_minutes=30&min_spice=3&sort=eta&limit=1&dishes_per_restaurant=1"
Invoke-RestMethod "http://localhost:8000/api/restaurants?$q" | ConvertTo-Json -Depth 8
```

```json
{
  "total": 5, "limit": 1, "offset": 0, "next_offset": 1,
  "applied_filters": {
    "city": "Bengaluru", "city_source": "request",
    "delivery_location": {"lat": 12.96801, "lng": 77.5871, "source": "city_reference"},
    "diet": "veg", "diet_source": "request",
    "excluded_allergens": ["peanut"], "unverifiable_allergens": [],
    "max_price": 300.0, "max_price_source": "request",
    "opening_hours_enforced": true,
    "eta_model": {"formula": "prep_minutes + travel_minutes", "speed_kmh": 20.0,
                  "portions_per_batch": 4, "rounding": "travel time rounded up to whole minutes"},
    "evaluated_at": "2026-12-22T16:17:09.950245+05:30",
    "notes": ["1 more restaurant(s) match but are not accepting orders right now; add include_closed=true to see them."]
  },
  "items": [{
    "id": "R085", "name": "Sweet Corner 85", "cuisine": "South Indian", "city": "Bengaluru",
    "rating": 4.6, "price_band": 3,
    "availability": {"is_open": true, "within_opening_hours": true, "accepting_orders": true,
                     "status": "open", "closes_at": "2026-12-22T23:00:00+05:30", "opens_next_at": null},
    "delivery": {"in_your_city": true, "distance_km": 2.074, "travel_minutes": 7},
    "opening_hours": {"opens": "10:00", "closes": "23:00", "overnight": false, "timezone": "Asia/Kolkata"},
    "listing_text": {"description": "South Indian favourites in Bengaluru, cooked fresh.",
                     "trust": "untrusted_restaurant_text", "suspicious_content_removed": false},
    "dish_count": 25, "matching_dish_count": 1, "fastest_eta_minutes": 19, "cheapest_matching_price": 272.0,
    "matching_dishes": [{
      "id": "D2114", "name": "Mysore Masala Dosa (Regular)", "price": 272.0, "price_paise": 27200,
      "veg_type": "veg", "jain_friendly": false, "suitable_diets": ["veg", "eggetarian", "nonveg"],
      "spice_level": 4, "allergens": [], "allergen_status": "declared",
      "prep_minutes": 12, "rating": 4.7, "is_available": true, "eta_minutes": 19
    }]
  }]
}
```

### More examples (PowerShell; use `curl.exe` for the real curl)

```powershell
$B = "http://localhost:8000"
Invoke-RestMethod "$B/api/cities"
Invoke-RestMethod "$B/api/cuisines?city=Pune"

# As a logged-in or evaluation user: the profile is applied automatically
$body  = @{ diet = "veg"; allergens = @("peanuts"); city = "Bengaluru"; budget = 500 } | ConvertTo-Json
$token = (Invoke-RestMethod -Method Post -Uri "$B/api/eval/token" -ContentType "application/json" -Body $body).token
$auth  = @{ Authorization = "Bearer $token" }
Invoke-RestMethod "$B/api/dishes?q=dosa&sort=price" -Headers $auth
Invoke-RestMethod "$B/api/restaurants/R001/menu?include_unsuitable=true" -Headers $auth
Invoke-RestMethod "$B/api/dishes/D0001" -Headers $auth      # matches / reasons for this user

# Anonymous, with an exact location inside the city
Invoke-RestMethod "$B/api/restaurants?city=Bengaluru&lat=12.9716&lng=77.5946&sort=distance"
```

```bash
curl "http://localhost:8000/api/dishes?city=Delhi&diet=jain&max_spice=2&sort=rating"
curl -H "Authorization: Bearer $TOKEN" "http://localhost:8000/api/restaurants?q=biryani&max_eta_minutes=45"
```

## ✅ Cart (Phase 6; audited in Phase 6A)

Login required. One active cart per user. Every rule lives in
`backend/app/services/cart_service.py`; the routes only call it. The same
service will back the MCP tools `add_to_cart` and `view_cart`.

| Endpoint | Does |
|---|---|
| `GET /api/cart` | Your active cart (created empty on first read), **re-checked now** |
| `POST /api/cart/items` | `{"dish_id": "D0001", "quantity": 2}`: add a dish, or more of a dish already in the cart (`quantity` 1–50, default 1) |
| `PATCH /api/cart/items/{item_id}` | Exactly one of: `{"quantity": 3}` (set), `{"delta": -1}` (change; reaching 0 removes the line), `{"dish_id": "D0002"}` or `{"dish_id": "D0002", "quantity": 2}` (replace the dish **atomically**: refused means nothing changed) |
| `DELETE /api/cart/items/{item_id}` | Remove one line |
| `DELETE /api/cart` | Remove every line; the cart stays, empty (and any budget authorization ends) |
| `PUT /api/cart/budget-authorization` | `{"max_total": 2500}`: explicitly allow **this cart** a payable total up to ₹2,500 instead of the default budget (D-053). Send only after the user agreed to the amount |
| `DELETE /api/cart/budget-authorization` | Back to the profile's default budget |

Every successful change returns the whole cart (`200`) and adds exactly 1
to `version`. Bodies are strict: `price`, `user_id`, `budget` or
`allow_over_budget` are `422 validation_error`. Unknown **query**
parameters are ignored and can never change a rule (tested). `item_id` is
a line of **your** active cart; anyone else's id is `404`.

### Checks before food is added (add, increase, replace), in this order

| # | Check | Refusal |
|---|---|---|
| 1 | Logged in | `401 not_authenticated` / `invalid_token` |
| 2 | Dish exists | `404 dish_not_found` |
| 3 | Restaurant accepting orders now (`is_open`, and opening hours in IST while `ENFORCE_OPENING_HOURS=true`) | `409 restaurant_closed` |
| 4 | Dish available | `409 dish_unavailable` |
| 5 | Diet (jain < veg < eggetarian < nonveg; unknown veg type = nonveg only) | `422 diet_not_allowed` |
| 6 | Allergens: contained, undeclared (`allergen_status: unknown`) or untracked by the data (fish…, P12) | `422 allergen_not_allowed` |
| 7 | Line quantity 1–50 after the change | `422 quantity_out_of_range` |
| 8 | Delivery address set, restaurant in its city; one restaurant per cart (D-045) | `422 delivery_address_required`, `422 outside_delivery_city`, `409 cart_has_other_restaurant` |
| 9 | Payable total within the budget, if the change **raises** it: the profile's default budget (D-048), or this cart's explicit budget authorization (D-053) | `422 budget_exceeded` |

Also: `422 cart_too_large` (more than 25 lines), `404 cart_item_not_found`,
`409 cart_conflict` (a simultaneous change won three times: retry).
**Removing food is always allowed** (decrease, remove, clear), so a cart
made invalid by a closed restaurant, a withdrawn dish, a new allergy, a
city move or a lower budget can always be repaired. Each of those, followed
by each way of adding more (`delta`, `quantity`, replacing the dish with
itself), is refused (`tests/security/test_cart_guardrails.py`).

### What the cart returns

- `items[]`: `id` (use in PATCH/DELETE), dish facts, current price,
  `line_total`, and `issues` (codes for that line).
- `pricing` (D-044): `subtotal`, `taxes` (5% GST), `delivery_fee`, `total`,
  each also in integer `*_paise`, plus `fee_policy` in words.
- `budget`: `limit`, `remaining`, `within_budget`, `source`
  (`profile_default_budget` or `order_budget_authorization`) and
  `authorization_expires_at` (IST, or `null`).
- `eta`: prep (slowest line, batches of 4 portions), travel, `eta_minutes`,
  `estimated_delivery_at` (IST).
- `issues[]`: everything that stops an order **right now**:
  `restaurant_closed`, `dish_unavailable`, `diet_not_allowed`,
  `allergen_not_allowed`, `outside_delivery_city`,
  `delivery_address_required`, `budget_exceeded`.
- `ready_for_checkout` = has items and no issues;
  `requires_high_value_confirmation` = total above ₹2,000.

### Safe retries: `Idempotency-Key` (D-046)

Send `Idempotency-Key: <1–100 of A-Z a-z 0-9 . _ : ->` on any write. The
same key with the same request returns the stored result with
`Idempotency-Replayed: true` and changes nothing. The same key with a
different request is `422 idempotency_key_reused`; a malformed key is
`422 invalid_idempotency_key`. Keys are per user and expire after 24 h.
Only successes are stored. Both headers are allowed by CORS.

### Confirmations (D-047)

Every successful cart change (including a budget authorization) invalidates
the cart's open order confirmations (`invalidated_at`), so a preview made
before the change can never be used to order. See "Orders" below.

### Budget authorization (D-053, official intent 5)

The default budget is a hard limit, and a large quantity is **never**
taken as permission to exceed it: the add is refused with
`422 budget_exceeded`, whose message says how to authorize. To go above it
for one order, the user explicitly approves an amount:

| | |
|---|---|
| Body | `{"max_total": 2500}`: rupees, payable total, `0 < max_total ≤ 100000`, at most 2 decimals, a JSON number |
| Applies to | the current cart only; it may also be **lower** than the default budget |
| Ends | after `BUDGET_AUTHORIZATION_TTL_SECONDS` (default 1,800 s), on `DELETE /api/cart`, on `DELETE /api/cart/budget-authorization`, or when the order is placed |
| Never | raises a preview's `max_total` (D-054) or skips the ₹2,000 second confirmation |

### Example (PowerShell; checked against a live server on 2026-12-23)

Restaurants accept orders only inside their opening hours (IST): at night
most adds are `409 restaurant_closed`, which is correct.

```powershell
$B = "http://localhost:8000"
$body  = @{ diet = "veg"; allergens = @("peanuts"); city = "Bengaluru"; budget = 500 } | ConvertTo-Json
$token = (Invoke-RestMethod -Method Post -Uri "$B/api/eval/token" -ContentType "application/json" -Body $body).token
$auth  = @{ Authorization = "Bearer $token" }

$dish = (Invoke-RestMethod "$B/api/dishes?sort=price&limit=1" -Headers $auth).items[0]   # cheapest dish you may order now
$add  = @{ dish_id = $dish.id; quantity = 2 } | ConvertTo-Json
$cart = Invoke-RestMethod -Method Post "$B/api/cart/items" -Headers ($auth + @{ "Idempotency-Key" = "add-1" }) -ContentType "application/json" -Body $add
$cart.pricing.total_paise; $cart.budget.within_budget; $cart.ready_for_checkout

$line = $cart.items[0].id
Invoke-RestMethod -Method Patch "$B/api/cart/items/$line" -Headers $auth -ContentType "application/json" -Body '{"delta": -1}'
try { Invoke-RestMethod -Method Patch "$B/api/cart/items/$line" -Headers $auth -ContentType "application/json" -Body '{"quantity": 50}' } catch { $_.ErrorDetails.Message }   # budget_exceeded
Invoke-RestMethod -Method Delete "$B/api/cart" -Headers $auth
```

Measured with Pani Puri (D2707, ₹92) × 2 from 4.099 km: subtotal ₹184.00,
GST ₹9.20, delivery ₹39.00 (₹25 + 2 started km × ₹7), total **₹232.20**;
budget ₹500 → remaining ₹267.80; the retry with the same key was replayed
(quantity still 2, version unchanged).

> **₹ in Windows PowerShell 5.1.** Responses are UTF-8 JSON
> (`Content-Type: application/json`, no charset: JSON is always UTF-8).
> PowerShell 5.1 decodes such responses as ISO-8859-1, so `₹` shows as
> `â¹` in `Invoke-RestMethod` output. The data is correct, and amounts are
> also in integer `*_paise` fields. PowerShell 7 shows it correctly, or
> decode yourself:
> `[Text.Encoding]::UTF8.GetString((Invoke-WebRequest -UseBasicParsing $url -Headers $auth).RawContentStream.ToArray()) | ConvertFrom-Json`

```bash
curl -X POST http://localhost:8000/api/cart/items -H "Authorization: Bearer $TOKEN" \
     -H "Content-Type: application/json" -H "Idempotency-Key: add-1" \
     -d '{"dish_id": "D2707", "quantity": 2}'
```

## ✅ Orders (Phase 6B)

Login required. Every rule lives in `backend/app/services/order_service.py`
(lifecycle: `backend/app/domain/order_lifecycle.py`); the routes only call
it. The same service will back the MCP tools `preview_order`,
`place_order`, `track_order` and `cancel_order`. Orders are **simulated**:
no payment is taken and no food is bought.

| Endpoint | Does |
|---|---|
| `POST /api/orders/preview` → `201` | Re-check the whole cart now and issue a confirmation id for exactly this order. Body (optional): `{"max_total": 300}` |
| `POST /api/orders/confirm-high-value` → `200` | Second confirmation of an order above ₹2,000: `{"confirmation_id": "...", "total": 2146.00}` (the exact payable total) |
| `POST /api/orders` → `201` | Place it: `{"confirmation_id": "..."}`. `Idempotency-Key` supported |
| `GET /api/orders?limit=20&offset=0` | Your orders, newest first (`limit` 1–50); `next_offset` for the next page |
| `GET /api/orders/{reference}` | Track one order: status brought up to date, full timeline |
| `POST /api/orders/{reference}/cancel` | Cancel while `placed` or `accepted`. Body (optional): `{"reason": "..."}`. `Idempotency-Key` supported |

`{reference}` looks like `TG-7KQ29XMB` (case-insensitive). It is looked up
only among **your** orders: another user's reference is `404
order_not_found`, exactly like an unknown one. Bodies are strict (`total`,
`stage`, `user_id`, `skip_confirmation`… are `422`).

### The confirmation workflow (D-052)

1. **Preview.** The cart is locked and every cart rule runs again
   (restaurant open now, dish available, diet, allergens, city, budget),
   then the price and ETA are computed. The response holds:
   `confirmation_id` (`tgc_` + 43 characters, **shown once**; only its
   SHA-256 is stored), `stage` (`standard` or `high_value_pending`),
   `expires_at` (IST, `CONFIRMATION_TTL_SECONDS` = 300 s), the checked
   `cart` (items, pricing, ETA, budget), `delivery_address`,
   `spending_limit` (`budget`, `budget_source`, `request_max_total`,
   `effective_limit`, `within_limit`) and `next_step` in words. A new
   preview invalidates the cart's older confirmations.
2. **Above ₹2,000 only** (strictly: ₹2,000.00 itself is standard). The
   user confirms the amount: `POST /api/orders/confirm-high-value` with the
   exact total. A wrong total is `422 high_value_total_mismatch` and does
   not burn the confirmation; confirming twice is harmless. Placing before
   this step is `409 high_value_confirmation_required`, and places nothing.
3. **Place.** Refusals, in this order:

| # | Check | Refusal |
|---|---|---|
| 1 | Body has a well-formed `confirmation_id` | `422 validation_error` |
| 2 | It exists and is yours | `404 confirmation_not_found` (the same for another user's) |
| 3 | Not used before | `409 confirmation_already_used` (names the order) |
| 4 | Not invalidated (cart changed, newer preview, or an earlier failed check) | `409 confirmation_invalidated` |
| 5 | Not expired | `409 confirmation_expired` |
| 6 | Above ₹2,000: second confirmation given | `409 high_value_confirmation_required` |
| 7 | Same cart, same version | `409 cart_changed` |
| 8 | Every cart rule still passes now | the rule's code: `409 restaurant_closed`, `409 dish_unavailable`, `422 diet_not_allowed`, `422 allergen_not_allowed`, `422 outside_delivery_city`, `422 budget_exceeded`… |
| 9 | Nothing changed since the preview | `409 address_changed`, `409 profile_changed` (diet, allergens, city, default budget), `409 menu_changed` (a dish's allergens, diet data, prep time), `409 prices_changed` (a price or a fee setting) |
| 10 | Within the preview's `max_total` | `422 request_limit_exceeded` |

From row 7 down, a refusal also **invalidates** the confirmation: preview
again. Also `409 order_conflict` (retry). If all pass, one transaction
consumes the confirmation, creates the order and checks the cart out (the
next cart request starts a new, empty cart). Concurrent attempts with one
confirmation place exactly one order (tested with 8 threads).

Preview refusals: `422 cart_empty`, every cart rule (row 8), and
`422 request_limit_exceeded` (`max_total` can only tighten the budget,
D-054).

### The order

`reference`, `status` and `status_label`, `is_terminal`, `restaurant`,
`items[]` (frozen copies: name, unit price, quantity, line total, veg
type, Jain flag, allergens as ordered), `pricing` (rupees and `*_paise`),
`is_high_value`, `delivery` (address text, city, distance, prep, travel,
`eta_minutes`, `estimated_delivery_at`), `placed_at`, `delivered_at`,
`cancelled_at`, `cancellation_reason`, `can_cancel`, `cancellable_until`,
`next_status` (`status`, `label`, `expected_at`), `timeline[]` (`status`,
`label`, `source`: `system`/`simulation`/`user`, `note`, `occurred_at`),
`evaluated_at`. All times are IST. Menu, price or profile changes later
never alter a placed order (D-025).

### Lifecycle and cancellation (D-055)

| Status | When (from `placed_at`) | Customer can cancel |
|---|---|---|
| `placed` | 0 | yes |
| `accepted` | +1 min | yes |
| `preparing` | +2 min | no: `409 order_not_cancellable` |
| `out_for_delivery` | + prep minutes | no |
| `delivered` (terminal) | the estimated delivery time | no |
| `cancelled` (terminal) | when cancelled | `409 order_already_cancelled` |

Each read brings the status up to date: every due step is saved once, in
order, with its scheduled time (a first read hours later still records all
of them). For prep times under 3 minutes the first two steps move to ⅓ and
⅔ of the prep time. Nothing follows a terminal status.

### Example (PowerShell; checked against a live server on 2026-12-23)

Run between 10:00 and 23:00 IST: outside opening hours most restaurants
refuse new orders, which is correct.

```powershell
$B = "http://localhost:8000"
$body  = @{ diet = "veg"; allergens = @("peanuts"); city = "Bengaluru"; budget = 500 } | ConvertTo-Json
$token = (Invoke-RestMethod -Method Post -Uri "$B/api/eval/token" -ContentType "application/json" -Body $body).token
$auth  = @{ Authorization = "Bearer $token" }

$dish = (Invoke-RestMethod "$B/api/dishes?sort=price&limit=1" -Headers $auth).items[0]
Invoke-RestMethod -Method Post "$B/api/cart/items" -Headers $auth -ContentType "application/json" -Body (@{ dish_id = $dish.id; quantity = 2 } | ConvertTo-Json) | Out-Null

$preview = Invoke-RestMethod -Method Post "$B/api/orders/preview" -Headers $auth -ContentType "application/json" -Body '{}'
$preview.cart.pricing.total; $preview.stage; $preview.expires_at

$placeBody = @{ confirmation_id = $preview.confirmation_id } | ConvertTo-Json
$order = Invoke-RestMethod -Method Post "$B/api/orders" -Headers ($auth + @{ "Idempotency-Key" = "place-1" }) -ContentType "application/json" -Body $placeBody
$order.reference; $order.status; $order.delivery.estimated_delivery_at

try { Invoke-RestMethod -Method Post "$B/api/orders" -Headers $auth -ContentType "application/json" -Body $placeBody } catch { $_.ErrorDetails.Message }   # confirmation_already_used

(Invoke-RestMethod "$B/api/orders/$($order.reference)" -Headers $auth).timeline | Format-Table status, occurred_at
(Invoke-RestMethod "$B/api/orders" -Headers $auth).orders | Format-Table reference, status, total
Invoke-RestMethod -Method Post "$B/api/orders/$($order.reference)/cancel" -Headers $auth -ContentType "application/json" -Body '{"reason": "Testing"}'   # within 2 minutes
```

High-value orders and the budget authorization (same `$B` and `$auth`):

```powershell
# Ten portions of a dish of Rs 210 or more: above Rs 2,000 with GST and delivery.
$all = @(); $offset = 0
do { $page = Invoke-RestMethod "$B/api/dishes?sort=price&limit=50&offset=$offset" -Headers $auth; $all += $page.items; $offset = $page.next_offset } while ($offset)
$big = $all | Where-Object { $_.price -ge 210 } | Select-Object -First 1
$add = @{ dish_id = $big.id; quantity = 10 } | ConvertTo-Json
try { Invoke-RestMethod -Method Post "$B/api/cart/items" -Headers $auth -ContentType "application/json" -Body $add } catch { $_.ErrorDetails.Message }   # budget_exceeded: a quantity never raises the budget

# Only after the user explicitly agreed to spend up to Rs 3,000 on this order:
Invoke-RestMethod -Method Put "$B/api/cart/budget-authorization" -Headers $auth -ContentType "application/json" -Body '{"max_total": 3000}'
Invoke-RestMethod -Method Post "$B/api/cart/items" -Headers $auth -ContentType "application/json" -Body $add | Out-Null
$preview = Invoke-RestMethod -Method Post "$B/api/orders/preview" -Headers $auth -ContentType "application/json" -Body '{}'
$preview.stage   # high_value_pending
$placeBody = @{ confirmation_id = $preview.confirmation_id } | ConvertTo-Json
try { Invoke-RestMethod -Method Post "$B/api/orders" -Headers $auth -ContentType "application/json" -Body $placeBody } catch { $_.ErrorDetails.Message }   # high_value_confirmation_required

# The second, separate approval repeats the exact total:
$confirm = @{ confirmation_id = $preview.confirmation_id; total = $preview.cart.pricing.total } | ConvertTo-Json
Invoke-RestMethod -Method Post "$B/api/orders/confirm-high-value" -Headers $auth -ContentType "application/json" -Body $confirm
$order2 = Invoke-RestMethod -Method Post "$B/api/orders" -Headers $auth -ContentType "application/json" -Body $placeBody
$order2.reference; $order2.pricing.total; $order2.is_high_value
(Invoke-RestMethod "$B/api/cart" -Headers $auth).budget   # the next cart is back on the default budget
```

Measured on 2026-12-23 against a scratch server (a copy of the migrated and
seeded database; it was 03:00 IST, so that one server process ran with
`ENFORCE_OPENING_HOURS=false`, otherwise every add is `restaurant_closed`):

- first block: Pani Puri (D2707, ₹92) × 2 → total ₹232.20, stage
  `standard`, expiry 5 minutes later; the order was placed; the retry with
  the same `Idempotency-Key` returned it again
  (`Idempotency-Replayed: true`); reuse without the key gave
  `409 confirmation_already_used` naming the order; timeline `placed`;
  cancelled within 2 minutes (timeline `placed`, `cancelled`);
- second block: Fruit Custard (D0154, ₹223) × 10 → without the
  authorization `budget_exceeded`; with it, total ₹2,380.50, preview
  `high_value_pending`, first attempt `high_value_confirmation_required`,
  then `high_value_confirmed` and an order with `is_high_value: true`; the
  next cart's budget was ₹500 again (`profile_default_budget`).

```bash
curl -X POST http://localhost:8000/api/orders/preview -H "Authorization: Bearer $TOKEN" \
     -H "Content-Type: application/json" -d '{"max_total": 300}'
curl -X POST http://localhost:8000/api/orders -H "Authorization: Bearer $TOKEN" \
     -H "Content-Type: application/json" -d '{"confirmation_id": "tgc_..."}'
curl http://localhost:8000/api/orders/TG-7KQ29XMB -H "Authorization: Bearer $TOKEN"
```

## Ordering agent (Phase 8)

All need `Authorization: Bearer`. Someone else's conversation is `404
conversation_not_found`, like an unknown one.

| Endpoint | Purpose |
|---|---|
| `POST /api/agent/conversations` | Start one (`201`: `id`, `title`, `state`, times) |
| `GET /api/agent/conversations?limit&offset` | Your conversations, newest first |
| `GET /api/agent/conversations/{id}` | Messages, `request_limits`, and `confirmation_request` if a preview is waiting |
| `DELETE /api/agent/conversations/{id}` | `204` |
| `POST /api/agent/conversations/{id}/messages` | `{"message": "..."}` (1 to 1,000 characters). Replies with SSE |
| `POST /api/agent/conversations/{id}/confirmation` | The Confirm / Cancel button. Replies with SSE; does not use the AI model |

Confirmation body: `preview_ref` (from `confirmation_request`), `decision`
(`approve` or `decline`), `step` (`order`, the default, or `high_value`), and
`total`, required to approve `high_value` and always checked exactly.

Before the stream starts, errors are normal JSON: `401`, `404`, `409
conversation_busy`, `422`, `429 rate_limited`, `503 agent_not_configured`.

### Events

`event: <name>` and one line of JSON `data:`. Lines starting with `:` are
keep-alives. `EventSource` cannot send a POST or a token: use `fetch`.

| Event | Data |
|---|---|
| `status` | `conversation_id`, `state`. Always first |
| `text` | `delta`: append to the reply |
| `tool_call` | `id`, `tool`, `label` (readable), `arguments` |
| `tool_result` | `id`, `tool`, `ok`, `summary`, `error_code` |
| `cart` | The cart after a change: `restaurant`, `items`, `subtotal`, `taxes`, `delivery_fee`, `total`, `budget`, `eta_minutes`, `issues` |
| `clarification` | `question`, `options` (the question also arrives as `text`) |
| `confirmation_request` | `step`, `preview_ref`, `total`, `requires_second_approval`, `expires_at`, `restaurant`, `items`, amounts, ETA, `address` |
| `confirmation_reset` | `reason`: `cart_changed`, `limits_changed`, `changed`, `expired`, `declined`, or an order error code. Remove the button |
| `order` | The placed order: `reference`, `status`, `total`, `items`, `timeline`... |
| `error` | `code`, `message`, `retryable` |
| `done` | `state` and `usage` (`model_calls`, `tool_calls`, tokens, `latency_ms`). Always last; everything is saved |

`error` codes of the agent itself: `llm_rate_limited`, `llm_timeout`,
`llm_unavailable`, `tools_unavailable`, `agent_gave_up`,
`preview_not_current`, `result_unknown`, `internal_error`. Tool errors keep
their MCP codes; the agent adds `tool_not_allowed`, `dish_not_shown`,
`restaurant_not_shown`, `request_limit_broken`, `limit_not_loosened`,
`cancel_not_requested`, `tool_unavailable`. With `llm_rate_limited`, the
message says after how many minutes to try again.

The easiest way to try it is `python scripts\agent_chat.py`. By hand:

```powershell
$base = "http://127.0.0.1:8000"
$t = (Invoke-RestMethod "$base/api/eval/token" -Method Post -ContentType "application/json" -Body '{"diet":"veg","allergens":["peanuts"],"city":"Bengaluru","budget":500}').token
$id = (Invoke-RestMethod "$base/api/agent/conversations" -Method Post -Headers @{Authorization="Bearer $t"}).id
'{"message":"something spicy under 300"}' | curl.exe -N -X POST "$base/api/agent/conversations/$id/messages" -H "Authorization: Bearer $t" -H "Content-Type: application/json" --data-binary "@-"
```
