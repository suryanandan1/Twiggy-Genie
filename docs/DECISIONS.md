# Decisions

Each entry records what was decided, why, and its status:
**Accepted** (in force), **Proposed** (recommended, to be confirmed when the
phase that needs it starts), or **Open** (needs your input).

---

## D-001 — `AGENTS.md` is the single source of instructions
**Status:** Accepted (Phase 0)

`AGENTS.md` holds all project rules. `CLAUDE.md` only imports it (plus
`docs/PROGRESS.md`), so Claude Code loads the rules automatically and other
tools read the same file. Rules are never duplicated, so they can't drift
apart.

## D-002 — Business logic lives only in the service layer
**Status:** Accepted (Phase 0, required by rule 4)

REST routes and MCP tools are thin adapters that authenticate, call a service
function and format the result. All rules, including every safety guard, live
in services. The same rule then applies whether a request comes from the
browser, the web agent or an external MCP client.

## D-003 — The web agent calls our own `/mcp` with the official MCP client
**Status:** Proposed (Phase 7)

M4 says conversational ordering must go "through the same MCP tools". The
plan is for the Gemini agent loop to open an MCP client session (official SDK)
to our own `/mcp` endpoint using the logged-in user's bearer token. The agent
then gets exactly what an external client gets: the same tools, the same auth
and the same guards. The cost is one extra local HTTP hop per tool call,
which is acceptable.

## D-004 — Order lifecycle is calculated from timestamps
**Status:** Proposed (Phase 5)

Instead of a background worker that moves orders between statuses, the
current status is calculated from `placed_at` (UTC) and the order's ETA
whenever the order is read, and saved when it changes. This needs no extra
process, works on free hosting that may sleep, and is easy to test with a
fixed clock.

## D-005 — Confirmation ID design
**Status:** Proposed (Phase 6)

A confirmation ID is generated with a cryptographically secure random
generator and only its hash is stored. It is bound to one user and to a hash
of the exact cart contents and total. It expires after a short window and can
be used only once. `place_order` rejects IDs that are missing, expired,
reused, issued to another user, or whose cart has changed since the preview.

## D-006 — Hosting provider
**Status:** Open (Phase 11)

Needs a host that keeps the backend, the PostgreSQL database and the frontend
available until 31 Jan 2027. No paid resources will be created without your
explicit approval. Options will be compared when Phase 11 starts.

## D-007 — Gemini model selection
**Status:** Open (Phase 7)

The model name comes from an environment variable (rule 22). A default is
picked in Phase 7, after checking which models your API key can use and what
they cost.

