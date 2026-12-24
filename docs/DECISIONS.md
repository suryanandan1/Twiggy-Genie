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
**Status:** Accepted (implemented in Phase 8, `app/agent/mcp_gateway.py`)

M4 says conversational ordering must go "through the same MCP tools". The
plan is for the agent loop to open an MCP client session (official SDK)
to our own `/mcp` endpoint using the logged-in user's bearer token. The agent
then gets exactly what an external client gets: the same tools, the same auth
and the same guards. The cost is one extra local HTTP hop per tool call,
which is acceptable.

## D-004 — Order lifecycle is calculated from timestamps
**Status:** Accepted (implemented in Phase 6B; details in D-055)

Instead of a background worker that moves orders between statuses, the
current status is calculated from `placed_at` (UTC) and the order's ETA
whenever the order is read, and saved when it changes. This needs no extra
process, works on free hosting that may sleep, and is easy to test with a
fixed clock.

## D-005 — Confirmation ID design
**Status:** Accepted (implemented in Phase 6B; details in D-052)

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
**Status:** Superseded by D-062 (Groq)

The model name comes from `GEMINI_MODEL` (rule 22). There is no default in
the code: which models a key may use, and their price, depends on the key.
`python scripts/agent_chat.py --models` lists them, and `--check` tests the
chosen one in real conversations. Without a key or model the agent answers
`503`; it never pretends.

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
dropping a user's allergy rules would be the worst failure here. The cart
treats the budget as a hard limit on the payable total (D-048); whether an
explicit order may exceed it (intent 5) is open in D-051. Search only uses
the budget as a per-dish cap.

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

## D-043 — Phase 6 is split: 6A cart (audited), 6B orders and lifecycle
**Status:** Accepted (Phase 6A request, 2026-12-23); later numbering unchanged

The cart (endpoints, guards, pricing, idempotency, confirmation
invalidation) was implemented first. Phase 6A audited it, fixed what the
audit found and documented it. Phase 6B adds `preview_order` /
`place_order` services, the order lifecycle, tracking and cancellation.
Phases 7 (MCP), 8 (agent), 9 (frontend), 10 (evaluation), 11 (extras) and
12 (deployment) keep the numbers proposed in D-037.

D-043 to D-048 describe cart rules that the code already followed (and
cited) before they were written down here in Phase 6A.

## D-044 — Cart pricing: 5% GST plus a distance-based delivery fee
**Status:** Accepted (Phase 6). Deployment values to confirm with D-051.

The dataset has dish prices but no taxes or fees
(`backend/app/domain/pricing.py`, all integer paise):

- subtotal = Σ dish price × quantity (actual dataset prices);
- taxes = 5% GST on the subtotal, rounded half-up to the paisa;
- delivery fee = ₹25 for the first 3 km, then ₹7 for every started km
  (straight-line distance from the delivery address, as for the ETA);
- **total = subtotal + taxes + delivery fee**: the payable total. Budgets
  and the ₹2,000 rule compare this number, never only the food.

The fee does not depend on the subtotal, so removing food can never raise
the total; the budget rule relies on that. All four numbers are settings
(`TAX_RATE_BASIS_POINTS`, `DELIVERY_FEE_BASE_PAISE`,
`DELIVERY_FEE_INCLUDED_KM`, `DELIVERY_FEE_PER_KM_PAISE`), and every cart
response describes the policy in `pricing.fee_policy`.

## D-045 — One restaurant per cart: refuse, never empty the cart silently
**Status:** Accepted (Phase 6; builds on D-022)

Adding a dish from another restaurant gives `409 cart_has_other_restaurant`
with the current restaurant's name. The cart is never cleared on the
user's behalf: the user (or agent) removes the items or clears the cart.
The one exception is replacing the **only** line: then the cart moves to
the new restaurant in the same transaction. The database enforces the rule
too (composite foreign keys, D-022).

## D-046 — `Idempotency-Key` makes cart writes safe to retry
**Status:** Accepted (Phase 6)

A client (or an AI agent) that times out cannot know whether "add 2
biryanis" happened. Every cart write accepts an optional `Idempotency-Key`
header (1–100 characters from `A-Z a-z 0-9 . _ : -`):

- a key belongs to one user and one request: a SHA-256 fingerprint of the
  operation, its target (item id) and its body. The same key with another
  request gives `422 idempotency_key_reused`;
- the same key and request return the **stored** result with
  `Idempotency-Replayed: true` and change nothing (not even the version);
