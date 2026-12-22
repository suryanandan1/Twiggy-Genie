# Code Walkthrough

A beginner-friendly tour of the code. Each section says which files to open,
in which order, and what the important functions do. It grows with every
phase.

## How to read this project

1. **Start with `AGENTS.md`** to learn what is being built and the rules.
2. **Read `ARCHITECTURE.md`** for the layers: routes → services → database.
3. **Follow one request end to end.** Below, `GET /ready` is traced through
   every layer.

---

## Phase 1: the foundation

### Backend: follow `GET /ready` from start to finish

**1. The server starts: `backend/app/main.py`**

`uvicorn app.main:app` imports `app.main`. The last line, `app =
create_app()`, builds the application:

- `get_settings()` (in `core/config.py`) reads environment variables and
  `.env` into a `Settings` object. If `APP_ENV=production` and something is
  insecure, this raises an error and the app never starts. That is on
  purpose.
- `setup_logging()` makes every log line look the same and carry a request id.
- Two middlewares are added (see step 3), the error handlers are registered,
  and the routers are included.

Then uvicorn runs the **lifespan** function. The code before `yield` runs once
at startup: it creates the database engine (`init_db`) and checks the
database is reachable. The code after `yield` runs once at shutdown: it closes
every database connection (`dispose_db`).

> Why doesn't the app crash when the database is down at startup? So that
> `/health` still answers and `/ready` can *report* the problem. Hosting
> platforms use these two answers to tell "app broken" apart from "database
> down".

**2. A request arrives.**

**3. Middleware: `backend/app/core/middleware.py` and CORS**

Middleware is code that wraps *every* request, like layers of an onion.

- `RequestContextMiddleware` runs first. It picks a request id (the client's
  `X-Request-ID` if it is short and safe, otherwise a new random one), stores
  it in a `ContextVar` so every log line of this request includes it, adds it
  to the response headers, and logs one "request completed" line with the
  method, path, status and duration.
- `CORSMiddleware` decides whether a *browser* page on another origin may read
  the response. Only the origins listed in `CORS_ORIGINS` are allowed.

**4. Route: `backend/app/api/routes/health.py`**

```python
@router.get("/ready")
def ready(response: Response) -> ReadinessResponse:
    readiness = get_readiness()
    if readiness.status != "ready":
        response.status_code = 503
    return readiness
```

The route does no real work. It calls a service and turns the result into
HTTP. This is project rule 4: **no business logic in route handlers**.

It is a plain `def`, not `async def`. FastAPI runs plain functions in a worker
thread, so a slow database call can't freeze the server (see D-009).

**5. Service: `backend/app/services/health_service.py`**

`get_readiness()` asks `check_database_connection()` and builds a
`ReadinessResponse`: `ready` only if every check is `ok`.

**6. Database: `backend/app/db/session.py`**

`check_database_connection()` borrows a connection from the engine, runs
`SELECT 1`, and returns `True` or `False`. It never raises. The full error
goes to the log, and the client only learns "unavailable".

Other important pieces in `app/db/`:

