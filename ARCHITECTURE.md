# Architecture

> **Status:** sections marked ✅ are implemented and tested (Phase 1: the
> foundation; Phase 2: the dataset pipeline; Phase 3: the database model and
> seed; Phase 4: accounts, profile, eval tokens and the authentication part
> of the security model; Phase 5: catalogue search, menus, ETA and opening
> hours). Everything else is the planned design. A section is marked
> implemented only after it has been tested. The reasons behind each choice
> are in [`docs/DECISIONS.md`](docs/DECISIONS.md).

## 1. Big picture

```
 Browser (React + MUI)                 External AI client (any MCP client)
        │  REST + SSE                              │  Streamable HTTP, Bearer token
        ▼                                          ▼
 ┌───────────────────────── FastAPI application ─────────────────────────┐
 │  /api/*  REST routes        /api/agent/* (SSE)        /mcp  MCP server │
 │        │                         │                         │          │
 │        │                 Gemini agent loop ── MCP client ──┘          │
 │        │                 (manual tool calling)                         │
 │        ▼                                                    ▼          │
 │  ───────────────────────── Service layer ───────────────────────────  │
 │  auth · profile · catalog · cart · orders · confirmation · guards     │
 │  (ALL business rules and safety checks live here)                      │
 │        ▼                                                               │
 │  SQLAlchemy 2.x models + Alembic migrations                            │
 └────────┬───────────────────────────────────────────────────────────────┘
          ▼
      PostgreSQL in production / SQLite in local development
      (timestamps always stored in UTC; see D-008)
```

## 2. Layers and their single responsibility

| Layer | Responsibility | Must NOT contain |
|---|---|---|
| REST routes (`/api`) | Parse request, call a service, shape the response | Business rules |
| MCP tools (`/mcp`) | Authenticate the bearer token, call a service, return result | Business rules |
| Agent | Talk to Gemini, decide which MCP tool to call, stream events | Direct DB access or safety rules |
| Services | All business logic and every safety check | HTTP or MCP details |
| Models / DB | Tables, constraints, migrations | Business logic |

Why: the web agent, external MCP clients and the REST API all reach the same
service functions, so a rule (for example "never add an allergen to the cart")
is written once and cannot be bypassed by choosing a different entry point.

## 2a. ✅ Backend foundation (Phase 1)

```
request ─► RequestContextMiddleware ─► CORSMiddleware ─► route ─► service ─► DB
           (request id, access log)    (explicit origins)
errors  ─► exception handlers ─► {"error": {"code", "message", "details", "request_id"}}
```

| Concern | Where | What it does |
|---|---|---|
| Settings | `app/core/config.py` | Reads env vars and `.env`; safe dev defaults; **production refuses insecure values** |
| Lifespan | `app/main.py` | Startup: logging, DB engine, connectivity check. Shutdown: closes DB connections |
| Logging | `app/core/logging.py` | Text (dev) or JSON (prod) lines, each tagged with the request id |
| Request ids | `app/core/middleware.py` | Accepts a safe `X-Request-ID` or generates one; echoes it in the response |
| Errors | `app/core/errors.py` | One JSON error shape; 500s never reveal internals |
| CORS | `app/main.py` | Only origins listed in `CORS_ORIGINS`; `*` is rejected; no credentialed CORS |
| Database | `app/db/` | Sync SQLAlchemy 2.x; SQLite or PostgreSQL; `UTCDateTime` column type |
| Migrations | `backend/alembic/` | URL from settings (never in `alembic.ini`); batch mode on SQLite |
| Health | `/health`, `/ready` | Liveness (no DB) vs readiness (DB check, 503 when down) |

## 2b. ✅ Frontend foundation (Phase 1)

```
main.tsx ─► App (ThemeProvider + CssBaseline + RouterProvider)
              └─ routes.tsx: "/" ─► RootLayout ─► HomePage
                              unknown URL / render error ─► ErrorPage
HomePage ─► BackendStatusCard ─► useBackendStatus ─► api/health.ts ─► api/client.ts ─► fetch
```

- `api/client.ts` is the only place that calls `fetch`. It adds the base URL,
  an optional bearer token and a timeout, and turns every failure into an
  `ApiError` that carries the backend's error `code` and `request_id`.
- Only `VITE_`-prefixed variables reach the browser, and none of them is a
  secret.

## 2c. ✅ Dataset pipeline (Phase 2)