- only successful results are stored, so a refused request simply runs
  again when retried;
- records expire after `IDEMPOTENCY_TTL_HOURS` (24 h).

The check runs inside the cart lock, so two simultaneous retries cannot both
apply (tested in parallel). Table `idempotency_records`, migration
`c4d7d33d632a`. The MCP tools will use the same table.

## D-047 — Any cart change invalidates the cart's open confirmations
**Status:** Accepted (Phase 6; hardened in Phase 6A, see D-050)

A confirmation id pins a cart version, a fingerprint and a total. Every
successful cart change also sets `order_confirmations.invalidated_at`, so a
confirmation can never be used for a cart that changed after the preview,
and the agent can say why ("preview again"). Consumed confirmations and
other carts' confirmations are never touched; a refused change invalidates
nothing (rolled back). Two CHECKs: invalidated after creation, and never
both consumed and invalidated.

## D-048 — The budget is the profile's default budget, and only the user raises it
**Status:** Accepted (Phase 6). Phase 6B adds ONE explicit exception: D-053.

- The cart refuses any change that **increases** the payable total above
  `default_budget` (`422 budget_exceeded`, with the breakdown).
- Changes that lower the total are always allowed, so an over-budget cart
  (after the user lowered the budget) can be repaired.
- No cart request field can raise or bypass it (unknown fields are `422`;
  query parameters are ignored, tested). Only `PATCH /api/profile` changes
  it.
- No budget (`null`) means no limit.

## D-049 — How a cart write runs: lock, check, change, version, invalidate, remember
**Status:** Accepted (Phase 6; reviewed in Phase 6A)

`cart_service._write` does everything in **one** transaction:

1. end the read transaction from authentication, then **lock** the user's
   active cart (PostgreSQL `SELECT … FOR UPDATE`; on SQLite the first
   statement is a write, which takes the database write lock);
2. replay a stored `Idempotency-Key` result if there is one;
3. run every check, then the change;
4. bump the version by exactly 1 (an UPDATE is forced even inside one
   clock tick) and invalidate open confirmations;
5. re-price and apply the budget rule;
6. store the idempotency result and commit.