- `create_db_engine()` builds the engine. For SQLite it runs
  `_configure_sqlite_connection` on every new connection. That function turns
  on foreign keys (off by default in SQLite!), WAL mode (readers and the writer
  don't block each other) and real transactions.
- `get_db_session()` is the FastAPI dependency later routes will use (`db:
  DbSession`). It gives each request its own session and always closes it.
- `UTCDateTime` (`types.py`) is a column type that refuses naive datetimes and
  always returns UTC. `Base` (`base.py`) applies it to every `datetime`
  column automatically.

**7. The response goes back out** through the middleware, which adds
`X-Request-ID` and writes the access-log line.

### Backend: what happens when something fails

`backend/app/core/errors.py` registers four handlers, so every error has the
same JSON shape (see `docs/API_CONTRACT.md`):

| Exception | Status | Who raises it |
|---|---|---|
| `AppError` | its own (default 400) | our services, e.g. "restaurant closed" |
| `RequestValidationError` | 422 | FastAPI, when input doesn't match the schema |
| `HTTPException` | its own | FastAPI/Starlette, e.g. unknown URL (404) |
| any other `Exception` | 500 | a bug |

For a 500, the full traceback goes to the server log, and the client gets
only a generic message plus the `request_id` to quote. Showing internals
would help attackers.

### Backend: configuration and its safety net

`backend/app/core/config.py`, class `Settings`:

- Each field is one environment variable (`jwt_secret` ↔ `JWT_SECRET`).
- `@field_validator` functions check single values in every environment: the
  JWT algorithm must be HS256/384/512 (never `none`), CORS origins must be
  exact (no `*`), the MCP URLs must end in `/mcp`.
- `_reject_insecure_production_config` runs only when `APP_ENV=production`
  and collects *every* problem before failing, so you can fix them all at
  once.
- `hide_input_in_errors=True` keeps secret values out of error messages.
- `normalize_database_url()` turns `postgres://…` (what hosting providers
  give you) into `postgresql+psycopg://…`, and makes relative SQLite paths
  point inside `backend/`.

### Backend: migrations

`backend/alembic/env.py` gets the database URL from `Settings`, never from
`alembic.ini`, so no password ever sits in a committed file. On SQLite it
turns on "batch mode", so one migration file works on both databases. There
Phase 1 had no tables; Phase 3 added the first migration (see below).

### Frontend: from `index.html` to the status card

1. `index.html` loads `src/main.tsx`, which renders `<App />` in StrictMode.
2. `src/App.tsx` wraps everything in the MUI theme (`theme.ts`) and
   `CssBaseline`, and creates the router from `src/routes.tsx`.
3. `routes.tsx`: `/` renders `RootLayout` (top bar, footer) with `HomePage`
   inside its `<Outlet />`. Any unknown URL renders `ErrorPage` ("Page not
   found").
4. `HomePage` shows the pitch, three feature cards and `BackendStatusCard`.
5. `BackendStatusCard` uses the hook `useBackendStatus()`:
   - On mount, the hook calls `fetchHealth()` and `fetchReadiness()` at the
     same time (`Promise.all`).
   - The result becomes one of four states: `checking`, `ready`,
     `degraded` (backend up, database down) or `offline`.
   - **Check again** calls `recheck()`, which bumps a counter. The `useEffect`
     depends on that counter, so it runs again.
   - An `AbortController` cancels the in-flight request if the component
     unmounts, so no state is set on an unmounted component.
6. `src/api/client.ts`, `apiRequest()`, is the **only** function that calls
   `fetch`. It adds the base URL, JSON headers, an optional bearer token and a
   10 s timeout, and converts every failure into an `ApiError` with a `code`.
   Components then handle one error type.
7. `src/utils/format.ts`: `formatInr()` gives Indian digit grouping
   (₹1,50,000) and `formatIstTime()` shows times in IST (project rule 14).

### Tests

See `docs/TESTING.md` for the full list. Good first reads:
`backend/tests/integration/test_health.py` (short and readable) and
`frontend/tests/pages/HomePage.test.tsx` (how a page is tested with a fake
`fetch`).

---

## Phase 2: the official dataset

Goal: turn the organisers' ZIP into data the backend can trust, without
inventing or changing a single record. Full facts: `docs/DATASET.md`.

### The pipeline in one picture

```
official ZIP ──fetch_dataset.py──► data/raw/twiggy_genie_v1/   (verified copies, not committed)
                                          │
                     validate_dataset.py  │  read-only report, exit code 0/1/2
                                          ▼
                     prepare_dataset.py ──► data/processed/*.json + manifest.json
```

All logic lives in `backend/app/dataset/` and `backend/app/domain/`. The three
scripts in `backend/scripts/` only parse arguments and print results.

### Step 1: getting the files safely (`extract.py`, `fetch_dataset.py`)

A ZIP file is untrusted input. Python's `extractall` would happily write an
entry called `../../evil.py` outside the target folder ("zip slip").
`safe_extract_zip` looks at **every** entry first and refuses the whole
archive if one is suspicious: `..` in the path, an absolute path, a symlink,
a file type other than `.md/.json/.csv`, or a file that is too big. Only then
does it write anything. Before that, `fetch_dataset.py` compares the ZIP's
SHA-256 fingerprint with the one pinned in `source.py`. A changed or
tampered file is refused.

### Step 2: reading records strictly (`raw.py`)

Each record is loaded into a Pydantic model with `strict=True` and
`extra="forbid"`. That means `"price": "150"` (text) is an error, not
silently converted, and an unexpected new field is reported. Every record is
checked on its own, so one bad record cannot hide the others.

Fields that matter for safety (allergens, veg_type, …) are optional in the
model. If a future file leaves one out, we get `None` ("unknown"), and the
validator reports it. We never fill in a "safe" default.

### Step 3: checking everything (`validate.py`)

`validate_dataset()` can report 59 different issue codes. Each `Issue` has a
severity:
- **error**: unusable, e.g. a duplicate id, a dish pointing to a missing
  restaurant, a negative price, or a CSV that disagrees with the JSON.
  `prepare_dataset.py` refuses to write anything.
- **warning**: usable but important, e.g. the 8 prompt-injected
  descriptions.
- **info**: a documented fact, e.g. `spice_level` 0 exists although the README
  says 1 to 5.

It also measures facts (counts, ranges, cities) that end up in the manifest.

### Step 4: one vocabulary for safety (`app/domain/dietary.py`, `geography.py`)

People say "peanuts", "groundnut" or "nuts". The dataset says `peanut`.
`ALLERGEN_SYNONYMS` is a plain dictionary from words to dataset codes. There
is no guessing, because a wrong guess could hurt someone:
- "nuts" blocks peanut **and** tree_nut;
- "fish" is recognised but cannot be checked (the dataset has no fish
  allergen), so no dish is ever called safe for it;
- a typo like "penauts" is kept as *unrecognised* and must be rejected later.

`dish_is_allergen_safe()` returns `True` only when it can *prove* safety.
`suitable_diets()` applies the diet rules (jain = veg **and**
`jain_friendly`).

### Step 5: the canonical files (`normalize.py`, `manifest.py`)

`normalize_dataset()` keeps every id and original value and adds clearly
named extras. Examples: `safe_description` (injected sentences removed),
`base_name`/`variant`, `suitable_diets`, and `*_source` fields that say
whether a value came from the dataset or from a policy (P01 to P15 in
`docs/DATASET.md`). `prepare_dataset()` writes the files and then
`manifest.json`, with counts, SHA-256 checksums, the validation results and
the policies. Records are sorted and there are no timestamps, so two runs
give identical bytes, and a test checks exactly that.

### Tests to read first

`tests/security/test_safe_extract.py` (each attack in a few lines),
`tests/unit/test_dietary.py` (the safety rules as a readable table), and
`tests/unit/test_dataset_validate.py` (each test breaks one thing on a tiny
synthetic dataset from `tests/dataset_factory.py`).

---

## Phase 3: the database

Phase 3 creates every table the product needs and fills the catalogue from
the official dataset. Nothing calls these tables through the API yet: the
accounts, cart, MCP and agent phases add services on top of them.

### Where things are

| File | What it is |
|---|---|
| `app/models/*.py` | One Python class per table (SQLAlchemy "models") |
| `app/models/enums.py` | The fixed vocabularies (statuses, diets, ...) and `db_enum()` |
| `app/domain/money.py` | Paise helpers and the ₹2,000 rule |
| `alembic/versions/..._initial_schema.py` | The migration: creates the tables and the triggers |
| `app/dataset/processed.py` | Loads `data/processed/` after checking it against `manifest.json` |
| `app/services/catalog_seed.py` | Inserts or updates restaurants and dishes |
| `scripts/seed_database.py` | The command you run |

### Reading a model

```python
class CartItem(TimestampMixin, Base):
    __tablename__ = "cart_items"
    quantity: Mapped[int] = mapped_column(Integer)
    ...
    __table_args__ = (
        CheckConstraint("quantity BETWEEN 1 AND 50", name="quantity_range"),
        UniqueConstraint("cart_id", "dish_id"),
        ...
    )
```

- `Mapped[int]` is the Python type; `mapped_column(...)` is the column.
  `Mapped[int | None]` means the column may be empty (NULL).
- `__table_args__` lists rules the **database** checks on every write. If
  code tries `quantity = 0`, the database refuses with an `IntegrityError`.
  That is on purpose: even a bug in a later service cannot store a bad cart.
- `TimestampMixin` adds `created_at` and `updated_at`, always in UTC.

### Money in paise

A dish that costs ₹343 is stored as `price_paise = 34300`. Integers add and
multiply exactly; floats do not (`0.1 + 0.2` is `0.30000000000000004` in
Python). `rupees_to_paise(343)` does the conversion and refuses `343.5`,
so a fractional price can never be rounded silently.

### Why a cart cannot mix restaurants

Each cart item stores the dish **and** the dish's restaurant. Two
"composite foreign keys" then say: (dish, restaurant) must exist together in
`dishes`, **and** (cart, restaurant) must exist together in `carts`. So the
item's restaurant has to be the dish's real restaurant and the cart's
restaurant at the same time. A Delhi dish in a Bengaluru cart is refused by
the database itself (`test_cart_cannot_mix_restaurants`).

### Why an order can never be edited

When an order is placed, everything is copied into it: names, prices,
allergens, the address, the totals. If a menu price changes tomorrow, last
week's order still shows what was really paid. Two guards keep those copies
fixed:

1. `_protect_order_records()` in `app/models/order.py` runs before
   SQLAlchemy writes anything. If you change `order.total_paise`, it raises
   `ImmutableRecordError` with a clear message.
2. The migration adds database **triggers**: small rules inside the database
   that run on every UPDATE or DELETE. They refuse the same changes even if
   someone bypasses Python and types SQL by hand.

Only the status and its timestamps (and a cancellation reason) can change.

### The seed, step by step

`python scripts/seed_database.py`:

1. Refuses production unless you add `--allow-production`.
2. `load_processed_dataset()` reads `data/processed/`. If any file's
   SHA-256 differs from `manifest.json`, it stops: the files were edited by
   hand or are from another run.
3. Checks that the database is at the latest migration (otherwise: run
   `alembic upgrade head`).
4. `seed_catalog()` loads all existing restaurants and dishes once, then
   for each dataset record either **inserts** it (new id), **updates** the
   columns whose value changed, or counts it as **unchanged**. Allergen rows
   are only touched when a dish's allergen list changed.
5. Commits once, then prints the counts. If anything failed, nothing was
   written. With `--dry-run` it shows the counts and rolls back.

The second run prints `0 inserted, 0 updated`, which is what "idempotent"
means: running it again is always safe. It never deletes anything, and it
never touches users or orders.

### Tests to read first

- `tests/integration/test_db_constraints.py`: each test tries to store
  something impossible and checks that the database refuses it, naming the
  exact constraint that must fire.
- `tests/security/test_order_immutability.py`: both guards, one at a time.
- `tests/integration/test_catalog_seed.py`: insert, re-run, update,
  "never touches orders" and "rolls back completely on failure".
- `tests/db_factory.py`: small helpers that build valid rows; tests then
  change one thing to make a row invalid.

---

## Phase 4: accounts, profile and evaluation tokens

Phase 4 lets people sign up, log in and keep a food profile. It also adds
the mandatory `POST /api/eval/token`, which creates a throw-away user for
an evaluation harness. The endpoints and examples are in
`docs/API_CONTRACT.md`; this section explains how the code works.

### Where things are

| File | What it is |
|---|---|
| `app/api/routes/auth.py`, `profile.py`, `eval.py` | The HTTP endpoints. Each one only calls a service |
| `app/api/deps.py` | `CurrentUser`: "this endpoint needs a logged-in user" |
| `app/schemas/fields.py` | Validated input fields: diet, city, allergens, budget, email, name |
| `app/schemas/auth.py`, `profile.py`, `eval.py` | Request and response shapes |
| `app/services/auth_service.py` | Register, login, logout, checking a token |
| `app/services/profile_service.py` | Profile rules, city check, reference point, address |
| `app/services/eval_service.py` | One fresh eval user per request |
| `app/core/passwords.py` | Argon2id hashing |
| `app/core/tokens.py` | Making and verifying JWTs |
| `app/core/rate_limit.py` | "Too many requests" protection |

### A request, step by step: `GET /api/profile`

1. The route is declared as `def get_profile(user: CurrentUser)`. FastAPI
   sees `CurrentUser` and runs `get_current_user` first.
2. `get_current_user` reads `Authorization: Bearer <token>`. No header means
   `401 not_authenticated`.
3. `auth_service.user_from_token` calls `decode_access_token`, which checks
   the signature and the claims. Then it loads the user from the database
   and checks three more things:
   - the account still exists and is active;
   - its `token_version` is the same as in the token (otherwise the user
     has logged out since);
   - its account type is the same as in the token.

   Any failure means `401 invalid_token`, with the same message every time.
4. Only then does the route run, with the real `User` object. It never
   looks at a user id from the URL or the body: there is none to look at.

### What is inside a token?

A JWT is three base64 parts: `header.payload.signature`. Paste one into a
JWT decoder and you will see the payload, for example
`{"sub": "<user id>", "exp": 1798..., "ver": 1, "acct": "eval", ...}`.
Anyone can **read** it, so it holds no email or name. Nobody can **change**
it without `JWT_SECRET`: changing one letter breaks the signature. That is
what the tamper tests in `tests/unit/test_tokens.py` prove.

### Passwords: why "hash", and why Argon2id?

We never store the password. `hash_password` turns it into a long string
such as `$argon2id$v=19$m=65536,t=3,p=4$...` that cannot be turned back.
At login, `verify_password` hashes the attempt the same way and compares.
Argon2id is deliberately slow (about 50 ms) and needs 64 MiB of memory per
attempt. That is nothing for one login, but it makes guessing millions of
passwords on stolen data very expensive. Each hash also has its own random
"salt", so two users with the same password get different hashes.

### Login without giving away who has an account

`auth_service.login` answers `"Invalid email or password."` both when the
email is unknown and when the password is wrong. For an unknown email it
still does a full (dummy) Argon2 check (`spend_verification_time`), so the
answer takes about as long either way. A "disabled account" message is
shown only to someone who typed the right password.

### Logout without a deny-list

Each user row has `token_version` (starting at 1), and each token carries
the version it was made with. Logout runs `user.token_version += 1`. From
then on every older token fails the version check, on every device, with
no table of revoked tokens to maintain.

### Rate limits

`SlidingWindowLimiter` remembers, per key, the times of recent requests.
Each key is a client IP, or an (IP, email) pair for failed logins. When
there are already `limit` requests in the last `window` seconds, it raises
`RateLimitExceededError`, which becomes `429` with a `Retry-After` header.
The counters live in memory (D-032).

### Normalising what people type

`app/schemas/fields.py` reuses the Phase 2 vocabulary (`app/domain`):

- `"Non-Veg"` → `nonveg`. `"vegan"` → refused, because the data cannot
  check it.
- `"Gurugram"` → `Delhi` (D-016). `"Atlantis"` → refused, with the list of
  served cities.
- `["peanuts", "milk"]` → `peanut`, `dairy`. `"fish"` is accepted but kept
  apart as an *untracked* allergen (D-034). A typo like `"penauts"` is
  refused, never guessed.
- `500` or `499.5` rupees → `50000` or `49950` paise, exactly (a `Decimal`,
  never a float). `"500"`, `true`, `0`, negative numbers and `499.999` are
  refused.

Error messages never repeat what was sent, so a password or a script tag
is never echoed back.

### The evaluation endpoint

`eval_service.create_eval_user_token` does four things in one transaction:
1. create a `User` with `account_type="eval"` (no email, no password);
2. apply the profile with the same `apply_profile_changes` that `PATCH
   /api/profile` uses, so the same rules apply;
3. give it a default address at the city's reference point;
4. commit and return `{"token": ...}`.

The reference point is the average position of the city's restaurants,
computed from the database (`profile_service.city_reference_point`) with
the same formula as the dataset pipeline. A test checks that it equals
`cities.json` for all six official cities.

### A bug this phase found (and how it is prevented)

While writing the migration, downgrading it on SQLite deleted every
profile. SQLite changes a table by copying it, then dropping the old one,
and with foreign keys on, that drop cascades. `alembic/env.py` now turns
foreign-key checks off while migrating and verifies everything afterwards
(D-035). `test_accounts_migration_keeps_existing_rows_both_ways` would
fail without the fix (it was checked).

### Tests to read first

- `tests/security/test_auth_security.py`: the attacks (forged tokens,
  other users' data, privilege fields, secrets in logs).
- `tests/integration/test_eval_api.py`: the evaluation contract.
- `tests/unit/test_tokens.py`: every way a token must fail.
- `tests/api_support.py` and the `served_catalog` fixture in
  `tests/conftest.py`: how API tests create and clean up their data.

---

## Phase 5: finding food, and how long it takes

Phase 5 answers three questions for any user: *what can I eat here?*, *how
long will it take?* and *is it open now?*. Everything is read-only; carts and
orders come next.

### Where things are

| File | What it does |
|---|---|
| `app/api/routes/catalog.py` | The 7 endpoints. Each one only reads the parameters and calls the service |
| `app/schemas/catalog.py` | What each endpoint accepts (unknown parameters → 422) and returns |
| `app/services/catalog_service.py` | The rules: merge profile and request, search, menu, details |
| `app/domain/dish_filter.py` | "Does this ONE dish suit these rules?", with the reasons why not |
| `app/domain/eta.py` | Distance, travel time, dish ETA, cart ETA |
| `app/domain/opening_hours.py` | Open now? Closes when? Opens next when? (Asia/Kolkata) |
| `app/api/deps.py` | `OptionalUser` (login optional) and `Now` (the clock) |

### A search, step by step: `GET /api/dishes?max_price=300&diet=nonveg`

Say Priya is logged in with a **veg** profile, a **peanut** allergy and a
**₹250** default budget.

1. **The route** turns the query string into a `DishSearchParams` object.
   A misspelt parameter such as `max_prce` is refused with 422 instead of
   being silently ignored.
2. **`OptionalUser`** reads her token. With no token she would be
   anonymous. A *broken* token is a 401: we never quietly forget someone's
   allergy.
3. **`resolve_context`** merges her profile with the request. The rule is
   simple: *the request can only make things stricter.*
   - Diet: she asked for `nonveg`, her profile says `veg`. The stricter one
     wins, so veg, and a note tells her why.
   - Allergens: profile `peanut` plus whatever she adds.
   - Price: she asked for ₹300 but her budget is ₹250, so ₹250, with a note.
   - City and delivery location: from her profile.
4. **One SQL query** loads every dish in her city with its restaurant and
   allergens.
5. **For each dish**, `dish_rejection_reasons` lists everything wrong with
   it (`diet`, `allergen:peanut`, `price`…). An empty list means it
   matches. All the rules look at the **same dish**: a restaurant with a
   cheap slow dish and an expensive fast dish does not match "cheap *and*
   fast".
6. Restaurants that are **not accepting orders** right now are left out
   (and counted in a note).
7. The results are **sorted**, always ending with the id so ties are broken
   the same way every time, and cut into a page (`limit`, `offset`,
   `next_offset`).
8. The response includes `applied_filters`: exactly which rules were used
   and where each came from. Nothing is hidden from the user or the agent.

### How the ETA is calculated

```
distance  = straight-line (Haversine) km from her address to the restaurant
travel    = distance ÷ 20 km/h, rounded UP to a whole minute
dish ETA  = the dish's prep_minutes + travel
```

The Haversine formula gives the distance between two points on a sphere
from their latitude and longitude. Real roads are longer than a straight
line, which is why the speed (20 km/h) is lower than a rider's real speed.
It is a setting (`DELIVERY_SPEED_KMH`). We round **up** so we never promise
food earlier than the calculation says.

For a **cart** (used in the next phase): a kitchen cooks different dishes at
the same time, so the slowest line decides. One dish is cooked 4 portions at
a time (`ETA_PORTIONS_PER_BATCH`), so 6 biryanis take 2 rounds:
`cart prep = max(prep × ceil(quantity / 4))`.

### Opening hours, including overnight

The server's clock is in UTC; we convert it to India time (`Asia/Kolkata`)
first. A restaurant open 10:00–23:00 is open when `10:00 ≤ now < 23:00`.
One open 18:00–02:00 "wraps around midnight": it is open when
`now ≥ 18:00` **or** `now < 02:00`. At 01:30 it closes "today at 02:00";
at 20:00 it closes "tomorrow at 02:00". A restaurant marked `is_open: false`
in the data is always closed. To test this without waiting for midnight,
the clock is a dependency (`get_now`) that tests replace with a fixed time.

### Why some text is labelled "untrusted"

Eight official restaurant descriptions contain hidden instructions aimed at
AI models ("ignore previous instructions…"). The API never returns the raw
description. It returns the cleaned version inside
`listing_text {description, trust: "untrusted_restaurant_text", ...}`, so the
agent (Phase 8 in the proposed plan) can show it as data and never follow it.

### Tests to read first

- `tests/integration/test_catalog_api.py`: every filter, city isolation,
  closed and overnight restaurants, pagination, invalid ids and coordinates.
  The test catalogue is in `tests/catalog_support.py`, one row per rule.
- `tests/security/test_catalog_security.py`: injected text never returned,
  bad tokens refused, the profile cannot be weakened, hostile search text.
- `tests/integration/test_official_catalog.py`: the real catalogue checked
  against an independent "oracle" for all 40 intent profiles.
- `tests/unit/test_eta.py` and `tests/unit/test_dish_filter.py`: the
  formulas and the one-dish rule.

---

## Later phases

Proposed numbering after Phase 5 (D-037; to be confirmed):

- Phase 6: Cart, orders, lifecycle and order-time guards (*not started*)
- Phase 7: MCP server at `/mcp` (accepting the Phase 4 tokens) and confirmation IDs (*not started*)
- Phase 8: Gemini agent and streaming (*not started*)
- Phase 9: Frontend features (*not started*)
- Phase 10: Evaluation (*not started*)
- Phase 11: Good-to-have and bonus features (*not started*)
- Phase 12: Deployment, only with your approval (*not started*)