```
fetch_dataset.py ─► extract.safe_extract_zip ─► data/raw/twiggy_genie_v1/  (SHA-256 pinned, not committed)
validate_dataset.py ─► validate.validate_dataset ─► ValidationReport (errors / warnings / infos + facts)
prepare_dataset.py ─► manifest.prepare_dataset ─► normalize.normalize_dataset ─► data/processed/*.json + manifest.json
```

| Module | Responsibility |
|---|---|
| `app/dataset/source.py` | Official URL, pinned checksums, paths |
| `app/dataset/extract.py` | Safe ZIP extraction (no zip slip, links, bombs, unexpected files) |
| `app/dataset/raw.py` | Strict Pydantic models of the source records; JSON and CSV readers |
| `app/dataset/validate.py` | All data-quality checks; measured facts; intent analysis |
| `app/dataset/injection.py` | Generic prompt-injection rules; `safe_description` |
| `app/dataset/opening_hours.py` | `HH:MM-HH:MM` parsing, ranges past midnight |
| `app/dataset/normalize.py` | Canonical records (schema 1.0.0) and policies P01 to P15 |
| `app/dataset/manifest.py` | Deterministic output files and `manifest.json` |
| `app/domain/dietary.py` | Diet/allergen vocabulary, synonym tables, fail-closed safety rules |
| `app/domain/geography.py` | Cities, alias table, haversine distance |

`app/domain/` is shared vocabulary: the catalogue, cart guards, MCP tools and
agent in later phases use the same tables and rules, so there is one
definition of "safe". Details: [`docs/DATASET.md`](docs/DATASET.md).

## 2d. ✅ Database model (Phase 3)

Fifteen tables, created by one Alembic migration
(`backend/alembic/versions/20261222_e8e96910069f_initial_schema.py`) from the
models in `backend/app/models/`. The same migration runs on SQLite (local)
and PostgreSQL (production, CI). Every rule below is enforced **by the
database**, so a bug in a service or a raw SQL statement still cannot store
an impossible cart or order. The services in later phases are the first line
of defence; these constraints are the last one.

### Entity-relationship diagram

```mermaid
erDiagram
    users ||--o| user_profiles : "has (1:0..1)"
    user_profiles ||--o{ user_allergens : declares
    users ||--o{ delivery_addresses : has
    users ||--o{ carts : owns
    carts ||--o{ cart_items : contains
    dishes ||--o{ cart_items : "is in"
    users |o--o{ cart_items : "added_by (group orders)"
    restaurants ||--o{ dishes : serves
    dishes ||--o{ dish_allergens : declares
    restaurants |o--o{ carts : "is the restaurant of"
    users ||--o{ order_confirmations : requests
    carts ||--o{ order_confirmations : "is previewed by"
    users ||--o{ orders : places
    order_confirmations ||--o| orders : "authorises (once)"
    carts ||--o| orders : "becomes (once)"
    restaurants ||--o{ orders : fulfils
    orders ||--|{ order_items : "snapshots"
    dishes ||--o{ order_items : "was"
    orders ||--|{ order_status_events : "history"
    users ||--o{ conversations : has
    conversations ||--o{ conversation_messages : contains
```

### Tables

| Table | Primary key | What it holds | Owner |
|---|---|---|---|
| `users` | UUID | Account: type (`registered` / `eval`), email, password hash, active flag | user |
| `user_profiles` | `user_id` | Diet, city, default budget, `preferences` JSON (extension point) | user |
| `user_allergens` | (`user_id`, `allergen`) | One row per allergen the user must avoid | user |
| `delivery_addresses` | UUID | Address text, city, pincode, coordinates and their source, default flag | user |
| `restaurants` | official id (`R001`) | Dataset fields; raw and safe description; opening hours; `is_open` | dataset |
| `dishes` | official id (`D0001`) | Dataset fields; price in paise; diet class; Jain flag; `is_available` | dataset (+ app) |
| `dish_allergens` | (`dish_id`, `allergen`) | One row per declared allergen | dataset |
| `carts` | UUID | Owner, status, the cart's restaurant, `version` | user |
| `cart_items` | integer | Dish, its restaurant, quantity, `added_by_user_id` | user |
| `order_confirmations` | UUID | Token **digest**, cart id + version + fingerprint, total, stage, expiry, consumed time | user |
| `orders` | UUID | Reference, status, address/ETA/money **snapshots**, lifecycle timestamps | permanent |
| `order_items` | integer | Snapshot of each line: name, unit price, quantity, line total, diet and allergens | permanent |
| `order_status_events` | integer | Append-only status history (who/what moved the order on, and when) | permanent |
| `conversations` | UUID | One chat with the agent | user |
| `conversation_messages` | integer | Ordered messages; tool name and payload; token and latency usage | user |