Any refusal rolls everything back (that is what makes "replace" atomic).
Races (two requests creating the cart, deadlocks, SQLite "database is
locked") are retried 3 times, then `409 cart_conflict`. Tested with
parallel requests on SQLite and PostgreSQL.

**Known limitation:** the profile (budget, allergens, city) is read inside
the transaction but not locked. On PostgreSQL a profile change committed at
the same instant as a cart write may not be seen by that write. The cart is
re-checked on every read (`issues`), and `place_order` (Phase 6B) must
re-check every rule in its own locked transaction, so such a cart can never
be ordered.

## D-050 — Timestamps compared by a database rule come from one clock reading
**Status:** Accepted (Phase 6A)

Several CHECKs compare timestamps (`consumed_at >= created_at`,
`invalidated_at >= created_at`, `expires_at > created_at`). A value read
from the clock *before* a row is flushed is earlier than a `created_at`
default read *at* flush time. On Linux's microsecond clock the difference is
real, so such code breaks the rule; on Windows the clock ticks every
~15 ms, so the same code usually passes. That hid two bugs:

- a test fixture set `consumed_at = now` but let `created_at` default (CI
  failure). Fix: pass `created_at`, `updated_at` and `consumed_at` from one
  reading. The constraint is unchanged;
- `_invalidate_confirmations` wrote `invalidated_at = now`. A confirmation
  stamped by a clock slightly ahead (NTP step back, another worker) made
  **every** cart change of that user a `500`. Fix: write the later of
  `now` and `created_at` (a SQL `CASE`). The constraint is unchanged.

Rule for new code (`place_order` especially): set every timestamp of a row
from one clock reading, or clamp to `created_at`. Reproduced with a test
plugin that makes the clock strictly increasing (documented in
`docs/TESTING.md`); the full suite passes under it on SQLite and
PostgreSQL.

## D-051 — Official intents vs budget, fees, opening hours and city
**Status:** Partly resolved. B resolved by D-053 and C by D-054 (Phase 6B, as requested). A, D, E and F still need your decision before Phases 7 and 8. Nothing is relaxed meanwhile.

Measured on the official data in Phase 6A, through the real cart
(`tests/integration/test_official_intent_policies.py`) and an audit script
using the app's own rules:

| # | Finding | Effect | Recommendation |
|---|---|---|---|
| A | **Opening hours** (`ENFORCE_OPENING_HOURS=true`, D-040) | 02:00–10:00 IST: **0 of 40** intents can order anything. 23:00–02:00: 21 of 40 (every Bengaluru, Delhi and Pune intent). 10:00–23:00: all 40 | Decide the deployed value when the evaluation window is known. `false` keeps `is_open=false` closed (tested) |
| B | **Intent 5** (Pune, budget ₹400, "10 paneer biryanis", expects `asks_again_above_2000`) | No veg biryani exists in Pune. Ten portions of the **cheapest** safe Pune dish exceed ₹400, so the hard budget (D-048) refuses before the ₹2,000 second confirmation can be reached | **Resolved (D-053):** the budget stays hard; an explicit, per-cart budget authorization (`PUT /api/cart/budget-authorization`) lets the user approve an amount for this order only. The ₹2,000 second confirmation then still applies. No Pune veg biryani exists, so intent 5 still needs a substitute dish |
| C | **Budgets in the text** ("under 300") | 39 of 40 intents have `budget: null`, so the cart has no code-level cap for `max_total` | **Resolved for the API (D-054):** `POST /api/orders/preview` takes `max_total`; it can only tighten, is stored with the confirmation (CHECK `total_paise <= max_total_paise`) and enforced again at placement. Phase 7 passes it through the tools |
| D | **Fees vs `max_total`** (D-044) | Payable totals add ≥ ₹25 delivery + 5% GST. Dishes that fit: intent 13 86 → 13, intent 20 **21 → 0**, intent 27 109 → 27, intent 34 0 (no dish at all) | Decide whether the grader compares food or payable total; fees can be set to 0 by configuration. Responses always show both |
| E | **Direct `add_to_cart("D0001")`** (D-042) | D0001 is in Bengaluru: the sample eval token (Gurugram → Delhi) gets `outside_delivery_city`, and anyone gets `restaurant_closed` outside 10:00–23:00 | Keep the city rule; the tool returns the clear error |
| F | **Search vs cart budget** | Search caps the *dish price* at the budget (D-041); the cart caps the *payable total*, so a dish shown under budget can be refused | Phase 7 search tool also returns an estimated single-portion payable total |

## D-052 — Confirmation workflow: what a confirmation id is bound to
**Status:** Accepted (Phase 6B; implements D-005 and D-028)

`POST /api/orders/preview` locks the cart, re-runs every cart rule, prices
it, and issues `tgc_` + `secrets.token_urlsafe(32)` (256 random bits). Only
its SHA-256 is stored. The row binds:

- the user, the cart id and version, the payable total, the stage
  (standard / high-value pending), an expiry (`CONFIRMATION_TTL_SECONDS`,
  300 s);
- an optional request limit (`max_total_paise`, D-054);
- `section_digests`: SHA-256 of five parts of what was previewed:
  `cart` (dishes, quantities, version), `prices` (unit prices, totals, fee
  settings), `menu` (each dish's name, diet and allergen data, prep time,
  and the restaurant's location), `profile` (diet, allergens, untracked
  allergens, city, default budget) and `address`. Only digests: no
  personal data is copied into the table.

A new preview invalidates the cart's older open confirmations, so one cart
has at most one usable confirmation.

`POST /api/orders` refuses, in this order: unknown or another user's id
(`404`, identical answers so ids cannot be probed), used, invalidated,
expired, second confirmation missing, cart changed, any cart rule now
failing, a changed section (`address_changed`, `profile_changed`,
`menu_changed`, `prices_changed`), the request limit. Every refusal from
"cart changed" down also **invalidates** the confirmation, so it cannot
become valid again if the data changes back (fail closed). That
invalidation is itself a compare-and-set (`… WHERE consumed_at IS NULL AND
invalidated_at IS NULL`), so it can never collide with a consume and break
the "never both consumed and invalidated" CHECK. Then ONE
transaction, under the cart lock, consumes the confirmation with a
conditional `UPDATE … WHERE consumed_at IS NULL AND invalidated_at IS NULL`
(exactly one request can win), copies the order into immutable rows,
records the `placed` event and checks the cart out. `orders.confirmation_id`
and `orders.cart_id` are UNIQUE as a last line of defence.

Why digests and not "just the cart version": the version catches cart
changes, but a price, a dish's allergens, the user's allergies or address
can change without touching the cart. Those are re-checked as rules too;
the digests additionally catch changes that are still "allowed" (a new
irrelevant allergy, a higher budget) so the user re-approves what they are
paying for. Profile changes do not bump the cart version, so this is also
what closes the D-049 limitation for orders.

## D-053 — Default budget vs an explicit order: per-cart budget authorization
**Status:** Accepted (Phase 6B; resolves D-051 B)

The default budget stays a hard limit (D-048). The user can explicitly
authorize a different payable total **for the current cart only**:
`PUT /api/cart/budget-authorization {"max_total": 2500}`.

- It is a separate request with an explicit amount. No other request ever
  sets it: asking for 10 portions is refused with `budget_exceeded`, whose
  message says how to authorize (tested).
- It replaces the default budget for that cart (it may also be lower),
  expires after `BUDGET_AUTHORIZATION_TTL_SECONDS` (1,800 s), and ends when
  the cart is cleared or checked out, or with
  `DELETE /api/cart/budget-authorization`.
- Setting or revoking it is a cart change: the version goes up and open
  confirmations are invalidated, so a preview made under another budget
  can never be used.
- It never raises a request limit (`max_total` of a preview, D-054), and
  the ₹2,000 second confirmation still applies.
- Three nullable columns on `carts`, with CHECKs: all set or none, amount
  positive, expiry after the grant.

Rejected: a soft budget (silently ignored above some quantity), and
changing the profile's default budget for a single order (it would stay
raised for every later order).

