# Architecture

> **Status:** sections marked ✅ are implemented and tested (Phase 1: the
> foundation; Phase 2: the dataset pipeline; Phase 3: the database model and
> seed; Phase 4: accounts, profile, eval tokens and the authentication part
> of the security model; Phase 5: catalogue search, menus, ETA and opening
> hours; Phase 6A: the cart; Phase 6B: orders; Phase 7: the MCP server;
> Phase 8: the ordering agent; Phase 9: the web pages). Everything else is the
> planned design. A section is marked implemented only after it has been tested. The reasons behind each choice
> are in [`docs/DECISIONS.md`](docs/DECISIONS.md).

## 1. Big picture

```
 Browser (React + MUI)                 External AI client (any MCP client)
        │  REST + SSE                              │  Streamable HTTP, Bearer token
        ▼                                          ▼
 ┌───────────────────────── FastAPI application ─────────────────────────┐
 │  /api/*  REST routes        /api/agent/* (SSE)        /mcp  MCP server │
 │        │                         │                         │          │
 │        │                 AI agent loop ────── MCP client ──┘          │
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
| Agent (`app/agent`) | Talk to the AI model (Groq), run its allowed tool requests through `/mcp`, decide what counts as the user's approval, stream events | Its own copy of cart, order or profile rules; any way to order that does not go through `/mcp` |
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
| Database | `app/db/` | Sync SQLAlchemy 2.x; SQLite or PostgreSQL; `UTCDateTime` column type; `begin_change()` lets SQLite writers queue (D-066) |
| Migrations | `backend/alembic/` | URL from settings (never in `alembic.ini`); batch mode on SQLite |
| Health | `/health`, `/ready` | Liveness (no DB) vs readiness (DB check, 503 when down) |

## 2b. ✅ Frontend (foundation: Phase 1, features: Phase 9)

```
App (theme, router)
 └─ AppFrame    AuthProvider ► NotificationProvider ► ┌ one user ───────────────────────────────┐
     │                                                │ ProfileProvider ► CartProvider ► Genie  │
     │                                                └─────────────────────────────────────────┘
     └─ RootLayout (top bar; on phones also a bottom bar)
         ├─ everybody:     /   /login   /register   /restaurants   /restaurants/:id
         └─ RequireAuth:   /cart   /checkout   /orders   /orders/:reference
                           /genie/:id?   /profile   /profile/address

page ─► context or hook ─► src/api/<area>.ts ─► api/client.ts ─► fetch ─► backend
```

| Folder in `frontend/src` | What it holds |
|---|---|
| `api/` | One small function per backend endpoint. `client.ts` is the only place that calls `fetch`: base URL, token, timeout, and one error type (`ApiError` with the backend's `code`). `session.ts` keeps the login, `sse.ts` reads event streams |
| `context/` | What several pages share: login, notices, profile, the cart, the chats |
| `features/<area>/` | The parts of one area: `auth`, `profile`, `catalog`, `cart`, `genie`, `orders`, `home` |
| `pages/` | One component per address, downloaded when first opened |
| `components/`, `hooks/`, `utils/` | Small reusable pieces; `useResource` loads, `useSubmit` saves |
| `types/` | The shapes of the backend's JSON |
| `theme.ts` | Colours (light and dark), font, sizes: the design in one file |

**Rules that hold everywhere**

- **The server decides, the page shows** (D-064). Prices, ETA, suitability,
  `issues`, `ready_for_checkout` and `can_cancel` come from the API.
- **One cart.** `CartProvider` holds the only copy. The cart page, the panel
  beside a menu and the one beside the chat all show it. Every change returns
  the new cart. It is loaded again after each `cart` event of the chat, and
  when the user returns to the tab, because an MCP client may have changed it.
- **One change at a time.** A second click while saving does nothing. Each
  change has an `Idempotency-Key`; a lost answer is asked for once more with
  the same key.
- **Refusals that need a decision become a question.** Over budget: the
  user may allow an amount for this one order (D-053). Another restaurant: the
  user may empty the cart. Everything else is explained in a notice.
- **A new user starts clean.** The providers of one user have the user id as
  their `key`, so React throws away cart, profile and chats at logout.
- **Filters live in the address** (`filters.ts`), so Back, reload and sharing a
  link work.
- **Nothing secret is built in.** Vite copies only variables whose name starts
  with `VITE_` into the published files, and the only one we have is the
  backend's address. A browser test searches the published files for keys.

**The chat** (`features/genie`): `store.ts` sends messages and reads the event
stream; `chat.ts` holds pure functions that turn events into what is on
screen. The store lives outside the page, so a reply keeps arriving while the
user looks at a menu. If the stream breaks, the store asks for the saved
conversation and never sends the message again by itself. Tool traces show
name, status and the server's short summary. The server never sends secrets
there; an argument named like one (`token`, `confirmation…`) would be left out
all the same.

**Approval**: the preview card and the checkout page share the same
second step (`SecondApproval.tsx`). A preview that ran out of time, or whose
cart has changed, loses its button.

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

## 2g. ✅ Cart (Phase 6, audited in Phase 6A)

```
route (app/api/routes/cart.py)        authenticate, parse a strict body, call the service
  └─ cart_service._write              ONE transaction per change:
       1. lock the user's active cart  (PostgreSQL FOR UPDATE / SQLite write lock)
       2. Idempotency-Key replay?      → stored result, nothing changes   (idempotency_service)
       3. checks, then the change      closed · available · diet · allergens · quantity
                                       · delivery city · one restaurant   (dish_filter, catalog_service)
       4. version +1, invalidate open confirmations
       5. re-price, budget rule        (domain/pricing.py: food + 5% GST + delivery fee)
       6. remember the result, commit  any refusal = rollback = nothing changed