### Keys, money, time and vocabularies

- **Official ids are primary keys** for restaurants and dishes (`R001`,
  `D0001`), so the seed cannot create a duplicate and every log line, test
  and eval result refers to the dataset's own ids. User-owned rows use random
  UUIDs, so ids reveal nothing and cannot be guessed (D-023).
- **Money is integer paise** (`*_paise` columns; ₹343 is `34300`). There
  is no floating point anywhere in a price or total (D-021, `app/domain/money.py`).
- **Timestamps** are `UTCDateTime` columns (`TIMESTAMP WITH TIME ZONE` on
  PostgreSQL): naive datetimes are rejected and values always come back as
  aware UTC. IST is only for display.
- **Fixed vocabularies** (diet, city, statuses, allergens, ...) are VARCHAR
  columns with a CHECK constraint listing the allowed values, built from the
  Python enums. **Allergens are rows**, not a JSON list, so "dishes without
  peanut" is an indexed query and an unknown allergen cannot be stored (D-026).
- **Unknown is not empty.** `dishes.allergen_status` is `declared` or
  `unknown`. A declared dish with no rows contains none of the seven
  allergens; an `unknown` dish is never treated as safe (policy P08).

### Integrity rules and how they are enforced

| Rule | Enforcement |
|---|---|
| At most one **active cart** per user | Partial unique index `uq_carts_one_active_per_user` (`WHERE status = 'active'`) |
| A cart holds dishes from **one restaurant** | Composite FKs: `cart_items(dish_id, restaurant_id)` → `dishes(id, restaurant_id)` and `cart_items(cart_id, restaurant_id)` → `carts(id, restaurant_id)`. The cart cannot switch restaurant while it has items (D-022) |
| Quantity 1 to 50; a dish once per cart | `CHECK quantity BETWEEN 1 AND 50`; `UNIQUE (cart_id, dish_id)` |
| A cart edit after a preview is detected | `carts.version` (SQLAlchemy optimistic locking); a confirmation stores the version and a fingerprint of the cart |
| One cart → at most one order; one confirmation → at most one order | `UNIQUE orders.cart_id`, `UNIQUE orders.confirmation_id` |
| Orders above ₹2,000 need the extra confirmation | `CHECK (total_paise > 200000) = (stage <> 'standard')` on confirmations; `CHECK is_high_value = (total_paise > 200000)` on orders |
| Totals add up | `CHECK total = subtotal + taxes + delivery_fee`; `CHECK line_total = unit_price × quantity` |
| Jain implies vegetarian | `CHECK NOT (jain_friendly AND veg_type <> 'veg')` on dishes |
| Lifecycle timestamps match the status | e.g. `CHECK (status = 'delivered') = (delivered_at IS NOT NULL)` |
| One default address per user | Partial unique index (`WHERE is_default`) |
| Ranges | Ratings 0 to 5, spice 0 to 5, coordinates, prices > 0, budgets ₹0.01 to ₹1,00,000, token digest = 64 hex chars, and others (75 CHECK constraints in total) |

Every constraint has a stable name (`ck_orders_total_is_sum_of_parts`, ...)
from the naming convention in `app/db/base.py`; the tests assert that the
right constraint fires, by name.

### Placed orders are immutable

An order copies everything it needs when it is placed: restaurant name, each
dish's name, price, diet class and allergens, the delivery address and
coordinates, the ETA and the money breakdown. Menu or profile changes later
never alter it. Two independent layers protect these copies (D-025):

1. **ORM guard** (`app/models/order.py`, `before_flush`): app code that
   changes a snapshot column, edits an item or event, or deletes any of them
   gets `ImmutableRecordError` before any SQL is sent.
2. **Database triggers** (created by the migration, separately for SQLite
   and PostgreSQL): `orders` can only `UPDATE` the lifecycle columns
   (`status`, `delivered_at`, `cancelled_at`, `cancellation_reason`,
   `updated_at`) and cannot be deleted. `order_items` and
   `order_status_events` accept no `UPDATE` or `DELETE` at all. A test
   compares the trigger's column list with the model, so a new order column
   cannot silently escape protection.

### Deletion policies