## D-008 — SQLite for local development, PostgreSQL for production
**Status:** Accepted (Phase 1, at the user's request)

Docker and PostgreSQL are not installed on the development machine, so local
development uses SQLite (`backend/twiggy_dev.db`, nothing to install).
PostgreSQL stays the production database, so the code must run on both:

- Only portable SQLAlchemy column types. No PostgreSQL-only types
  (`JSONB`, `ARRAY`) unless a SQLite fallback is written next to them.
- `UTCDateTime` (in `app/db/types.py`) fixes SQLite's lack of time zones.
- Every SQLite connection turns on foreign keys, WAL mode and real
  transactions (`autocommit=False`); see `app/db/session.py`.
- Alembic uses "batch mode" on SQLite, so the same migration runs on both.
- CI runs the whole backend suite twice, on SQLite and on PostgreSQL 17.
- Production refuses to start with a SQLite URL. Most free hosts have
  ephemeral disks, so SQLite data would vanish on every restart.

## D-009 — Synchronous SQLAlchemy sessions
**Status:** Accepted (Phase 1)

Endpoints use plain `def` and a normal (sync) `Session`. FastAPI runs such
endpoints in a worker thread, so they never block the server. Reasons:

- Simpler for a junior developer: no `await` on every query and no async
  lazy-loading pitfalls.
- psycopg's async mode does not work with the default Windows event loop,
  which would make local development on Windows fragile.
- SQLite's driver is synchronous anyway.

In the async parts (MCP tools in Phase 6), calls into sync services will go
through one small helper that runs them in a worker thread.

## D-010 — TypeScript 6.0 instead of 7.x
**Status:** Accepted (Phase 1)

The Vite template now ships TypeScript 7 with oxlint. The brief asks for
ESLint, and `typescript-eslint` (8.77) supports TypeScript below 6.1 only.
TypeScript is therefore pinned to 6.0.3 and oxlint was replaced by ESLint.
Revisit when `typescript-eslint` supports TypeScript 7.

## D-011 — Exact version pins, verified together
**Status:** Accepted (Phase 1, rule 7)

Every direct dependency is pinned to an exact version: `==` in
`requirements*.txt`, and `save-exact=true` plus `package-lock.json` for npm.
The versions were the latest stable releases on 2026-12-22, installed
together and checked with `uv pip check` / `npm install` (0 conflicts,
0 vulnerabilities). `mcp` 2.x and `google-genai` 3.x are pinned now, so
their compatibility with FastAPI/Starlette 1.x is known before Phases 6 and 7
use them. `httpx` was dropped: nothing needs it, because Starlette's test client and
the MCP SDK use its successor `httpx2`.

## D-012 — Liveness and readiness are separate endpoints
**Status:** Accepted (Phase 1)

`GET /health` answers "is the process alive?" and never touches the database.
`GET /ready` checks the database and answers 503 when it is unreachable. If
`/health` depended on the database, a short database outage would make the
host restart a healthy app over and over.

## D-013 — The dataset is fetched and verified, never committed
**Status:** Accepted (Phase 2)

The dataset README states no licence or redistribution terms, so the raw
and processed files stay out of Git. `backend/scripts/fetch_dataset.py`
reuses a local ZIP or downloads the official URL. It refuses any ZIP whose
SHA-256 differs from the pinned value, and extracts it with
`safe_extract_zip`, which guards against zip slip, symlinks, zip bombs and
unexpected files. Only `data/processed/manifest.json` (ids, counts,
checksums, no descriptions) is committed. A new dataset version needs a
deliberate checksum update.

## D-014 — JSON is canonical; schemas are strict; output is deterministic
**Status:** Accepted (Phase 2)

- The JSON files keep real types, so they are the source of truth. The CSVs
  are only compared against them: all 3,120 records are identical.
- The raw models use `strict=True` (no "4.5" → 4.5 conversion) and
  `extra="forbid"`, so an unexpected change in a future version fails loudly.
- The canonical files keep every source id and value, and add clearly named
  derived fields (`*_source` says where each value came from).
- The output has no timestamps and sorted records, so repeated runs are
  byte-identical and the manifest checksums mean something.

## D-015 — Diets and allergens fail closed
**Status:** Accepted (Phase 2, rule M5)

- Allergy and diet words map through explicit tables in
  `app/domain/dietary.py`. There is no fuzzy matching.
- Unknown words are rejected, not guessed.
- Allergens the dataset does not track (fish, sesame, …) are recognised but
  can never be confirmed safe.
- A missing allergen list means *unknown*, which is unsafe for anyone with an
  allergy. A missing veg_type means nonveg diets only.
- "nuts" blocks both peanut and tree_nut.
- jain requires veg **and** `jain_friendly`.
- Dish names never change safety data.

## D-016 — City aliases, including Gurugram → Delhi
**Status:** Accepted (proposed in Phase 2; implemented in Phase 4 with `/api/eval/token`)

The dataset has six cities, but the challenge's own `/api/eval/token`
example uses "Gurugram". An explicit alias table maps old names and spellings
(Bangalore, Bombay, Madras, Poona, New Delhi). It also maps the NCR satellite
cities Gurugram, Gurgaon and Noida to **Delhi**, the nearest dataset city.
Anything else is rejected as "not served". This is our product decision, not
dataset data.

## D-017 — `is_open` gates orders; opening-hours enforcement is optional
**Status:** Superseded by D-040 (Phase 5): the Phase 5 request asked for
opening-hour validation in Asia/Kolkata, so enforcement is now **on** by
default and can be switched off.

The README says restaurants with `is_open: false` must not accept orders.
`open_hours` is shown to users. Also enforcing it against the current IST
time would block almost all orders between 23:00 and 10:00, including
evaluator runs at night. Proposal: a setting `ENFORCE_OPENING_HOURS`, off by
default. Restaurants open past midnight (18:00-02:00) are handled by
`OpeningHours.is_open_at`.

## D-018 — Restaurant text is untrusted: keep it verbatim, flag it, defend in code
**Status:** Accepted (Phase 2, rules 9 and 10)

Eight descriptions contain prompt injections. We keep `description` verbatim,
add `safe_description` (flagged sentences removed), `injection_suspected`
and `injection_rules`, and keep the restaurants in the catalogue. The
scanner's rules are generic and contain no restaurant list. The scanner is a
signal, not the defence: confirmation, address, allergen and amount rules
are enforced in backend code in Phases 5 to 7.

## D-019 — Phase 2 is dataset preparation
**Status:** Accepted (2026-12-22, at the user's request)

The user redefined Phase 2 as dataset preparation. Accounts (M1) move to
Phase 3, and every later phase shifts by one (see `docs/PROGRESS.md`). With
the official data available, the catalogue and evaluation phases are no
longer blocked.

## D-020 — Phase 3 is the database schema and catalogue seed
**Status:** Accepted (2026-12-22, at the user's request)

The user defined Phase 3 as the full data model (all tables the product
needs, including orders, confirmations and conversations), its migration and
the dataset seed. Account features (signup, login, tokens, profile API)
become Phase 4, and later phases shift by one (see `docs/PROGRESS.md`).
Building the whole schema first means later phases add services on top of
a schema whose constraints are already tested on both databases.

## D-021 — Money is integer paise
**Status:** Accepted (Phase 3)

Every amount is an `INTEGER` number of paise (`price_paise`,
`total_paise`, ...). Binary floating point cannot represent most decimal
amounts exactly, so float totals drift; `NUMERIC` would be exact too, but
integers are simpler, identical on SQLite and PostgreSQL, and impossible to
misuse with a float by accident. The dataset's whole-rupee prices are
converted by `rupees_to_paise`, which refuses floats and booleans instead of
rounding them. "Above ₹2,000" means `total_paise > 200000` (exactly ₹2,000
is a normal order).

## D-022 — One restaurant per cart, enforced by composite foreign keys
**Status:** Accepted (Phase 3)

A cart belongs to one restaurant (`carts.restaurant_id`). This matches how
food delivery works (one kitchen, one rider, one ETA) and keeps the ETA,
delivery fee and closed-restaurant rules simple. The database enforces it:
each cart item stores its `restaurant_id`, and two composite foreign keys
require it to equal both the dish's restaurant and the cart's restaurant. A
cart cannot switch restaurant while it holds items; the cart service will
ask the user, then empty the cart first. Rejected: multi-restaurant carts
(split orders, several ETAs and fees, more confusing confirmations).

## D-023 — Official ids for the catalogue, UUIDs for user data
**Status:** Accepted (Phase 3)

Restaurants and dishes use the dataset's ids (`R001`, `D0001`) as primary
keys: the seed cannot duplicate them, and logs, tests and eval traces refer
to the same ids as the dataset. Users, carts, orders, confirmations and
conversations use random UUIDs, so ids reveal no counts and cannot be
guessed or enumerated by another user. Child rows that are never addressed
from outside (items, events, messages) use integer keys.

## D-024 — Deletion policies: cascade personal data, restrict records
**Status:** Accepted (Phase 3)

Deleting a user without orders deletes all their personal rows (CASCADE).
A user with orders cannot be deleted (RESTRICT), because orders are
financial records; such an account is deactivated instead. Catalogue rows
that anything refers to cannot be deleted. A group-order contributor's
deletion keeps the cart lines and sets `added_by_user_id` to NULL. Every
foreign key states its policy explicitly; none relies on the default.

## D-025 — Placed orders are immutable: ORM guard plus database triggers
**Status:** Accepted (Phase 3)

Orders store snapshots (prices, names, allergens, address, ETA, totals) and
only their lifecycle columns may change. A `before_flush` guard gives app
code a clear `ImmutableRecordError`; database triggers (SQLite `RAISE(ABORT)`,
PostgreSQL plpgsql with SQLSTATE 23000) reject the same changes from raw SQL
or any other client. Both raise on both databases, and the tests cover each
layer separately. Trade-off: a future migration that recreates these tables
on SQLite (batch mode) must recreate the triggers; the migration test checks
that they exist at head.

## D-026 — Enums as VARCHAR + CHECK; allergens as rows
**Status:** Accepted (Phase 3)

Fixed vocabularies are stored as strings with a named CHECK constraint
generated from the Python enum, not as native PostgreSQL enum types: they
behave the same on SQLite, and adding a value is a plain constraint change
instead of an `ALTER TYPE`. Allergens (dish and user) are rows in
`dish_allergens` / `user_allergens` rather than JSON lists, so filters are
indexed SQL, unknown allergens are refused by the database, and "unknown"
(`allergen_status = 'unknown'`) is distinct from "none declared".

## D-027 — The seed owns dataset columns, never deletes, runs in one transaction
**Status:** Accepted (Phase 3)

`seed_catalog` inserts new ids, updates only dataset-owned columns whose
value differs, and counts the rest as unchanged, so a second run is a
no-op. App-owned columns (`dishes.is_available`, `dishes.description`) are
set on insert and never overwritten. Ids that are in the database but not
in the dataset are reported, never deleted, because carts and orders may
reference them. Users, carts and orders are never touched. The script
refuses a database that is not at the latest migration, processed files
that do not match their manifest, and production without
`--allow-production`; it commits once, or rolls back everything
(`--dry-run` always rolls back).

## D-028 — Confirmation IDs are stored only as a SHA-256 digest
**Status:** Accepted (Phase 3 schema; issued in the MCP phase)

`order_confirmations.token_digest` holds SHA-256 of the confirmation ID,
never the ID. The IDs will be long random values (`secrets`), so a fast
hash is enough (no salt or slow hash needed, unlike passwords), and a leaked
database row cannot be replayed. The row also binds the cart id, cart
version, a fingerprint of the cart contents and the total, an expiry and a
`consumed_at`; one confirmation can authorise at most one order (unique
`orders.confirmation_id`).

## D-029 — Extension points without empty tables
**Status:** Accepted (Phase 3)

Preference memory and group ordering are planned but not designed yet, so
no tables are created for them. Instead: `user_profiles.preferences` (JSON)
for remembered preferences, and `cart_items.added_by_user_id` for "who
added this line" in a shared cart. Real tables come with the features,
when their shape is known.

## D-030 — Phase 4 is accounts, and it includes `POST /api/eval/token`
**Status:** Accepted (Phase 4)

The Phase 4 request put `POST /api/eval/token` into the accounts phase (the
plan had it in Phase 6, with MCP). It fits there: the endpoint creates a
user, a profile and a token, all of which are accounts work. Phase 6 only
has to make `/mcp` accept the same tokens, through the same
`auth_service.user_from_token` function.

## D-031 — Short-lived JWT access tokens, no refresh tokens, logout by version
**Status:** Accepted (Phase 4)

- **Tokens:** HS256 JWTs signed with `JWT_SECRET`. They carry `iss`, `aud`,
  `sub`, `iat`, `nbf`, `exp`, `jti`, `ver`, `acct` and `use`, and no
  personal data. Verification accepts only the configured algorithm and
  requires every claim. The database then checks that the user exists, is
  active, and still has the same `token_version` and account type. PyJWT
  is told to enforce the RFC 7518 minimum key length, and the settings
  refuse a shorter secret.
- **No refresh tokens:** a refresh token only adds safety when it lives
  somewhere JavaScript cannot read (an `HttpOnly` cookie). That needs
  credentialed CORS and CSRF protection, which this API deliberately does
  not have (see ARCHITECTURE.md, CORS). A refresh token in `localStorage` is no safer than a
  longer access token. MCP clients also just hold one bearer token. So:
  one access token (60 min for users, 24 h for eval users), and the user
  logs in again when it expires.
- **Logout:** `users.token_version` is copied into each token as `ver`.
  Logout adds 1, which revokes **every** earlier token of that user at
  once, with no deny-list table. The price is one primary-key lookup per
  request, which we do anyway to reject deleted and disabled users.

## D-032 — In-memory, per-IP rate limits
**Status:** Accepted (Phase 4)

A small sliding-window limiter (`app/core/rate_limit.py`) protects:
- login: 20 per IP per minute, plus 5 failures per (IP, email) per 15
  minutes. Keying failures on IP + email slows guessing one account's
  password without letting a stranger lock a real user out;
- registration: 20 per IP per hour;
- `/api/eval/token`: 120 per IP per minute. The official run needs about
  40 tokens, so normal or repeated evaluation runs never hit the limit.

Every limit is configurable. The counters live in process memory, so
several server processes each count separately and a restart clears them.
That is enough for one small instance. A shared store (Redis) is the
upgrade path if we scale out, and no new paid service is needed now
(AGENTS rule 23). The client IP comes from `request.client.host`. Behind a
proxy, uvicorn's `--proxy-headers` with `FORWARDED_ALLOW_IPS` (already in
`scripts/start.sh`) supplies the real one; Phase 11 must set this for the
chosen host.

## D-033 — `POST /api/eval/token`: strict input, reference-point location
**Status:** Accepted (Phase 4)

- **Strict body:** unknown fields give `422`. A misspelt `"allergies"` must
  not silently create a user with no allergens: for an allergy, failing
  loudly is safer than accepting. The official intents send exactly
  `diet`, `allergens`, `city`, `budget`, so evaluators are not affected
  (all 40 profiles are tested).
- **`budget` may be `null`** (39 of the 40 official intents) and
  `allergens` may be omitted.
- **Location:** the city's reference point (P05, the mean of its restaurant
  coordinates, computed from the database with the pipeline's formula). The
  address is labelled `City reference point` with
  `location_source = city_reference`, so nobody mistakes it for a real
  address. Gurugram maps to Delhi's point (D-016), because ETAs must be
  measured from restaurants that exist.
- **Status `200`** with exactly `{"token": ...}`: the contract shows no
  other field.
- **Token lifetime:** 24 h (`EVAL_TOKEN_EXPIRE_MINUTES`), so a long run does
  not fail half-way.
- **Abuse protection:** strict validation, length caps, the per-IP limit,
  and no privileges to gain. Eval users are ordinary users with no email or
  password, and they cannot log in with a password. The app has no admin
  role at all. Eval users accumulate in the database; a clean-up job for
  old eval users can come with deployment (Phase 11).

## D-034 — Allergies the data cannot check are stored, not dropped
**Status:** Accepted (Phase 4)

`user_profiles.untracked_allergens` (JSON list) keeps real allergies that
the dataset has no field for: fish, sesame, mustard and so on. They are
shown back to the user, and Phase 5 must use them to refuse to call any
dish "safe" (P12). Unknown words are refused with `422`. A typo such as
"penauts" is never guessed and never silently dropped.

## D-035 — SQLite migrations run with foreign keys off, then verify
**Status:** Accepted (Phase 4)

Found while writing the Phase 4 migration: on SQLite, Alembic batch mode
changes a table by rebuilding it, including a `DROP TABLE` of the old one.
With foreign keys enforced, that drop deleted every row and fired
`ON DELETE CASCADE`. Downgrading the migration on a database with data
silently deleted every profile, allergen and address. `alembic/env.py` now
turns SQLite foreign-key enforcement off for the migration connection,
runs everything in one transaction, and finishes with
`PRAGMA foreign_key_check`: any broken reference makes the whole migration
roll back. PostgreSQL is not affected. A regression test inserts data,
migrates down and up, and checks that nothing was lost. It fails without
this fix: `(0, 0, 0)` rows instead of `(1, 1, 1)`.

## D-036 — One default delivery address per user (for now)
**Status:** Accepted (Phase 4)

The profile has exactly one delivery address, updated in place. The table
already supports several addresses with one default (partial unique
index), so an address book can be added later without a migration. The
address must be within 40 km (`CITY_RADIUS_KM`, shared with dataset
validation) of the city's reference point. Changing the city while the
saved address was entered by hand is refused, unless a new address (or
`null`) is sent in the same request. An order must never go to an address
in another city by accident.

## D-037 — Phase 5 is discovery, menus and ETA; carts and orders follow
**Status:** Accepted for Phase 5 (the user's request); renumbering of later phases proposed

The Phase 5 request covers restaurant and dish discovery, menus, delivery
ETA and opening hours only. Carts, order placement, the lifecycle and the
order-time guards therefore move to the next phase. Proposed plan: 6 cart
and orders, 7 MCP server, 8 Gemini agent, 9 frontend, 10 evaluation,
11 extras, 12 deployment. Pieces the ordering phase needs are already built
and tested: `cart_eta_minutes` (cart ETA) and
`catalog_service.ensure_accepting_orders` (`409 restaurant_closed`).

## D-038 — Catalogue matching runs in Python after one SQL query
**Status:** Accepted (Phase 5)

The catalogue is small: 3,000 dishes, 500 per city. One query loads the
candidate dishes with their restaurant and allergens. City, cuisine and
restaurant rating are filtered in SQL. Everything else runs in Python, one
dish at a time, through `dish_filter.dish_rejection_reasons`: diet,
allergens, price, spice, dish rating, ETA, availability and search words.
Reasons:

1. **The same-dish rule** (every filter applies to one dish, never to
   different dishes of a restaurant) is a plain loop that is easy to read
   and test.
2. **One implementation** answers "does this dish suit this user?" for
   search, menus, dish details and, later, the cart guards. It is checked
   against `dish_suits_diet` and `dish_is_allergen_safe` for every
   combination (unit tests).
3. **ETA depends on the delivery location,** which is per request.

Every sort ends with the id, so the order is total and pages never overlap
or skip. Search words are matched by word prefix in Python, so SQL
wildcards (`%`, `_`) have no special meaning. If the catalogue grows by
orders of magnitude, distance and the simple filters can move into SQL
(e.g. PostGIS) without changing the rules.

## D-039 — ETA: Haversine distance, a configurable speed, parallel kitchens
**Status:** Accepted (Phase 5; answers open issue 10, "travel speed")

The dataset README defines delivery ETA as `prep_minutes` plus travel time
from the restaurant's `lat`/`lng` to the user's address. The rule:

- distance by Haversine, rounded to 3 decimals;
- travel at `DELIVERY_SPEED_KMH`, default 20 km/h on the straight line,
  which is about 26–28 km/h on real roads (1.3–1.4 × detour);
- rounded to the nearest second, then up to a whole minute;
- dish ETA = prep + travel;
- cart prep = the slowest line, where a line takes
  `prep × ceil(quantity / ETA_PORTIONS_PER_BATCH)` (default 4).
  Different dishes cook in parallel; many portions of one dish cook in
  batches.

20 km/h was chosen because it gives realistic city ETAs on the official
data (15–67 minutes). Intent 1 ("arrives in 30 minutes") is feasible at
lunchtime: 6 qualifying dishes in Bengaluru. Limitations (no traffic,
weather, queue or road network) are documented in `docs/API_CONTRACT.md`.

## D-040 — Opening hours are enforced in Asia/Kolkata by default
**Status:** Accepted (Phase 5; supersedes D-017). **Deployment must confirm the setting.**

The Phase 5 request asks for opening-hour validation in Asia/Kolkata,
including overnight hours.

- `accepting_orders` = `is_open` AND (inside `opens ≤ now < closes` in IST,
  when `ENFORCE_OPENING_HOURS` is true, the default).
- Overnight hours (18:00–02:00) are open from the opening time until the
  closing time the next morning.
- `is_open: false` always closes a restaurant, whatever the setting.
- Times come from IANA zone data (`ZoneInfo("Asia/Kolkata")`); `tzdata` is
  pinned so Windows behaves like Linux.
- The current time is a FastAPI dependency (`get_now`), so tests freeze it.

**Trade-off:** with enforcement on, an evaluation run late at night IST
finds only the 12 overnight restaurants (in Hyderabad, Mumbai and Chennai).
For example, intent 1 (Bengaluru) has 0 results at 23:30. Whether the
deployed app keeps `true` or uses `false` is a decision for deployment.

## D-041 — A request can only make the profile's rules stricter
**Status:** Accepted (Phase 5, rule 10)

For a logged-in user:

- the diet is the strictest of profile and request;
- allergens are the profile's plus the request's;
- untracked allergies (fish…) mean no dish can be confirmed safe (P12, as
  in Phase 4);
- the maximum dish price is the lower of the request's and the default
  budget (a dish above the whole budget can never fit in an order);
- the city and delivery location come from the profile. Another city and
  raw coordinates are refused, not ignored, so the client learns why.

Any loosening attempt is reported in `notes`, and `applied_filters` says
where each rule came from. Catalogue endpoints also work without a login,
but a token that is sent and invalid is a `401`, never anonymous: silently
dropping a user's allergy rules would be the worst failure here. Whether
an explicit order may exceed the default budget (intent 5) is still open
for the ordering phase. Search only uses the budget as a per-dish cap.

## D-042 — Direct lookups ignore the city; restaurant text stays data
**Status:** Accepted (Phase 5, rule 9)

`GET /api/restaurants/{id}`, `/menu` and `GET /api/dishes/{id}` answer
for every user, because evaluators call `get_menu("R001")` and
`add_to_cart("D0001")` directly. A restaurant in another city is marked
`in_your_city: false`, with no ETA. Responses carry the cleaned
`safe_description` inside
`listing_text {description, trust: "untrusted_restaurant_text",
suspicious_content_removed}`. The raw description is never returned by any
endpoint (tested on all 8 injected official restaurants). Search words
match dish names (with the cuisine). Restaurant names only count in
restaurant search, because official names such as "Dosa Co 25" belong to
kitchens of other cuisines. Ids are case-insensitive. Malformed ids are
refused (`422`) before any lookup.