```

- **One active cart per user** (partial unique index) holding **one
  restaurant** (composite foreign keys, D-022/D-045).
- **Adding** food (add, increase, replace) runs every check; **removing**
  food is always allowed, so an invalid cart can be repaired. Reading the
  cart re-runs the checks and lists what is wrong in `issues`.
- **Budget** = the profile's default budget, compared with the payable
  total; only increases are refused, and only `PATCH /api/profile` raises
  it (D-048).
- **Races** are retried 3 times, then `409 cart_conflict` (D-049).
- **Timestamps** that a CHECK compares come from one clock reading, or are
  clamped (D-050).
- New table `idempotency_records` and `order_confirmations.invalidated_at`
  (migration `c4d7d33d632a`): **16 tables**. New settings:
  `TAX_RATE_BASIS_POINTS`, `DELIVERY_FEE_BASE_PAISE`,
  `DELIVERY_FEE_INCLUDED_KM`, `DELIVERY_FEE_PER_KM_PAISE`,
  `IDEMPOTENCY_TTL_HOURS`.

Decisions: D-043 to D-050. Open questions about the official intents: D-051.
Phase 6B adds an explicit per-cart **budget authorization** (D-053): three
columns on `carts`, set only by `PUT /api/cart/budget-authorization`.

## 2h. ✅ Orders (Phase 6B)

```
route (app/api/routes/orders.py)       authenticate, parse a strict body, call the service
  └─ order_service
       preview_order      lock cart · every cart rule · price · ETA
                          → confirmation (only SHA-256 stored; bound to user, cart id+version,
                            total, expiry, max_total, 5 section digests)        D-052
       confirm_high_value total > ₹2,000: the exact total, a separate request   D-052
       place_order        lock cart · confirmation open? · stage? · cart version
                          · every cart rule again · section digests · max_total
                          → consume (conditional UPDATE) · order + items + "placed" event
                          · cart checked out                         ONE transaction
       get_order / list   lifecycle brought up to date (domain/order_lifecycle.py) D-055
       cancel_order       lock order · lifecycle up to date · placed/accepted only