| When this is deleted | These are | How |
|---|---|---|
| A user **without** orders | profile, allergens, addresses, carts and items, confirmations, conversations and messages: all deleted | `ON DELETE CASCADE` |
| A user **with** orders | refused; deactivate the account (`is_active = false`) instead | `orders.user_id ON DELETE RESTRICT` |
| An order, order item or status event | refused, always | triggers + ORM guard |
| A restaurant or dish referenced by a cart, order or dish | refused | `ON DELETE RESTRICT` |
| A dish nobody references | its allergen rows go with it | `ON DELETE CASCADE` |
| A group-order contributor | their cart items stay; `added_by_user_id` becomes NULL | `ON DELETE SET NULL` |

The seed never deletes anything (below), and nothing in the app deletes
catalogue rows.

### Confirmations (schema for M3/M5; issued by the MCP phase)

`order_confirmations` stores a **SHA-256 digest** of the confirmation ID,
never the ID itself, so a database leak does not leak usable IDs (D-028). A
row binds the ID to the user, the cart, the cart's `version`, a fingerprint
of the cart contents and the total, and has an `expires_at` and a
`consumed_at`. `stage` is `standard` for totals up to ₹2,000, and
`high_value_pending` then `high_value_confirmed` (with a timestamp) above
it. Checking all of these at `place_order` is service logic for the MCP
phase; the columns and constraints exist now.

### Extension points (no empty tables)

- **Preferences:** `user_profiles.preferences` (JSON, default `{}`) for
  remembered likes and dislikes, until their shape is known.
- **Group orders:** `cart_items.added_by_user_id` records who added each
  line. Shared links and membership will be a table when the feature is
  built.
- **Conversation traces:** `conversation_messages.tool_name`,
  `tool_payload` and the usage columns hold readable tool-call traces and
  the cost and latency figures for the evaluation.

### Indexes

Besides the primary keys and unique constraints: `restaurants (city,
cuisine)`; `dishes (restaurant_id)`, `dishes (base_name)`; `dish_allergens
(allergen)`; `carts (user_id, status)`; `cart_items (dish_id)`;
`order_confirmations (cart_id)`, `(user_id, expires_at)`; `orders (status)`,
`(user_id, placed_at)`; `order_items (dish_id)`; `order_status_events
(order_id, occurred_at)`; `conversations (user_id, updated_at)`;
`delivery_addresses (user_id)`.

### Seeding the catalogue

```
data/processed/*.json + manifest.json
   │  app/dataset/processed.py: load_processed_dataset()
   │     checks every file's SHA-256, schema version, record counts
   ▼
app/services/catalog_seed.py: seed_catalog(session, dataset) -> SeedReport
   │     insert new ids · update changed dataset values · count unchanged
   ▼
backend/scripts/seed_database.py   (one transaction; --dry-run rolls back)
```

- **Idempotent:** a second run reports 0 inserted and 0 updated.
- **Dataset-owned columns** are kept equal to the dataset. **App-owned
  columns** (`dishes.is_available`, `dishes.description`) are set on insert
  and never overwritten (D-027).
- **Never deletes:** ids in the database that are not in the dataset are
  only reported. Users, carts and orders are never read or written.
- **Safety checks before writing:** the database must be at the latest
  migration (exit code 3), the processed files must match their manifest
  (exit 2), and `APP_ENV=production` needs `--allow-production` (exit 4).

## 2e. ✅ Accounts and authentication (Phase 4)

```
 request ──► route (app/api/routes/*.py)       parse + validate body (app/schemas)
               │  CurrentUser dependency        app/api/deps.py
               │    └─ auth_service.user_from_token(token)
               │         1. decode_access_token: signature, ONE algorithm,
               │            iss, aud, iat/nbf/exp, all claims present (app/core/tokens.py)
               │         2. database: user exists, is_active, token_version
               │            and account type match the token
               ▼
             service (app/services/*.py)        business rules + one transaction
               │
               ▼
             models / database                  constraints as the last line of defence
```

| Endpoint | Service | What it does |
|---|---|---|
| `POST /api/auth/register` | `auth_service.register_user` | Argon2id hash, profile, optional address; `409` on a duplicate (also caught at the database) |
| `POST /api/auth/login` | `auth_service.login` | Same answer and similar timing for "no such email" and "wrong password"; rate limited; upgrades old hashes |
| `GET /api/auth/me` | `auth_service.account_out` | The token's account |
| `POST /api/auth/logout` | `auth_service.logout` | `token_version += 1`, which revokes every token of the user |
| `GET/PATCH /api/profile` | `profile_service` | Diet, allergens, city, budget, one default address |
| `POST /api/eval/token` | `eval_service.create_eval_user_token` | Fresh `eval` user + profile + reference-point address, one transaction |

