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

## Later phases

- Phase 4: Accounts and isolation (*not started*)
- Phase 5: Catalogue search, cart, orders and guards (*not started*)
- Phase 6: MCP server, confirmation IDs and `POST /api/eval/token` (*not started*)
- Phase 7: Gemini agent and streaming (*not started*)
- Phase 8: Frontend features (*not started*)
- Phase 9: Evaluation (*not started*)
- Phase 10: Good-to-have and bonus features (*not started*)
- Phase 11: Deployment, only with your approval (*not started*)