```

- **Fail closed.** A confirmation that fails any check after the cart lock
  is invalidated, so it cannot become valid again; a new preview replaces
  the older ones.
- **Exactly one order per confirmation**: the cart lock serialises
  checkouts; the conditional UPDATE lets one request consume it; UNIQUE
  `orders.confirmation_id` and `orders.cart_id` are the last line.
- **Immutable snapshots** (D-025): items, prices, address and ETA are
  copied into the order; triggers and the ORM guard protect them.
- **Lifecycle** (D-055): `placed → accepted (+1 min) → preparing (+2 min) →
  out_for_delivery (+prep) → delivered (ETA)`, or `cancelled` while placed
  or accepted. Steps are saved on read, once each (UNIQUE
  `(order_id, status)`), with their scheduled times, under a row lock.
- **Clocks.** Every timestamp of a row comes from the request's one clock
  reading, clamped to the row's `created_at` where a CHECK compares them
  (D-050).
- Migration `629ce2d60047`: `accepted` status, UNIQUE event status,
  budget-authorization columns, `max_total_paise` and `section_digests`.
  On SQLite it rebuilds two tables and re-creates their triggers. New
  setting: `BUDGET_AUTHORIZATION_TTL_SECONDS`.

## 2i. ✅ MCP server (Phase 7)

```
POST /mcp ─ request id ─ CORS ─ bearer check (401) ─ SDK transport ─ _call_tool
                                                                        │
   strict arguments ─ user reloaded from THIS token ─ handler ─ one service
```

| File (`backend/app/mcp_server/`) | Role |
|---|---|
| `server.py` | The SDK's `Server`, tool definitions, results and errors, the `/mcp` ASGI endpoint started by the app's lifespan |
| `auth.py` | `TwiggyTokenVerifier`: the REST API's `user_from_token` behind the SDK's bearer middleware |
| `schemas.py` | Strict argument models, reusing the field types of `app/schemas` |
| `tools.py` | 13 tools; each handler calls one service function |
| `wording.py` | Server instructions; REST endpoint names in service messages become tool names |

- **Stateless (D-056).** No `Mcp-Session-Id`, no user remembered between
  requests. Restarts and several workers need no shared MCP state.
- **No business logic.** A handler renames arguments and calls
  `catalog_service`, `cart_service` or `order_service`, the functions the
  REST routes call.
- **Threads.** Services are synchronous, so tools run in worker threads
  with one database session each.
- **Definitions are code.** Names, descriptions and schemas are built once
  at import. No database text can reach them.

## 2j. ✅ The ordering agent (Phase 8)

```
POST /api/agent/conversations/{id}/messages            (login, rate limit, lease)
   │  background task ─► AgentTurn ─► SSE queue ─► browser
   ▼
connect to /mcp with THIS user's token ─► view_cart ─► is a preview waiting?
   │                                                        │
   │ message is a clear yes / no  ─── CODE decides ─────────┤
   │                                                        ▼
   │                             place_order through /mcp, or ask again
   ▼ anything else
 Model  ─► asks for tool calls ─► allowlist ─► request limits ─► typed check ─► /mcp
   ▲                                                                            │
   └──────────────── shortened result (no descriptions, address or ids) ◄───────┘
   at most 8 rounds, 5 failures, 120 s; the last round has no tools
```

| File (`backend/app/agent/`) | Role |
|---|---|
| `orchestrator.py` | One turn from message to `done`; the only caller of `place_order` |
| `approval.py` | Is this message a clear yes, a clear no, or neither? |
| `constraints.py` | Limits of this request (total, ETA, diet, allergens): read, keep, tighten, check |
| `checkout.py` | The state machine, and the in-memory vault for confirmation ids |
| `tools.py` | Allowlist, short tool definitions for the model, argument checks, shortened results |
| `mcp_gateway.py` | The official MCP client, timeouts, one safe retry |
| `llm.py` | The only file that talks to Groq; waits when Groq says "try again in N seconds" |
| `prompts.py`, `text.py` | System prompt, per-turn facts, fixed messages in three languages |

Storage and ownership are in `services/conversation_service.py`; the
endpoints and the event stream in `api/routes/agent.py`.

### Checkout states (stored in `conversations.state`)

```
shopping ─► preview_ready ─► awaiting_confirmation ─────────────────► order_placed
                                   │ total > ₹2,000                        ▲
                                   └─► awaiting_high_value_confirmation ───┘