Main modules:

- `app/core/passwords.py`: Argon2id (RFC 9106 low-memory profile), plus a
  dummy verification for unknown emails.
- `app/core/tokens.py`: JWT creation and verification. No database access.
- `app/core/rate_limit.py`: sliding-window limiters, one set per app instance.
- `app/schemas/fields.py`: shared validated inputs. Diet, city, allergens and
  budget are normalised with the same `app/domain` tables as the dataset
  pipeline, and errors never echo the submitted value.
- `app/services/profile_service.py`: city must have restaurants in the
  database; the reference point (P05) is computed from them; addresses must
  lie within 40 km.

Schema additions (migration `82750b543ae4`): `users.token_version` and
`user_profiles.untracked_allergens`. Decisions: D-030 to D-036.

## 2f. ✅ Catalogue, ETA and opening hours (Phase 5)

```
 GET /api/restaurants?...      app/api/routes/catalog.py   (thin: parse, call, return)
   │  OptionalUser: no header → anonymous; bad token → 401 (never anonymous)
   │  Now: the clock, a dependency so tests can freeze it
   ▼
 catalog_service.resolve_context        profile + request → rules (only stricter)
   │   diet = strictest · allergens = union · max price = min(request, budget)
   │   city + delivery location from the profile (or the request when anonymous)
   ▼
 one SQL query                          city, cuisine, restaurant rating
   │   dishes + restaurant (contains_eager) + allergens (selectinload)
   ▼
 for each dish (Python)
   │   restaurant_availability   is_open AND inside hours in Asia/Kolkata   domain/opening_hours.py
   │   EtaModel.travel           Haversine distance → minutes at DELIVERY_SPEED_KMH   domain/eta.py
   │   dish_rejection_reasons    diet, allergens, price, spice, rating, ETA, words   domain/dish_filter.py
   ▼
 stable sort (… , id) → offset/limit → response models (app/schemas/catalog.py)
```

| Module | Responsibility |
|---|---|
| `app/domain/eta.py` | `Coordinates` (rejects NaN, ∞, out-of-range, booleans), `distance_km`, `travel_minutes`, `dish_eta_minutes`, `cart_prep_minutes`, `cart_eta_minutes`, `EtaModel`. Pure functions, no database |
| `app/domain/opening_hours.py` | `OpeningHours` (also used by the dataset pipeline) and `hours_status(hours, now)`: open now? closes when? opens next when? Overnight ranges included |
| `app/domain/dish_filter.py` | `DishCriteria` and `dish_rejection_reasons`: the one place that decides whether one dish suits a set of rules; `search_tokens` and `text_matches` for search words |
| `app/services/catalog_service.py` | Context merge, availability, search, menu, details, cities, cuisines, `ensure_accepting_orders` (for the ordering phase) |
| `app/schemas/catalog.py` | Strict query models (unknown parameters → 422) and response models; `listing_text` labels restaurant text as untrusted |

Rules worth knowing:

- **Same dish:** every filter is checked against one dish (D-038).
- **Defaults:** what you can order now. Restaurants not accepting orders
  and unavailable dishes appear only when asked for, and a note counts the
  hidden restaurants.
- **Direct lookups** (`/restaurants/{id}`, `/menu`, `/dishes/{id}`) work
  across cities, without ETA outside your city (D-042).
- **ETA** = prep + travel. Cart prep = the slowest line, with portions of
  one dish cooked in batches (D-039). **Hours** in Asia/Kolkata, enforced by
  default (D-040).
- **No schema change:** Phase 5 adds no tables or columns (`alembic check`
  is clean). New settings: `DELIVERY_SPEED_KMH`, `ETA_PORTIONS_PER_BATCH`,
  `ENFORCE_OPENING_HOURS`.

Decisions: D-037 to D-042.

## 3. Security model (M1, M3, M5)

✅ = implemented and tested (Phases 4–5). The rest is planned.

- ✅ **Who is calling.** Every protected route depends on `CurrentUser`,
  which verifies the bearer token (signature, single allowed algorithm,
  issuer, audience, expiry, required claims) and then loads the user from
  the database. Deleted or disabled users, logged-out tokens (version
  mismatch) and a forged account type are refused. All failures get the
  same `401` message; the reason is logged without the token.