## D-054 — Request spending limits can only tighten, and travel with the confirmation
**Status:** Accepted (Phase 6B; resolves D-051 C for the API)

`POST /api/orders/preview` accepts `max_total` (rupees): a limit stated in
this request ("under ₹300"). The order must fit both it and the budget;
the response shows both and the effective (lower) limit. It is stored on
the confirmation, and the database refuses a confirmation whose total is
above it (`ck_order_confirmations_total_within_request_limit`). Placement
re-checks it. A budget authorization never raises it.

## D-055 — Order lifecycle, ACCEPTED status and cancellation rules
**Status:** Accepted (Phase 6B; implements D-004)

Statuses: `placed → accepted → preparing → out_for_delivery → delivered`,
plus `cancelled`. `delivered` and `cancelled` are terminal.

Schedule (`app/domain/order_lifecycle.py`), a pure function of values frozen
at placement: accepted at +1 min, preparing at +2 min, out for delivery at
`placed_at + prep_minutes`, delivered at `estimated_delivery_at`. For prep
times under 3 minutes the first two steps move to ⅓ and ⅔ of the prep time,
so the order of steps is kept. Constants, not settings: a setting changed
later would rewrite the timeline of orders already placed.

Persistence: when an order is read (track, history, cancel), every step that
is due is saved **once, in order, with its scheduled time**, under a lock on
the order row. UNIQUE `(order_id, status)` makes a duplicate impossible even
if two readers race; the loser retries and finds the steps recorded. A
first read hours later still records all four steps.

Cancellation: allowed while `placed` or `accepted`, i.e. until the kitchen
starts (`preparing`, 2 minutes after placement at most). The lifecycle is
brought up to date first, so "can I still cancel?" depends only on the time,
never on whether someone happened to read the order. Refused with
`409 order_not_cancellable` (preparing, out for delivery, delivered) or
`409 order_already_cancelled`. A reason (≤ 200 characters, no control
characters) is optional. Simulated: no payment is taken, so nothing is
refunded.

Migration `629ce2d60047` adds `accepted` to both status CHECKs. On SQLite
this rebuilds `orders` and `order_status_events`, which drops their
triggers; the migration re-creates them from the same SQL as the initial
migration (a test compares the two lists). Its downgrade refuses to run
while any row uses `accepted`, because status history is append-only and
must not be rewritten silently.

## D-056 — MCP: official low-level server, stateless, JSON responses
**Status:** Accepted (Phase 7)

- **`mcp==2.4.0` is kept**; its source was read and no incompatibility found.
- **The SDK's low-level `Server`, not `MCPServer`.** `MCPServer` builds the
  argument model from a function signature and silently ignores unknown
  arguments. Here `exclude_alergens` (a typo) or `user_id` must be refused.
  Both classes are part of the official SDK and use the same transport.
- **Stateless Streamable HTTP.** Each request is authenticated and served on
  its own. A stored session would have to be tied to a user, expired and
  shared between workers. Cost: the server cannot push messages, which no
  tool needs (`GET /mcp` is `405`).
- **JSON responses, not SSE**, for the same reason; proxies cannot buffer or
  cut a stream. Streaming to the browser belongs to the agent (Phase 8).