```

Any of these returns the chat to `shopping` and sends `confirmation_reset`:
a cart change (here or elsewhere), a changed profile, address or request
limit, expiry, a "no", or a refusal by the server.

### Ask or act

| Situation | Who decides | What happens |
|---|---|---|
| Something names the food (dish, cuisine, or a taste with a limit) | Model, by the prompt | Act: search and offer, or add the one clear match |
| Quantity not given | Model | Act: 1 |
| Nothing says what food; "it" fits no or several items; contradicting wishes | Model | Ask one question (`ask_clarifying_question`; code refuses two at once and ends the turn) |
| Known from message, context or profile (city, diet, address, budget) | Model | Never ask |
| Nothing matches the limits | Model; code blocks loosening | Say so and offer a choice; never relax by itself |
| Which dish or restaurant is meant | Model; code blocks guessed ids | Only ids found in this conversation, in the cart, or (restaurants) typed by the user (D-067) |
| Anything that spends money | **Code** | Always ask: preview first, twice above ₹2,000 |

Asking badly is an annoyance, so the model may judge it. Ordering without a
yes is harm, so the model has no part in it.

### Conversation isolation and concurrency

Conversations are looked up by id **and** user. One turn at a time: a
conditional UPDATE sets `busy_until`; a second message gets `409`. No
database connection is held while the model writes. If the browser disconnects,
the turn still finishes and is saved.

## 3. Security model (M1, M3, M5)

✅ = implemented and tested (Phases 4–9).

- ✅ **Who is calling.** Every protected route depends on `CurrentUser`,
  which verifies the bearer token (signature, single allowed algorithm,
  issuer, audience, expiry, required claims) and then loads the user from
  the database. Deleted or disabled users, logged-out tokens (version
  mismatch) and a forged account type are refused. All failures get the
  same `401` message; the reason is logged without the token.
- ✅ **Per-user isolation.** A user id is never taken from a URL, body or
  query. The only ids in URLs are public catalogue ids (`{restaurant_id}`,
  `{dish_id}`) and ids resolved only inside the caller's own data
  (`{item_id}`, `{reference}`), on an explicit allow-list checked by a test. Every request
  body and catalogue query refuses unknown fields such as `user_id`. Services receive the
  authenticated `User` object. Tests show that one user's actions never
  touch another's data. ✅ The cart follows the same rule: a cart item id
  only resolves inside the caller's active cart (anyone else's is `404`),
  and idempotency keys are per user (Phase 6A tests). ✅ Orders too: a
  reference or confirmation id of another user is `404`, exactly like an
  unknown one (Phase 6B tests). A user id from LLM output is never trusted.
- ✅ **Passwords.** Argon2id, never stored, logged or returned. Weak and
  very common passwords are refused. Login failures are uniform and
  throttled per IP and per (IP, email).
- ✅ **Eval tokens.** `POST /api/eval/token` creates a fresh, isolated
  `eval` user per request. That user has no email, no password and no
  privileges (there is no admin role). The endpoint is rate limited per IP,
  generously enough for evaluation runs. ✅ `/mcp` accepts the same
  tokens through the same `user_from_token` (Phase 7).
- ✅ **MCP identity (Phase 7).** Every HTTP request to `/mcp` is
  authenticated on its own; nothing runs without a valid token. The user
  comes only from that token: arguments cannot name one, and a session id
  header has no effect. Tokens and confirmation ids are never logged
  (tested with every library at DEBUG). Browser origins must be listed.
- ✅ **Consent is not claimed (Phase 7, D-057).** The server enforces the
  preview, the one-time id and the ₹2,000 step. It cannot verify that a
  human agreed, and says so to every client; asking is the client's duty.
  ⚠ A misbehaving client that holds a user's token can order within that
  user's budget and diet rules. It cannot raise the budget through MCP.
- ✅ **Abuse protection.** Rate limits on login, registration and eval
  tokens (in memory, per process; D-032). Request size is bounded by
  length caps on every string and list.
- ✅ **No secrets in logs.** Logs carry user ids only: never emails,
  passwords, tokens or addresses (tested by capturing real log output).
  Validation errors never echo input.
- ✅ **Production settings.** The app refuses to start in production with a
  development or short JWT secret, SQLite, a weak database password,
  non-https URLs or a missing Groq key. The JWT secret must be at least
  as long as the hash (RFC 7518).
- ✅ **Safe search (Phase 5).** Catalogue results for a logged-in user
  always apply the profile's diet, allergens (including untracked ones)
  and budget. A query parameter can tighten them but never loosen them. An
  invalid token is a `401`, never a fallback to anonymous. Tested against
  an independent oracle on all 40 official intent profiles.
- ✅ **Guards in code, not prompts (cart, Phase 6A).** Closed restaurant,
  availability, diet (incl. Jain), allergens (incl. undeclared and
  untracked), quantity, delivery city, one restaurant and budget run in
  `cart_service` on every add, increase and replace, through the same
  `dish_rejection_reasons` as search. Tested against every way of adding
  more after a rule changes (`test_cart_guardrails.py`). The LLM cannot
  override them, whatever it is told. ✅ `preview_order` and `place_order`
  re-run all of them in their own locked transaction (Phase 6B).
- ✅ **Confirmation IDs (Phase 6B, D-052).** 256 random bits, only the
  SHA-256 stored, never logged. Bound to the user, cart id and version,
  total, expiry (300 s), request limit and digests of the cart, prices,
  menu, profile and address. Missing, malformed, guessed, foreign, used,
  invalidated, expired and stale ids are refused; concurrent use places
  one order (tested with 8 threads on SQLite and PostgreSQL).
- ✅ **High-value orders (Phase 6B).** Above ₹2,000 the first approval
  cannot place the order: a separate request must repeat the exact total.
- ✅ **Budgets (Phase 6B).** The default budget is hard; going above it
  needs an explicit per-cart authorization (D-053), never inferred from a
  quantity. A request's `max_total` only tightens, and the database refuses
  a confirmation above it (D-054).
- ✅ **Restaurant text in API responses (Phase 5).** The raw dataset
  description is never returned; only the cleaned `safe_description`,
  inside `listing_text` with `trust: "untrusted_restaurant_text"`. Tested
  on all 8 injected official restaurants and on a hostile test listing.
  Search words are matched in Python, so SQL wildcards mean nothing.
- ✅ **Prompt injection.** MCP (Phase 7): hostile restaurant text cannot
  change a tool definition, a rule or an order (tested). Agent (Phase 8):
  descriptions never reach the model; names are shortened to one line and
  labelled as data. We still assume the model can be fooled, so tests play a
  hijacked model: it cannot order, approve, cancel unasked, add a dish that
  was not shown, loosen a limit, or name another user.
- ✅ **Approval (Phase 8, D-060).** `place_order` and
  `confirm_high_value_order` are not offered to the model. Code calls them only
  after a clear yes in the current user message, while the approval question
  is the last thing said, or a press on Confirm that names the preview.
- ✅ **What the agent hides (Phase 8).** The Groq key, bearer tokens,
  confirmation ids and the model's reasoning are never streamed, saved or
  logged. Confirmation ids live in process memory only. The model gets the diet,
  allergens, city and budget, but no name, email or street address.
  ⚠ What the user types is sent to Groq.
- ✅ **Secrets.** API keys live only in server-side environment variables and
  never reach the frontend. A browser test searches the published files for
  the Groq key, its name and its address.
- ✅ **In the browser (Phase 9, D-063).** The login token is in
  `localStorage`, for 60 minutes at most. The built page has a content
  security policy: scripts only from our site, data only from our API. All
  text, also from restaurants and the AI, is shown as text, never as HTML.

## 4. Planned domain flow

```
search_restaurants → get_menu → add_to_cart (guards) → view_cart
  → preview_order (guards + confirmation ID) → place_order (verify ID)
  → track_order / cancel_order
```

✅ `search_restaurants` and `get_menu` exist as services since Phase 5;
✅ the cart (Phase 6) and the order services (Phase 6B) exist too, and the
MCP tools call them (Phase 7), as does the agent through `/mcp` (Phase 8). The order lifecycle is simulated (no real restaurant
or payment): `placed → accepted → preparing → out_for_delivery →
delivered`, or `cancelled`. Each change is appended to
`order_status_events`; the timing rules are in section 2h and D-055.

## 5. Open dependencies

- ~~The official challenge dataset~~: available since Phase 2 and imported
  into the database by the Phase 3 seed. ~~ETA travel speed~~: decided in
  Phase 5 (D-039, configurable). Whether opening hours stay enforced in
  the deployed app is a deployment decision (D-040).
- The official sample intents drive the evaluation script (M6).
- The hosting provider must keep the app live until 31 January 2027 without
  paid resources unless explicitly approved.
