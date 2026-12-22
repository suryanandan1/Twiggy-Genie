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
**Status:** Proposed (Phase 2; confirm in Phase 6 with `/api/eval/token`)

The dataset has six cities, but the challenge's own `/api/eval/token`
example uses "Gurugram". An explicit alias table maps old names and spellings
(Bangalore, Bombay, Madras, Poona, New Delhi). It also maps the NCR satellite
cities Gurugram, Gurgaon and Noida to **Delhi**, the nearest dataset city.
Anything else is rejected as "not served". This is our product decision, not
dataset data.

## D-017 — `is_open` gates orders; opening-hours enforcement is optional
**Status:** Proposed (to confirm in Phase 5)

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