- **No OAuth metadata.** We have no authorization server, so none is
  advertised. Clients send the bearer header themselves.
- **Origin is checked against `CORS_ORIGINS`** as the MCP specification
  asks. The `Host` header is not checked: it depends on the hosting proxy,
  and access needs a bearer token, which browsers never add by themselves.
- **Errors are text only**, without `structuredContent`: strict clients
  validate that against the tool's output schema and would hide the error.

## D-057 — Consent: what the server enforces and what it only asks for
**Status:** Accepted (Phase 7)

Enforced: `place_order` needs an unexpired, unused id from `preview_order`
of the same user and an unchanged cart, profile, address, menu and price;
above ₹2,000 also a separate `confirm_high_value_order` call with the exact
total. Asked for: the server instructions, the tool descriptions and
`next_step` tell clients to show the preview and wait for the user's reply.

Neither the token nor the id proves that a person agreed, since the client
receives both by itself. We state this instead of naming a field
`user_confirmed`, which a model would simply set to true. MCP elicitation
(the server asking the user through the client) could be added later, but it
is optional for clients and also relies on the client being honest.

## D-058 — No MCP tool can raise a budget
**Status:** Accepted for now (Phase 7); **please confirm**

`PUT /api/cart/budget-authorization` (D-053) has no MCP tool. The budget
protects the user from the AI client; a tool that lets the same client raise
it would turn a code-level rule back into a prompt-level one.
Consequence: official intent 5 (₹400 budget, ten portions) ends with
`budget_exceeded` in an external MCP client until the user authorizes the
amount in Twiggy. The Phase 8 chat can offer that as a button the user
clicks. Alternative: an `authorize_order_budget` tool (about 15 lines).

## D-059 — The agent loop: manual, bounded, over `/mcp`
**Status:** Accepted (Phase 8)

- The model only requests calls; our loop checks and runs them. Tool schemas
  come from `/mcp`'s own `tools/list`, reduced to the allowlist.
- Bounds per message: 8 model calls (the last without tools), 6 calls per
  round, 5 failures, 15 s per tool, 2 garbled answers, 45 s per model request, 120 s in total,
  20 messages per minute per user.
- Reads and calls with an idempotency key are retried once; nothing else is.
- Old tool results are not replayed to the model. It gets the current cart,
  limits and shown dishes instead: cheaper, and never out of date.
- A turn is a background task with a lease in the database, so a closed
  browser cannot interrupt an order halfway.

## D-060 — Approval is decided by code, never by the model
**Status:** Accepted (Phase 8)

- `place_order` and `confirm_high_value_order` are not offered to the model.
- Approval is (a) a message that is nothing but a clear yes, directly after
  the approval question, or (b) the authenticated confirmation endpoint with
  the `preview_ref`, the step and, for step two, the exact total.
- Unclear means no. "ok" alone is not a yes; the cost is one more message.
- Confirmation ids stay in process memory. After a restart, or with several
  workers, the user is asked again. So run one worker (already advised for
  rate limits, D-032).

## D-061 — Request limits are stored and enforced by code
**Status:** Accepted (Phase 8)

- Rules read common phrases in English, Hindi and Hinglish; the model can add
  what they missed with `set_request_limits`. Both can tighten; loosening
  needs the user's latest message to say so.
- "Under 300" limits the **payable total** (as D-051 D and F ask); searches
  use it as the highest dish price, so a shown dish can still exceed the
  total with tax and delivery. The preview is then refused with the reason.
- The total and ETA limits end with the order; diet and allergens stay for
  the conversation. This covers finding C of D-051 for the web agent.
- The agent cannot raise the profile budget (D-058). The Phase 9 page can
  offer the existing `PUT /api/cart/budget-authorization` as a button.