- ✅ **Per-user isolation.** A user id is never taken from a URL, body or
  query. The only ids in URLs are public catalogue ids (`{restaurant_id}`,
  `{dish_id}`), on an explicit allow-list checked by a test. Every request
  body and catalogue query refuses unknown fields such as `user_id`. Services receive the
  authenticated `User` object. Tests show that one user's actions never
  touch another's data. ⬜ Carts and orders (ordering phase) must follow the same
  rule: every query filters by the authenticated user's id. A user id from
  LLM output is never trusted.
- ✅ **Passwords.** Argon2id, never stored, logged or returned. Weak and
  very common passwords are refused. Login failures are uniform and
  throttled per IP and per (IP, email).
- ✅ **Eval tokens.** `POST /api/eval/token` creates a fresh, isolated
  `eval` user per request. That user has no email, no password and no
  privileges (there is no admin role). The endpoint is rate limited per IP,
  generously enough for evaluation runs. ⬜ `/mcp` will accept the same
  tokens through the same `user_from_token` (MCP phase).
- ✅ **Abuse protection.** Rate limits on login, registration and eval
  tokens (in memory, per process; D-032). Request size is bounded by
  length caps on every string and list.
- ✅ **No secrets in logs.** Logs carry user ids only: never emails,
  passwords, tokens or addresses (tested by capturing real log output).
  Validation errors never echo input.
- ✅ **Production settings.** The app refuses to start in production with a
  development or short JWT secret, SQLite, a weak database password,
  non-https URLs or a missing Gemini key. The JWT secret must be at least
  as long as the hash (RFC 7518).
- ✅ **Safe search (Phase 5).** Catalogue results for a logged-in user
  always apply the profile's diet, allergens (including untracked ones)
  and budget. A query parameter can tighten them but never loosen them. An
  invalid token is a `401`, never a fallback to anonymous. Tested against
  an independent oracle on all 40 official intent profiles.
- ⬜ **Guards in code, not prompts.** Allergen, diet and budget checks will
  run in the service layer on add-to-cart, preview and place, through the
  same `dish_rejection_reasons` as search. The LLM cannot
  override them, whatever it is told. `untracked_allergens` (fish,
  sesame…) mean that no dish is ever confirmed safe for those allergies.
- ⬜ **Confirmation IDs.** `preview_order` will issue a random,
  unguessable, short-lived, single-use confirmation ID bound to the user
  and to the exact cart contents and total. `place_order` will reject
  missing, expired, reused, foreign or stale IDs.
- ⬜ **High-value orders.** Orders above ₹2,000 will need an additional
  explicit confirmation step before `place_order` succeeds.
- ✅ **Restaurant text in API responses (Phase 5).** The raw dataset
  description is never returned; only the cleaned `safe_description`,
  inside `listing_text` with `trust: "untrusted_restaurant_text"`. Tested
  on all 8 injected official restaurants and on a hostile test listing.
  Search words are matched in Python, so SQL wildcards mean nothing.
- ⬜ **Prompt injection.** Restaurant descriptions, menu text and user input
  are treated as untrusted data. They will be passed to the model as
  clearly delimited data, never as instructions, and no text inside them
  can change what the service layer allows.
- ✅ **Secrets.** API keys live only in server-side environment variables and
  never reach the frontend.

## 4. Planned domain flow

```
search_restaurants → get_menu → add_to_cart (guards) → view_cart
  → preview_order (guards + confirmation ID) → place_order (verify ID)
  → track_order / cancel_order
```

✅ `search_restaurants` and `get_menu` exist as services since Phase 5;
the MCP tools will call them. The order lifecycle is simulated (no real restaurant or payment). The
statuses exist in the schema: `placed → preparing → out_for_delivery →
delivered`, or `cancelled`. Each change is appended to
`order_status_events`. The timing rules will be documented here once
implemented.

## 5. Open dependencies

- ~~The official challenge dataset~~: available since Phase 2 and imported
  into the database by the Phase 3 seed. ~~ETA travel speed~~: decided in
  Phase 5 (D-039, configurable). Whether opening hours stay enforced in
  the deployed app is a deployment decision (D-040).
- The official sample intents drive the evaluation script (M6).
- The hosting provider must keep the app live until 31 January 2027 without
  paid resources unless explicitly approved.