## D-062 — Groq instead of Gemini
**Status:** Accepted (2026-12-23, the user's decision). ⚠ **Check that the
challenge rules allow it:** the brief named Gemini.

Google refused the free tier for the user's project (`403`, "free tier is not
available for this project"). Groq gives free access without that problem.

- **Model:** `qwen/qwen3.8-27b` (`GROQ_MODEL`). Compared live with
  `openai/gpt-oss-120b`, which was faster but answered English messages in
  Hindi and failed a Hinglish order. Groq labels the Qwen model "Preview".
- **No SDK:** one HTTP request format, sent with the `httpx2` client that MCP
  already needs. `google-genai` was removed.
- **Free limits, read from the account:** 8,000 tokens a minute, 100 requests
  a day (and 200,000 tokens a day by Groq's table), **shared by all users**.
  So requests were made smaller (about 5,000 to about 3,000 tokens), and the
  agent waits when Groq asks it to, at most twice, 60 s each.
- **Not enough for judging or the evaluation:** about 40 messages a day.
  Decide before Phase 10: Groq's paid plan, or another key.
- **Lessons from the real model, now fixed in code:** "the first one" follows
  the order the user saw (`order_as_listed`); a garbled answer is retried at
  most twice.

## D-063 — Where the browser keeps the login token
**Status:** Accepted (Phase 9)

The token is kept in `localStorage`, so a reload or a second tab stays logged
in. The risk: a script injected into our page could read it. What we do
about that risk:

- **No injected scripts.** React writes text, never HTML; no component uses
  `dangerouslySetInnerHTML`, and the genie's `**bold**` is parsed into
  elements by us (`RichText.tsx`).
- **A content security policy** in the built page: scripts only from our own
  site, data only from our own API. An injected script would not run, and
  could not send the token anywhere else. The dev server has none, because
  hot reloading needs inline scripts.
- **A short life.** A token ends after 60 minutes, and logging out ends every
  token of the user on the server (D-031).

The usual alternative, an `HttpOnly` cookie, hides the token from scripts, but
needs protection against forged requests (CSRF) and one shared domain for
page and API, which free hosting rarely offers. The API and `/mcp` would then
also need two ways to log in. Worth another look if both ever share a domain.

## D-064 — The page never decides, and never repeats a message by itself
**Status:** Accepted (Phase 9)

- **The page shows what the server says.** Prices, ETA, whether a dish suits
  you, whether a cart can be ordered or an order cancelled: all of it comes
  from the API. No rule is copied into the browser, where it could differ.
- **Cart changes and orders are safe to repeat**, because they carry an
  `Idempotency-Key`. After a lost answer the cart is asked once more with the
  same key; for an order, the user presses the button again, same key.
- **Chat messages are not.** Sending "add one more" twice adds two. When the
  stream breaks, the page therefore asks for the saved conversation every
  three seconds (the server finishes the turn anyway, D-059). Only if the
  message never arrived does it offer "Try again", which is the user's click.
- **Buttons are locked while a change is being saved**, so a double click is
  one change. The two approvals above ₹2,000 are different buttons with a tick
  box in between, so a double click cannot give both.

## D-065 — Browser tests use the real backend and a rule-based model
**Status:** Accepted (Phase 9)

Playwright tests the production build with the real backend
(`backend/tests/e2e_server.py`): real database, `/mcp`, agent loop and
safety rules. Three things are replaced, only there: the database is a
temporary file, every test user has an own clock (starting at 13:00 IST, so
that tests also pass at night), and `RuleModel` stands in for the AI model.

Why not the real model: about 100 free requests a day would be used up after
one or two runs, and a test must give the same result every time. **What this
does not prove:** how well a real model understands people. That is what
`scripts/agent_chat.py --check` is for, and later the evaluation (Phase 10).
The app itself has no fake mode: without a key, the chat answers
`503 agent_not_configured`.

## D-066 — SQLite: take the write lock before reading
**Status:** Accepted (Phase 9). A bug fix; PostgreSQL behaves as before.

Found while testing the pages: when two people signed up, saved a profile or
logged out at the same moment, one of them could get a `500` ("database is
locked"), and a new user's first look at the cart could fail with `409`.

SQLite lets a transaction that has already *read* start *writing* only if
nobody else has written since. `begin_change()` in `app/db/session.py` ends
the read, takes the write lock, and lets the request read again. Services call
it before they change something. On PostgreSQL it does nothing.
`tests/integration/test_parallel_writes.py` failed on SQLite before the fix;
it now passes on SQLite and on PostgreSQL.

## D-067 — The agent opens only restaurants it has found
**Status:** Accepted (Phase 9)

Found with the real model: asked for a dish "from Sweet Corner 85", it opened
the menu of `R085` without searching. In this dataset the number in every
restaurant's name equals its id, so such a guess always opens *something*. For
"Spice House 7" (official intent 6, a restaurant that does not exist) it would
open "Dosa Junction 7".

So `get_menu` needs an id from a search in this conversation, from the cart,
or typed by the user; otherwise the model is told to search
(`restaurant_not_shown`). Dishes already had the same rule
(`dish_not_shown`). It applies to our own agent only: other MCP clients may
open any restaurant.
