# Testing

Phase 10 review, 2026-12-24: `npm test -- --pool=threads --maxWorkers=2`
passed 116 tests in 14 files. The default fork worker mode failed to start
workers with `spawn EPERM` in this environment. A targeted backend run of
`tests/unit/test_agent_llm.py`, `tests/security/test_dataset_injection.py`
and `tests/unit/test_dietary.py` passed 91 tests. These results do not
establish live Groq behavior or full security coverage.
With a workspace SQLite database, `tests/security/test_mcp_security.py` and
`tests/integration/test_mcp_protocol.py` also passed 91 tests in 54.08 s.
`npm run test:e2e` could not start: process creation failed with `spawn EPERM`.
The full backend run with `TEST_DATABASE_URL` pointing to a workspace SQLite
file finished with 1,568 passed and 141 errors in 321.98 s. The displayed
setup traceback showed permission denial in pytest's temporary directory;
an attempted workspace `--basetemp` retry also received access denied. The
The complete suite was rerun outside the restricted sandbox on 2026-12-24:
**1,709 passed in 322.81 s**. This includes the cases that previously errored.
After installing the matching Playwright Chromium headless shell, the full
browser suite passed **34 tests, with 2 intentionally skipped**, in 3.3 min.
Those skips avoid repeating a tablet-only check and a check of shared build
files in the phone project. Browser tests use a stand-in model, not live Groq.

> Results below are only ever copied from real test runs (rules 11 and 20).

## Strategy

| Level | Tool | What it covers | Status |
|---|---|---|---|
| Unit | Pytest | Pure functions, settings validation, DB helpers, dataset pipeline, safety vocabulary, money, tokens, password hashing, rate limiter, request schemas, ETA, opening hours, dish filter, pricing, cart retries, idempotency keys, order lifecycle | ✅ Phases 1–6B |
| Integration | Pytest + real database / official dataset | REST routes, lifespan, migrations, official dataset checks, database constraints and relationships, seed, accounts/profile/eval API, catalogue API, official-catalogue oracle, cart API, cart concurrency, confirmations and idempotency, official intents vs cart and order policies, order API, order concurrency, lifecycle persistence | ✅ Phases 1–6B |
| Security | Pytest | Attacks and misconfiguration, ZIP attacks, prompt injection, order tampering, forged/expired/revoked tokens, cross-user access, secrets in logs, catalogue text and filter bypass, cart isolation and guardrail bypass, confirmation-id attacks, the ₹2,000 rule, budget bypass, order isolation | ✅ Phases 1–6B |
| MCP | Pytest + official MCP client | `/mcp` over real Streamable HTTP with bearer tokens: discovery, all tools, attacks | ✅ Phase 7 |
| Frontend unit/component | Vitest + Testing Library + jsdom | API client, login store, stream reader, chat, every page against a pretend backend | ✅ Phase 9 |
| End to end | Playwright + axe | The production build in a real browser with the real backend (only the AI model is a stand-in), desktop and phone, accessibility | ✅ Phase 9 |
| CI | GitHub Actions | Everything above, on every push and PR | ✅ configured (not yet run on GitHub) |

Every feature gets tests for:
- **Success cases**: the normal path works.
- **Edge cases**: empty cart, closed restaurant, zero or huge quantities,
  expired confirmation, budget exactly at the limit, and so on.
- **Security attacks**: user A reading or changing user B's cart or order,
  forged or reused confirmation IDs, allergen or diet bypass attempts,
  prompt-injection text in restaurant descriptions and user messages,
  missing or invalid bearer tokens.

## Which database do the tests use?

`backend/tests/conftest.py` decides before the app is imported:

- **Default:** a fresh SQLite file in a temporary folder, deleted after the run.
  Nothing to install, and your `backend/twiggy_dev.db` is never touched.
- **`TEST_DATABASE_URL` set:** that database. CI sets it to PostgreSQL 17,
  so every backend test runs on both databases (see D-008).

Tests build their own `Settings(_env_file=None)`, so your local `.env` file
cannot change test results.

**Database fixtures (Phase 3).** `migrated_engine` empties the test database
and migrates it to head **once per run** (`downgrade base`, `upgrade head`).
`db_session` wraps each test in a transaction that is always rolled back:
`commit()` and `begin_nested()` inside a test only use SAVEPOINTs, so tests
can expect `IntegrityError`s and still leave no data behind. The seed-script
tests are the exception: the script commits, so each of those tests uses its
own throwaway SQLite file.

**API fixtures (Phase 4).** API tests go through the real app, whose sessions
commit, so they cannot use the rolled-back `db_session`. Instead the
`served_catalog` fixture **commits** six test restaurants (Bengaluru ×2,
Delhi, Mumbai, Chennai, Hyderabad; deliberately none in Pune) and yields
each city's expected reference point. Afterwards it deletes every user and
those restaurants, so later tests still see an empty database. `api` is a
`TestClient` with that catalogue. Every test builds a fresh app, so
rate-limit counters start at zero; rate-limit tests build their own app with
low limits. Helpers are in `tests/api_support.py`. Any SQLAlchemy warning fails the run
(`filterwarnings = error::sqlalchemy.exc.SAWarning`).

**Committed orders (Phase 6B).** Placed orders are permanent: triggers
refuse to delete them, and a user with orders cannot be deleted
(RESTRICT). The two committing fixtures (`served_catalog`, `catalog`)
therefore call `tests/order_support.py::purge_order_history` before deleting
users. It is **test-only**: inside one transaction it switches the order
triggers off (PostgreSQL `ALTER TABLE … DISABLE TRIGGER USER`; SQLite drops
them and re-creates them from their stored SQL), deletes the order rows,
switches them back on, and asserts that every trigger is back before
committing. Nothing in the app does this, and the immutability tests keep
running against the real triggers.

## How to run (Windows PowerShell)

Everything, as CI does:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\check.ps1
```

Backend (from `backend\`):

```powershell
.\.venv\Scripts\python.exe -m pytest                      # all tests
.\.venv\Scripts\python.exe -m pytest tests\security       # one folder
.\.venv\Scripts\python.exe -m pytest -k cors              # tests whose name matches
.\.venv\Scripts\python.exe -m pytest --cov                # with coverage report
.\.venv\Scripts\python.exe -m ruff check .                # lint
.\.venv\Scripts\python.exe -m ruff format --check .       # formatting
```

Against PostgreSQL (needs `docker compose up -d db`):

```powershell
$env:TEST_DATABASE_URL = "postgresql+psycopg://twiggy:twiggy@localhost:5432/twiggy_test"
.\.venv\Scripts\python.exe -m pytest
Remove-Item Env:TEST_DATABASE_URL
```

Frontend (from `frontend\`):

```powershell
npm test              # Vitest, once
npm run test:watch    # Vitest, re-runs on save
npm run lint          # ESLint
npm run format:check  # Prettier
npm run typecheck     # TypeScript
npm run test:e2e      # Playwright (see "Web page tests")
```

## Dataset tests (Phase 2)

The official dataset is downloaded, not committed (D-013). Get it once:

```powershell
cd backend
.\.venv\Scripts\python.exe scripts\fetch_dataset.py
```

Without it, the 19 tests in `integration/test_official_dataset.py` are
**skipped** with a clear reason, and everything else still runs, because it
uses small synthetic datasets from `tests/dataset_factory.py`. CI sets
`REQUIRE_DATASET=1`, which turns a missing dataset into a failure, so those
tests can never be skipped silently there.

```powershell
.\.venv\Scripts\python.exe -m pytest tests\unit\test_dataset_validate.py   # one file
$env:REQUIRE_DATASET = "1"; .\.venv\Scripts\python.exe -m pytest; Remove-Item Env:REQUIRE_DATASET
```

**Phase 2 backend inventory: 247 new tests**

| File | Tests | Covers |
|---|---:|---|
| `unit/test_dietary.py` | 48 | Allergen synonyms ("peanuts", "nuts" → both, "seafood"); unsupported (fish) and unrecognised (typos) words; diet synonyms; vegan rejected; diet × dish matrix incl. contradictory data; allergen safety with unknown lists |
| `unit/test_geography.py` | 18 | City aliases incl. Gurugram → Delhi; unserved cities rejected; haversine distance |
| `unit/test_opening_hours.py` | 19 | Parsing; boundaries; ranges crossing midnight; invalid strings |
| `unit/test_dataset_raw.py` | 23 | Strict types (no "150" → 150), unknown fields, missing safety fields stay `None`, CSV boolean/allergen conversion, errors don't echo input |
| `unit/test_dataset_validate.py` | 56 | On synthetic data, each test breaks one thing: duplicate ids, broken foreign keys, negative/zero prices, bad coordinates, missing values, invalid hours, unknown allergens/cities/diets, jain on non-veg, CSV≠JSON, injections, unknown restaurant names in intents, candidate counting |
| `unit/test_dataset_normalize.py` | 19 | Ids preserved and sorted; policies P03–P09 with synthetic missing values; manifest content; byte-identical repeat runs; nothing written on failure; no description text in the manifest; every policy documented in `docs/DATASET.md` |
| `security/test_dataset_injection.py` | 27 | 16 attack phrasings flagged; ordinary descriptions not flagged; case tricks; `safe_description` keeps clean sentences exactly; text is never executed |
| `security/test_safe_extract.py` | 18 | Zip slip, absolute/drive paths, backslashes, nested folders, wrong top folder, bad file types, symlinks, oversize file, zip bomb, too many entries, case-insensitive duplicates, wrong file list; nothing written on refusal |
| `integration/test_official_dataset.py` | 19 | Pinned checksums; 0 errors; 120/3000/40/6 counts; 20 per city; CSV = JSON; the 8 injected and 9 closed restaurants; reported discrepancies; R001/D0001 preserved; verbatim descriptions; clean `safe_description`; scripts' exit codes; repeatable prepare; manifest |

## Database tests (Phase 3)

All of them run on SQLite by default and on PostgreSQL when
`TEST_DATABASE_URL` is set (CI does both). Constraint tests check **which**
constraint fired, not just that something failed (`tests/db_checks.py`):
CHECK errors name the constraint on both databases; for UNIQUE and FOREIGN
KEY errors SQLite only names columns or nothing, so the PostgreSQL run is
the stricter one.

**Phase 3 backend inventory: 134 new tests** (counted with `pytest --collect-only`)

| File | Tests | Covers |
|---|---:|---|
| `unit/test_money.py` | 11 | Rupees → paise is exact; floats, bools, strings refused; ₹2,000.00 is not high value, ₹2,000.01 is |
| `unit/test_processed_dataset.py` | 12 | Fresh processed files load; hand-edited file, missing file or manifest, corrupt or wrong-shaped manifest, other schema version, recorded validation errors, wrong combined checksum, file missing from the manifest, and a record edited *with* matching checksums: all refused |
| `integration/test_migrations.py` | 4 (+3) | Upgrade → `check` → downgrade → upgrade; all 15 tables and 6 triggers at head; downgrade removes tables, triggers and PostgreSQL functions; trigger column list = model columns − lifecycle columns |
| `integration/test_db_constraints.py` | 65 | One active cart per user; quantity 1–50; dish once per cart; no mixed restaurants (honest or lying `restaurant_id`); no items without a restaurant; no restaurant switch with items; optimistic locking (`StaleDataError`); enum/allergen CHECKs via raw SQL; credentials, email case and uniqueness; budget range; one default address; dish, restaurant, address, confirmation and order CHECKs; high-value stage vs total; unique reference / cart / confirmation per order; line total; aware-UTC timestamps; message rules |
| `integration/test_db_relationships.py` | 9 | Both directions of every relationship; declared-empty vs unknown allergens; item and event order; user without orders: everything cascades (ORM and raw SQL); user with orders: refused; catalogue rows in use: refused; contributor deletion sets `added_by_user_id` NULL |
| `security/test_order_immutability.py` | 17 | ORM guard: snapshot columns, items and events cannot change, nothing can be deleted; lifecycle changes and cancellation allowed. Triggers (raw SQL): snapshot changes refused, including a money change that keeps every CHECK satisfied; deletes refused; item/event updates refused; unchanged values and lifecycle updates allowed |
| `integration/test_catalog_seed.py` | 10 | First run inserts; second run changes nothing; ids, paise, variants, allergens, opening hours stored; changed values updated and counted (incl. allergens → unknown); app-owned `is_available` survives; orders keep their price snapshot after a price change; extra DB rows reported, not deleted; duplicate dataset ids refused; failure part-way leaves nothing; injected description kept verbatim with a safe copy |
| `integration/test_official_seed.py` | 2 | Official data: processed checksum = committed manifest; 120 restaurants R001–R120, 3,000 dishes D0001–D3000, allergen rows = declared allergens (3,133), every price × 100, the 8 injected and 9 closed restaurants flagged; second run 0 inserted / 0 updated |
| `integration/test_seed_script.py` | 5 | Exit 3 on an unmigrated DB, 2 on missing data, 4 on production without the flag; seed then "Already up to date"; dry run writes nothing |

**PostgreSQL, run locally.** Docker is not installed here, so PostgreSQL was
run with the `pgserver` Python package (bundled PostgreSQL **16.2** binaries,
installed in a scratch virtual environment, *not* a project dependency) on
`127.0.0.1:54329`. CI uses PostgreSQL **17.12**; the version gap is noted,
and CI remains the reference run.

## Accounts tests (Phase 4)

**Phase 4 backend inventory: 285 new tests** (counted with `pytest --collect-only`)

| File | Tests | Covers |
|---|---:|---|
| `unit/test_passwords.py` | 6 | Hash is Argon2id with m=65536, t=3, p=4; right/wrong password; unique salts; malformed hash → `False`, never an exception; weaker hash flagged for re-hash |
| `unit/test_tokens.py` | 35 | Round trip; payload holds only the 10 claims (no personal data); expired; not yet valid; tampered payload; tampered signature; other secret; `alg: none`; HS512 when HS256 is configured; wrong issuer; wrong audience; audience list; each required claim missing (×10); `use`, `sub`, `acct`, `ver` malformed; garbage strings; HS512 with a short secret refused by settings |
| `unit/test_rate_limit.py` | 10 | Limit then 429 with `Retry-After`; sliding window; independent keys; `check`/`record`/`reset`; memory cap; exact counts under 5 threads; bad configuration; limits follow settings |
| `unit/test_account_schemas.py` | 107 | All four diets and synonyms; vegan and unknown diets; city aliases (Gurugram → Delhi…) and unknown cities; errors never echo input; allergen words kept for normalisation, unknown words refused by position, list cap; valid and invalid budgets (0, negative, > ₹1,00,000, 3 decimals, strings, booleans, NaN, ∞); unknown fields refused; email trimming/lower-casing and invalid emails; weak passwords; password containing the email; names with control characters vs Indic zero-width joiners; address rules (lat+lng pair, ranges, PIN code); `null` rules of `PATCH` |
| `unit/test_money.py` | 11 (+11) | Decimal rupees → paise is exact; fractions of a paisa, floats and non-finite values refused; paise → rupees for display |
| `integration/test_auth_api.py` | 23 | Register (201, lower-cased email, Argon2id stored, no password or hash in the response, full profile, reference address); duplicate email in any case → 409; invalid input → 422 and nothing created; unserved city rolls back the whole sign-up; login; wrong password vs unknown email give identical answers; disabled account revealed only with the right password; `/me` needs a token; logout revokes every token; login and registration rate limits (per IP, per account, reset on success); old hash upgraded at login; simultaneous duplicate sign-up → 409, not 500; password error names the field |
| `integration/test_profile_api.py` | 35 | Default profile (diet unset, reference address); all four diets; allergens normalised, replaced, cleared, untracked kept; unknown allergen → nothing changes; budget set, change, clear, invalid; city change moves a reference address; unknown vs unserved city; address with coordinates, too far away, without coordinates; city change with a hand-entered address refused until a new address or `null` is sent; address needs a city; one address per user; invalid modifications (empty, nulls, `user_id`, `email`, `account_type`, vegan, half coordinates) → 422; auth required; no catalogue → 503 |
| `integration/test_eval_api.py` | 31 | The contract example returns exactly `{"token"}`; the token works and the profile matches (Gurugram → Delhi reference point, peanuts → peanut, ₹500 → 50,000 paise); fresh user per call, no email or password, no carts; all four diets; budget `null` or omitted; allergens omitted, untracked kept; 14 invalid inputs → 422 and **no user created**; missing fields; unserved city; auth headers ignored (always a new user); eval token lifetime setting; rate limit 429 with `Retry-After`; 80 quick calls fit the default limit; no catalogue → 503 |
| `integration/test_official_seed.py` | 2 (+1) | **All 40 official intent profiles**, sent exactly as the raw file has them, create eval users whose location equals `cities.json`'s reference point |
| `integration/test_migrations.py` | 4 (+1) | Downgrading and re-upgrading the Phase 4 migration keeps every user, profile, allergen and address row (regression test for D-035; it fails without the fix) |
| `security/test_auth_security.py` | 25 | Tokens signed with another secret; payload swapped to another user; `alg: none`; expired; wrong audience or issuer; user that never existed; forged account type; malformed `Authorization` headers; token in the query string ignored; deleted, disabled and logged-out users; cross-user reads and writes; `user_id` in the body (422) or query (ignored); no `/api` route takes an id; registration cannot create privileged or eval accounts; eval token cannot gain a password; registering an existing email cannot take over the account; **logs contain no passwords, tokens, emails or addresses** (real log output captured) |

## Catalogue tests (Phase 5)

**Fixtures.** `catalog` **commits** a small hand-made catalogue
(`tests/catalog_support.py`). Each row exists for one rule:
- an overnight restaurant;
- an `is_open=false` one;
- a far-away one;
- Delhi and Mumbai restaurants;
- jain, veg, egg, nonveg and unknown-classification dishes;
- unknown allergens and fish;
- an unavailable dish;
- a cheap-slow / expensive-fast pair.

The fixture deletes all of it, and every user, afterwards. `set_now(moment)`
freezes the app's clock (default 13:00 IST) through
`app.dependency_overrides[get_now]`. `cat` is a client with both.

The official-data tests seed the real catalogue inside the rolled-back
`db_session` and compare the service with an **independent oracle**,
written in the test from the canonical records.

**Phase 5 backend inventory: 308 new tests** (counted with `pytest --collect-only`)

| File | Tests | Covers |
|---|---:|---|
| `unit/test_eta.py` | 41 | Haversine (1° of latitude = 111.195 km, symmetry, real city distance); travel rounding (exact minutes, rounding up, no float fuzz); impossible input; invalid coordinates (out of range, NaN, ∞, booleans, strings); batches of 4 and configurable batch size; parallel dishes; the documented 66-minute example; empty cart; invalid lines |
| `unit/test_opening_hours.py` | 35 (+16) | Daytime and overnight status at every boundary (opening minute open, closing minute closed, after midnight in the same session); UTC input converted to IST; month and year boundaries; no hours = no limit; naive time refused |
| `unit/test_dish_filter.py` | 102 | The diet filter equals `dish_suits_diet` for **every** diet × veg_type × jain combination; the allergen filter equals `dish_is_allergen_safe` for 24 combinations; the four diets; exact veg_type; unknown allergens; untracked allergies; inclusive price, spice, rating and ETA limits; unknown ETA fails closed; all reasons for one dish; search words (stopwords, plurals, prefixes, cap of 8) |
| `unit/test_catalog_schemas.py` | 26 | Defaults; coordinates in pairs and in range; synonyms; prices (plain decimals only: no exponent, sign, NaN, ∞, booleans or 3 decimals); blank `q`; ordered spice range; comma and repeated allergens; unknown fields |
| `unit/test_catalog_availability.py` | 10 | Availability statuses; `is_open=false` beats report-only hours; `ensure_accepting_orders` (409 `restaurant_closed` with the opening time); bad stored coordinates give no ETA instead of an error; the real clock is aware UTC |
| `integration/test_catalog_api.py` | 76 | Cities and cuisines; default results (only restaurants accepting orders, no unavailable dishes); every response field; **veg, jain, eggetarian and nonveg**; jain flag and exact classification; profile diet applied and **not weakened**; **allergen exclusion** (request, profile + request, untracked fish, unknown words); **cheap and fast must be the same dish**; **combined budget and ETA**; budget cannot be raised; spice and ratings; 14 invalid values; search words through restaurant search; restaurant names in restaurant search only; cuisine filter; **no matching dishes**; **city isolation** (anonymous, logged in, another city refused, direct lookups across cities); ETA from the saved address and from request coordinates; **invalid coordinates** (8 cases); ETA needs a location; configurable speed; **closed restaurants**; **overnight hours** through the night; late-night search; report-only hours; restaurant and dish sorts; ties broken by id; **stable pagination** on 4 endpoints; offset past the end; menus (hidden dishes, reasons, closed restaurant, ETA filter); details; **invalid ids** (7 cases) |
| `integration/test_official_catalog.py` | 6 | **All 40 intent profiles see exactly the oracle's dishes** (diet, allergens, budget, city, open now); 500 dishes per city and no other city; the 9 closed restaurants never appear; at 23:30 IST exactly the 12 overnight restaurants accept orders; intent 1 is feasible at lunch and impossible at 23:30; `get_menu("R001")` for a Mumbai user; the 8 injected raw descriptions never appear |
| `security/test_catalog_security.py` | 31 | The raw description and injection text never appear on 6 endpoints; `listing_text` clean and labelled; injected "peanut-free" claims do not change the allergen result; invalid, `alg: none`, Basic and logged-out tokens → 401 (never anonymous); public lists need no token; 5 smuggled parameters → 422; 7 loosening attempts never reveal unsafe dishes; hostile search text (SQL, markup, emoji); SQL wildcards are not wildcards; oversized and control-character input; errors never echo input |
| `security/test_auth_security.py` | 25 (changed) | "No id in URLs" now allows exactly the public catalogue ids `{restaurant_id}` and `{dish_id}` |

## Cart tests (Phase 6, audited in Phase 6A)

**Fixtures.** The cart tests reuse the Phase 5 catalogue (`cat`: committed
test catalogue, clock frozen at 13:00 IST). `tests/cart_support.py` names
its dishes (`MASALA_DOSA`, `JAIN_THALI`, `NIGHT_BIRYANI`…) and wraps the
endpoints (`add`, `patch`, `remove`, `clear`, `view`). Shoppers are eval
users in Bengaluru (`shopper(cat, diet=..., allergens=..., budget=...)`).
The official-intent tests seed the real catalogue in the rolled-back
`db_session` (its commits are SAVEPOINTs, so the cart service's own commits
work there) and call `cart_service` directly.

**Phase 6 + 6A backend inventory: 254 tests** (`pytest --collect-only`):
212 written with the cart in Phase 6 but never listed here before, and 42
new in Phase 6A (27 guardrail, 7 official-intent, 1 cart-state,
1 migration, 6 settings). 1,041 + 212 + 42 = 1,295.

| File | Tests | Covers |
|---|---:|---|
| `unit/test_pricing.py` | 34 | 5% GST rounded half-up; delivery fee per started km (no float fuzz); the documented example; total = parts; removing food never raises the total; empty cart; invalid lines, distances and policies |
| `unit/test_cart_schemas.py` | 43 | Add/update bodies (exactly one of quantity / delta / dish_id; strict integers; id normalised); idempotency fingerprints depend on operation, target and body only; valid and invalid keys |
| `unit/test_cart_retries.py` | 13 | Which database errors are races (retried) and which are bugs or rule errors (never retried); a race succeeds on retry; a persistent race becomes `409 cart_conflict` |
| `integration/test_cart_api.py` | 70 | Add, increase, set, delta, remove, clear; replace (keeps the line, merges lines, switches restaurant for the only line, cannot mix); every invalid replacement keeps the original; quantity bounds; the four diets; allergens (contained, undeclared, untracked fish); closed, overnight and `is_open=false` restaurants; unavailable dishes; delivery city; one restaurant; check order; exact money; delivery fee by distance; configurable fees; ₹2,000 flag; ETA; budget on the payable total; budget only raised by the profile; version +1 per change, unchanged on refusal |
| `integration/test_cart_concurrency.py` | 6 | Parallel adds all counted; parallel first adds create one cart; parallel adds cannot mix restaurants or overspend the budget; parallel retries with one key change the cart once; mixed parallel changes stay consistent |
| `integration/test_cart_state.py` | 15 (+1) | Every mutation invalidates open confirmations; a refused one does not; consumed and other users' confirmations untouched (**fixed fixture**, D-050); **a confirmation from a clock ahead is invalidated without a 500** (new, D-050); idempotent replays; key reuse refused; keys per user; refusals not remembered; expired keys run again; CORS exposes the headers; changes really stored; one active cart; version moves within one clock tick |
| `security/test_cart_security.py` | 32 | Users cannot read, change or clear each other's carts or items; each user's own rules apply; password and eval users; no owner details in responses; smuggled fields refused; prices come from the menu; malformed ids; bad and revoked tokens |
| `security/test_cart_guardrails.py` | 27 (new) | After each of 6 rule changes (dish withdrawn, restaurant stops orders, user moves city, becomes Jain, new allergy, lower budget), each of 3 ways to add more (`delta`, `quantity`, replacing the dish with itself) is refused with the right code and changes nothing; reducing still works after each; a merge cannot pass 50 per line; query parameters cannot override rules |
| `integration/test_official_intent_policies.py` | 7 (new) | On the **official** catalogue: every intent can order its cheapest safe dish at lunch; none at 03:30 IST; 21 of 40 blocked around midnight; `ENFORCE_OPENING_HOURS=false` still blocks `is_open=false`; intent 5's ten portions never fit ₹400; intent 20 has no dish with a payable total under ₹150; `D0001` only for a Bengaluru user in opening hours (D-051) |
| `integration/test_migrations.py` | 6 (+1) | Head has exactly the **16** expected tables (now listed by name, incl. `idempotency_records`) and the triggers; **the cart migration keeps confirmations and orders through downgrade and upgrade on SQLite's table rebuild, and its CHECK works again** (new) |
| `unit/test_config.py` | 25 (+6) | `.env.example` documents every setting and loads with the code defaults (**it used to fail on `LOG_FORMAT=`**); empty `LOG_FORMAT` means automatic; invalid values still refused |

## Order tests (Phase 6B)

**Fixtures.** The same `cat` catalogue and clock (13:00 IST).
`tests/order_support.py` wraps the endpoints (`preview`, `place`,
`confirm_high_value`, `track`, `history`, `cancel`, `authorize`). Facts used
everywhere: two masala dosas cost ₹298.00 (prep 12 min, travel 16 min, ETA
13:28 IST); five express thalis cost ₹2,146.00 (high value). Time moves
with `set_now(...)`, so expiry and every lifecycle step are tested at exact
moments. Concurrency tests run each call in its own thread and session,
released together by a barrier.

**Phase 6B inventory: 141 new tests** (1,295 + 141 = 1,436).

| File | Tests | Covers |
|---|---:|---|
| `unit/test_order_lifecycle.py` | 32 (new) | The five forward steps incl. `accepted`; the schedule (+1 min, +2 min, prep, ETA); strictly ordered even for 1–5 min prep; an ETA before "ready" cannot reorder steps; due transitions at every boundary, never skipping a step, each with its scheduled time; terminal statuses never move; the cancellation rule for every status; determinism |
| `integration/test_order_api.py` | 33 (new) | Preview (fields, IST expiry, only the digest stored, empty cart, every cart rule re-run, budget, request limit only tightens, optional body); placement (immutable snapshot, cart checked out, later price change invisible, item order, idempotent with a key, no second order without); history (only mine, newest first, pagination, statuses brought up to date); tracking minute by minute, each step stored once, a late first read records every step; references case-insensitive, unknown ones `404`; cancellation while placed / accepted, refused once preparing (steps still recorded), terminal orders never change, idempotent, reason validated; ₹2,000: two approvals, exact amount, `₹2,000.00` is standard and `₹2,120.00` is not, standard orders refuse a second confirmation, a cart change needs both again; budget authorization: a large quantity never raises the budget, explicit authorization allows the order and ends with it, never raises a request limit, expires, invalidates an earlier preview, revoke and clear end it, it can tighten, strict input |
| `security/test_order_security.py` | 54 (new) | Missing and 8 kinds of malformed ids (`422`); guessed ids (`404`, the real one still works); another user's confirmation looks unknown and stays usable for its owner; one order per confirmation; expiry exactly at `expires_at` (1 ms before still works); a newer preview supersedes; 4 kinds of cart change invalidate; price change (`prices_changed`, and the confirmation stays dead when the price goes back); fee-setting change; menu safety data change; dish withdrawn; restaurant stops orders; closing time between preview and place; 8 profile changes (relevant ones by their rule, irrelevant ones `profile_changed`); address change; request limit stored and re-applied; high value cannot be placed with one approval (retries and keys do not help); smuggled fields on place / preview / confirm; confirmation id never stored or logged; other users' orders invisible (track, cancel, history); every endpoint needs a valid token; no internal ids in responses; a cart version moved without invalidation is still refused; a tampered fingerprint is refused; street address copied |
| `integration/test_order_concurrency.py` | 6 (new) | 8 parallel checkouts with one confirmation → exactly 1 order and 1 consumed confirmation; 8 parallel checkouts with one key → the same order, created once; checkout racing a cart change → never an order with unpreviewed food (3 rounds); 8 parallel readers → each status stored once; parallel cancel and track agree (1 cancel wins); 8 parallel previews → exactly 1 usable confirmation |
| `integration/test_order_constraints.py` | 12 (new) | `accepted` valid for orders and events; unknown statuses still refused; one row per (order, status); budget authorization all-or-nothing, positive, expiring after the grant; a confirmation total can never exceed its request limit; the second confirmation cannot predate the preview; new columns default to NULL |
| `integration/test_migrations.py` | 9 (+3) | Migration `629ce2d60047` down and up with a placed order: rows kept, triggers kept through SQLite's table rebuilds (both directions), the old status CHECK is back after downgrade, the new UNIQUE, snapshot and delete triggers work after upgrade; downgrade **refused** (and rolled back) while `accepted` history exists; its trigger SQL inputs equal the initial migration's |
| `integration/test_official_intent_policies.py` | 8 (+1) | On the official data, intent 5 with an explicit authorization reaches the ₹2,000 second confirmation, one approval cannot place it, the second does, and the next cart is back on ₹400 |

Changed existing tests (no test deleted, no assertion weakened):
`test_cart_api.py` (the cart's `budget` object gained
`authorization_expires_at`; the `budget_exceeded` message now also names
the authorization endpoint: both asserted exactly);
`test_auth_security.py` (`{reference}` added to the URL allow-list, with
its own isolation tests); `test_db_constraints.py` (fixture takes one clock
reading, see below); `conftest.py` (order purge before deleting users).

## MCP tests (Phase 7)

**Nothing calls a tool function directly.** The `mcp_url` fixture runs the
real app in a real `uvicorn` server on a free local port. `McpUser`
(`tests/mcp_support.py`) opens a new connection with the official MCP client
for every call. `rest` sends REST calls to the same server. Hand-made
requests (`raw_post`) cover what the official client would never send. The
clock is frozen for both, through the same `get_now` override.

**Phase 7 inventory: 92 new tests** (1,436 + 92 = 1,528).

| File | Tests | Covers |
|---|---:|---|
| `integration/test_mcp_protocol.py` | 57 | Discovery and the full eight-tool journey on both protocol generations (`2026-07-28` and the `initialize` handshake); strict input and typed output schemas; consent wording; nine search filters; the profile cannot be loosened; quantity, delta, removal, clear, atomic replacement; idempotency keys; 11 refused dishes (diet, Jain, declared / undeclared / untracked allergens, budget, `is_open=false`, opening hours, unavailable, other city, unknown); closing between preview and place; the ₹2,000 second approval; 16 invalid argument sets; stateless JSON at exactly `/mcp`; the Gurugram example token |
| `security/test_mcp_security.py` | 34 | No, malformed, forged, expired, foreign and logged-out tokens on every method; token in URL or arguments; identity fields in arguments; other users' carts, orders and confirmations; a foreign session id header; 8 users at once; expired, replayed, guessed, stale confirmations; 6 simultaneous placements give one order; hostile restaurant and dish text; unknown origins; oversized and malformed bodies; no token or confirmation id in any log at DEBUG; crash hides details; restart |
| `security/test_cors.py` | 6 (+1) | Preflight of a browser MCP client |

Against a running server: `python scripts\mcp_smoke.py [url]`.

## Agent tests (Phase 8)

**Only the AI model is replaced.** `ScriptedLlm` (`tests/agent_support.py`) plays
the model's side, including a hijacked model, which a real one cannot be told
to be. HTTP, SSE, the MCP client and server, services and database are real.
So these tests prove what the code guarantees, **not** how well the model
understands people. That is what the live check is for.

**Phase 8 inventory: 170 new tests** (1,528 + 170 = 1,698).

| File | Tests | Covers |
|---|---:|---|
| `unit/test_agent_understanding.py`, `test_agent_checkout.py` | 59 | What is a yes, no or neither in three languages; limits read, kept, loosened only by the user; state machine; vault; tool schemas |
| `unit/test_agent_llm.py` | 16 | The Groq adapter over a fake network: request, streaming, split tool calls, reasoning removed, rate limits waited out, errors, key never leaked |
| `integration/test_agent_conversation.py` | 46 | Wish to tracked order; "make it two", swap, remove, show; one question; limits across turns; languages; failed, invalid and endless tool calls; timeouts; events; saved history |
| `security/test_agent_security.py` | 49 | Hidden tools; "yes" from model or menu; unclear replies; changed cart, profile, address; expiry; ₹2,000; double clicks; lost reply; injection; isolation; leaks to browser, model, database and log |

**Live check with the real model** (needs `GROQ_API_KEY` and a running
server): `python scripts\agent_chat.py --check`.

## Web page tests (Phase 9)

Two kinds, because they answer different questions.

**Vitest (`frontend/tests`): does each page react correctly?** The pages are
real; the backend is a pretend one (`fakeBackend` in `tests/helpers.ts`). Each
test states what the server answers, including things that are hard to cause
for real: a lost answer, an expired preview, a stream that breaks. A request
that a test did not expect makes it fail.

| File | Covers |
|---|---|
| `tests/pages/accounts.test.tsx` | Sign-up, log in, log out, ended sessions, server messages at the right field, profile, address |
| `tests/pages/discovery.test.tsx` | Search, filters in the address, pages, empty states, menus, hidden dishes with reasons, restaurant text shown as text |
| `tests/pages/cart.test.tsx` | Amounts, double clicks, a lost answer, replace, remove, over budget, another restaurant, other refusals |
| `tests/pages/orders.test.tsx` | One press for one order, the second approval, expired or changed previews, lost answers, timeline, cancelling, history |
| `tests/pages/genie.test.tsx` | Suggestions, growing replies, tool traces without secrets, choices, the order card, outdated previews, earlier chats |
| `tests/genie/*.test.ts` | The chat without a page: every event, broken streams, never sending twice |
| `tests/api/*.test.ts`, `tests/utils/*.test.ts` | Requests and errors, the login store, the stream reader, filters, budget, words |

**Playwright (`frontend/e2e`): does it all work together?** The production
build in a real browser, desktop (1360 px) and phone (Pixel 7) size, with the
**real backend**, database, `/mcp` and agent loop.

| File | Covers |
|---|---|
| `e2e/accounts.spec.ts` | Registration, profile, address; log in and out; a token that ended elsewhere |
| `e2e/discovery.spec.ts` | Search and filters compared with the API, a menu, night time, visitors |
| `e2e/ordering.spec.ts` | Menu to delivered order, budget, two approvals above ₹2,000, an expired preview, cancelling |
| `e2e/genie.spec.ts` | A whole conversation, tool traces, approvals, a lost connection, saved chats, strangers |
| `e2e/layout.spec.ts` | Every page fits the screen (also a tablet) and passes the automatic accessibility checks in both themes; no key in the published files |

Any error in the browser console fails the test. What these tests replace, and
what they therefore do **not** prove, is in D-065: a rule-based stand-in plays
the AI model.

```powershell
cd frontend
npx playwright install chromium     # once
npm run test:e2e                    # starts and stops its own servers
npm run test:e2e -- --project=phone # one screen size
npx playwright show-trace <path>    # what happened in a failed test
```

They use the ports 8020 and 4173, a temporary database and no API key. The
dataset must have been prepared (see [`docs/DATASET.md`](DATASET.md)). Your
own servers on 8000 and 5173 can keep running.

**Phase 9 inventory:** 116 Vitest tests (14 before) and 18 Playwright tests,
run at two sizes. Backend: 11 new tests (1,698 + 11 = 1,709): six for people
who save at the same moment (`test_parallel_writes.py`), three for the message
when the AI quota is used up, two for guessed restaurant ids.

### Finding clock-dependent bugs: the strictly-increasing clock

Windows' clock (as CPython 3.12 reads it) moves in steps of about 15 ms,
so two consecutive readings are usually equal. Linux (CI, production) has
microseconds, so they differ. Code that compares a value read *before* a
row was flushed with a `created_at` default read *at* flush time can pass
on Windows and fail on Linux (D-050). To reproduce that on Windows, run the
suite with a small pytest plugin (kept outside the repository) that makes
`app.utils.time`'s clock strictly increasing without drifting from real
time:

```python
# advancing_clock.py — run with: PYTHONPATH=<folder> pytest -p advancing_clock
import datetime as _dt, threading
import app.utils.time as app_time
_lock, _last = threading.Lock(), [None]
class _AdvancingDatetime(_dt.datetime):
    @classmethod
    def now(cls, tz=None):
        with _lock:
            value = _dt.datetime.now(_dt.UTC)
            if _last[0] is not None and value <= _last[0]:
                value = _last[0] + _dt.timedelta(microseconds=1)
            _last[0] = value
        return value.astimezone(tz) if tz is not None else value.replace(tzinfo=None)
app_time.datetime = _AdvancingDatetime
```

Before the Phase 6A fixes this reproduced the CI failure exactly
(`ck_order_confirmations_consumed_after_creation`); now the whole suite
passes under it on SQLite and PostgreSQL. (A first version that added 1 µs
per call drifted ahead of PyJWT's clock and caused false token failures,
hence the "never ahead of real time" rule.)

**Phase 6B: it caught a new instance.** The new CHECK
`high_value_confirmed_at >= created_at` made the Phase 3 test
`test_db_constraints.py::test_high_value_confirmed_stage_needs_a_timestamp`
fail under this clock (on SQLite and PostgreSQL): its fixture read
`utc_now()` for `high_value_confirmed_at` before the row existed, and
`created_at` defaulted a moment later. On Windows both readings are
usually equal; on Linux CI it would have failed. The fixture now takes one
reading for every timestamp of the row (D-050); the CHECK is unchanged.
Run this plugin whenever a new CHECK compares timestamps.

## Phase 1 test inventory

**Backend: 67 tests**

| File | Covers |
|---|---|
| `unit/test_config.py` | Dev defaults; CORS parsing and validation; JWT algorithm allow-list; `/mcp` path rule; TTL bounds; DB URL normalisation; password masking |
| `unit/test_db.py` | `UTCDateTime` round trip and naive-datetime rejection; SQLite foreign keys, WAL, real transactions; session dependency |
| `unit/test_logging.py` | JSON log lines with request id and extra fields; newline escaping in text logs |
| `unit/test_time.py` | `utc_now()` is aware UTC; UTC→IST conversion; naive input rejected |
| `integration/test_health.py` | `/health` 200; `/ready` 200; `/ready` 503 when DB unreachable while `/health` stays 200; request id header; OpenAPI lists both |
| `integration/test_errors.py` | 404 / 405 / 422 / custom `AppError` all use the shared error shape |
| `integration/test_migrations.py` | `alembic upgrade head` → `check` (models match migrations) → `downgrade base` → `upgrade head` |
| `security/test_production_config.py` | Production rejects: dev JWT secret, short secret, SQLite, default DB passwords, missing Groq config, `http://` public URLs, wildcard CORS, frontend origin missing from CORS. Validation errors never print secrets |
| `security/test_cors.py` | Allowed origin gets CORS headers; unknown origin gets none; evil preflight rejected (400); credentialed CORS off |
| `security/test_error_leakage.py` | 500s hide exception text, file paths and tracebacks; 422s don't echo submitted values |
| `security/test_request_id.py` | Safe client request ids echoed; unsafe ones (too long, markup, spaces, `;`) replaced |

**Frontend: 14 tests**

| File | Covers |
|---|---|
| `tests/api/client.test.ts` | JSON success; bearer token and body sent; backend error → `ApiError` with code and request id; accepted 503; network error; timeout; non-JSON error |
| `tests/utils/format.test.ts` | INR with Indian digit grouping (₹1,50,000); UTC → IST time |
| `tests/pages/HomePage.test.tsx` | Headline and "Backend ready"; ₹2,000 notice; "Database unavailable" on 503; "Backend offline" then recovery via **Check again**; 404 page with link home |

## Results log

| Phase | Date | Command | Passed | Failed | Notes |
|---|---|---|---|---|---|
| 9 | 2026-12-23 | Full backend suite, SQLite, `REQUIRE_DATASET=1`, in 9 parts, final | 1,709 | 0 | 0 skipped |
| 9 | 2026-12-23 | Full backend suite, PostgreSQL 16.9 (throwaway cluster), in 9 parts, final | 1,709 | 0 | 0 skipped |
| 9 | 2026-12-23 | `npm test` (Vitest), final | 116 | 0 | 14 files |
| 9 | 2026-12-23 | `npm run test:e2e -- --project=desktop`, final | 18 | 0 | Production build, real backend, rule-based model (D-065) |
| 9 | 2026-12-23 | `npm run test:e2e -- --project=phone`, final | 16 | 0 | 2 skipped on purpose: they do not depend on the phone |
| 9 | 2026-12-23 | Chat in the browser again after the last agent change (D-067), both sizes | 8 | 0 | |
| 9 | 2026-12-23 | Frontend half of `scripts\check.ps1`, Windows PowerShell 5.1 | 116 + 34 | 0 | Its backend half did not change; the same tests ran in parts |
| 9 | 2026-12-23 | `test_parallel_writes.py` before the fix (SQLite) | — | yes | `500` "database is locked" and `409` on a first look at the cart; fixed (D-066) |
| 9 | 2026-12-23 | Accessibility checks (axe) while writing the pages | — | yes | Links shown only by colour, pale greys, missing headings; all fixed, now part of the browser tests |
| 9 | 2026-12-23 | Temporary script: every visible button and link, desktop and phone | about 560 clicks | 1 | "Search" with an empty box did nothing; fixed, with a test |
| 9 | 2026-12-23 | Real model (Groq, `qwen/qwen3.8-27b`) through the page, two conversations | 2 | 0 | One simulated order placed. Replies 5 to 84 s |
| 9 | 2026-12-23 | Real model, two more requests | — | — | **Both cut short by Groq's quota.** The first had put the dish into the cart; the second opened a menu with a guessed id, which led to D-067 |
| 8 | 2026-12-23 | After the switch to Groq: full suite, SQLite and PostgreSQL 16.9, 9 parts each, final | 1,698 on each | 0 | 0 skipped |
| 8 | 2026-12-23 | Real model (Groq, `qwen/qwen3.8-27b`): `agent_chat.py --check` before the last fixes | 10 checks | 1 | It invented an order status; fixed and seen working in a shorter live conversation |
| 8 | 2026-12-23 | First run of the new agent tests | 154 | 4 | 2: a refused hidden tool showed up in the trace (code fixed); 2: mistakes in the tests |
| 8 | 2026-12-23 | Full suite, SQLite, `REQUIRE_DATASET=1`, in 8 parallel parts | 1,685 | 0 | 0 skipped |
| 8 | 2026-12-23 | Full suite, PostgreSQL 16.9 (throwaway cluster), in 9 parts | 1,685 | 0 | 0 skipped |
| 8 | 2026-12-23 | Agent tests again after a last change (TLS context loaded once), SQLite and PostgreSQL | 92 on each | 0 | |
| 8 | 2026-12-23 | Migration `a41c0f6b72de` up, `check`, down, up, `check` on both databases | all | 0 | |
| 8 | 2026-12-23 | Live server without a key: 503, SSE of the confirmation endpoint, `agent_chat.py` exit code 2 | all | 0 | |
| 8 | 2026-12-23 | **Real Gemini** (`agent_chat.py --check`) | — | — | **Never run**: Google refused the free tier (`403`); replaced by Groq |
| 7 | 2026-12-23 | Baseline: full suite (SQLite, `REQUIRE_DATASET=1`), before any change | 1,436 | 0 | |
| 7 | 2026-12-23 | First run of the new MCP tests | 90 | 2 | Both were mistakes in the tests (a wrong column name; a header the HTTP client itself refuses to send) |
| 7 | 2026-12-23 | Full suite, SQLite, `REQUIRE_DATASET=1`, in 7 parallel parts, final | 1,528 | 0 | 0 skipped |
| 7 | 2026-12-23 | Full suite, PostgreSQL 16.9 (throwaway cluster, one database per part), final | 1,528 | 0 | 0 skipped |
| 7 | 2026-12-23 | `scripts/mcp_smoke.py` against live `uvicorn` with the official dataset, 12:27 IST | 14 checks | 0 | Protocol 2026-07-28 |
| 7 | 2026-12-23 | MCP Inspector 2.13.0 (`--cli`): `tools/list`, `get_menu` R001 and R007, `add_to_cart` D0001, `search_restaurants` from PowerShell | all | 0 | D0001 works for a Bengaluru user and is `outside_delivery_city` for the Gurugram example (D-051 E). R007's injected text is not returned |
| 7 | 2026-12-23 | `ruff check .` + `ruff format --check .` | — | — | Clean, 166 files |
| 7 | 2026-12-23 | Frontend checks | — | — | **Not re-run**: no frontend change |
| 0 | 2026-12-22 | — | — | — | No code, no tests |
| 1 | 2026-12-22 | `pytest --cov` (SQLite, Python 3.12.13, Windows 11) | 67 | 0 | Line coverage 95% |
| 1 | 2026-12-22 | `npm test` (Vitest 5.1.2, Node 24.16.0) | 14 | 0 | |
| 1 | 2026-12-22 | `scripts\check.ps1` (ruff, eslint, prettier, tsc, vite build) | all | 0 | Ran on Windows PowerShell 5.1 |
| 1 | 2026-12-22 | Backend suite on PostgreSQL | — | — | **Not run locally** (no Docker). CI runs it |
| 1 | 2026-12-22 | Docker image builds | — | — | **Not run locally** (no Docker). CI runs them |
| 2 | 2026-12-22 | `pytest --cov` (SQLite, official dataset present, Python 3.12.13, Windows 11) | 314 | 0 | 67 old + 247 new; line coverage 97% |
| 2 | 2026-12-22 | `test_official_dataset.py` with the dataset hidden | 0 | 0 | 19 skipped with reason; with `REQUIRE_DATASET=1` collection fails, as intended |
| 2 | 2026-12-22 | `validate_dataset.py` | — | — | 0 errors, 3 warnings, 6 infos; exit 0 |
| 2 | 2026-12-22 | `prepare_dataset.py` twice | — | — | Byte-identical output both times |
| 2 | 2026-12-22 | Backend suite on PostgreSQL | — | — | **Not run locally** (no Docker). CI runs it, with the dataset |
| 3 | 2026-12-22 | Phase 2 suite on PostgreSQL 16.2 (local `pgserver`), before any Phase 3 change | 314 | 0 | First ever PostgreSQL run of the suite |
| 3 | 2026-12-22 | `scripts\check.ps1` (ruff, dataset validate, pytest on SQLite, eslint, prettier, tsc, vitest, vite build) | 448 + 14 | 0 | 314 old + 134 new backend tests; 14 frontend |
| 3 | 2026-12-22 | `pytest --cov` (SQLite, official dataset present) | 448 | 0 | Line coverage 98% |
| 3 | 2026-12-22 | `pytest` on PostgreSQL 16.2 with `REQUIRE_DATASET=1` | 448 | 0 | Same suite, other database |
| 3 | 2026-12-22 | Official-data tests with the dataset hidden | 0 | 0 | 21 skipped with reason; with `REQUIRE_DATASET=1` collection fails, as intended |
| 3 | 2026-12-22 | `alembic upgrade head` → `check` → `downgrade base` → `upgrade head`, SQLite and PostgreSQL 16.2 | — | — | All OK; 15 tables, 75 CHECKs, 22 FKs, 6 triggers on both |
| 3 | 2026-12-22 | `seed_database.py` twice on dev SQLite, scratch SQLite and PostgreSQL 16.2 | — | — | 1st: 120 + 3,000 inserted, 3,133 allergen rows; 2nd: 0 inserted, 0 updated |
| 4 | 2026-12-22 | Phase 3 suite after the Phase 4 code, before new tests (SQLite) | 448 | 0 | No regressions |
| 4 | 2026-12-22 | `pytest --cov` (SQLite, official dataset present) | 719 | 0 | Line coverage 98%; 14 more tests were added afterwards for uncovered paths |
| 4 | 2026-12-22 | `scripts\check.ps1` (ruff, dataset validate, pytest on SQLite, eslint, prettier, tsc, vitest, vite build) | 733 + 14 | 0 | 448 old + 285 new backend tests; 14 frontend |
| 4 | 2026-12-22 | `pytest` on PostgreSQL 16.2 with `REQUIRE_DATASET=1` (run twice, the second after the last code change) | 733 | 0 | Same suite, other database |
| 4 | 2026-12-22 | Migration test with the D-035 fix switched off | 0 | 1 | Expected failure: `(0, 0, 0)` rows left instead of `(1, 1, 1)`. Fix restored, test passes |
| 4 | 2026-12-22 | `alembic upgrade head` + `check` on dev SQLite (backed up first) and PostgreSQL 16.2 | — | — | OK; dev catalogue intact (120 / 3,000 / 3,133) |
| 4 | 2026-12-22 | Live `uvicorn` + curl: eval token, profile, invalid city/budget, register, duplicate, login, `/me`, `PATCH`, logout, reuse of the old token | — | — | All as documented; smoke-test users deleted afterwards |
| 5 | 2026-12-22 | `scripts\check.ps1` (ruff, dataset validate, pytest on SQLite, eslint, prettier, tsc, vitest, vite build), first full run | 1,025 + 14 | 1 | The Phase 4 "no id in URLs" guard rejected the catalogue ids; narrowed to an explicit public allow-list |
| 5 | 2026-12-22 | `pytest` on PostgreSQL 16.2 with `REQUIRE_DATASET=1` (before the search-word fix) | 1,040 | 0 | 0 skipped |
| 5 | 2026-12-22 | `scripts\check.ps1`, final | 1,041 + 14 | 0 | 733 old + 308 new backend tests; 14 frontend |
| 5 | 2026-12-22 | `pytest` on PostgreSQL 16.2 with `REQUIRE_DATASET=1`, final | 1,041 | 0 | 0 skipped |
| 5 | 2026-12-22 | `pytest --cov` (SQLite, official dataset present) | 1,041 | 0 | Line coverage 98%; `catalog_service` 99%; ETA, hours and filter modules 100% |
| 5 | 2026-12-22 | `alembic current` + `check` on dev SQLite | — | — | At `82750b543ae4` (head); no new operations (Phase 5 changes no schema) |
| 5 | 2026-12-22 | Live `uvicorn` + curl and the documented PowerShell examples | — | — | All as documented; the smoke-test eval user was deleted afterwards |
| 6A | 2026-12-23 | Baseline: `pytest` (SQLite, dataset absent), before any change | 1,224 | 1 | 28 skipped. `test_migrations.py::test_head_creates_every_model_table_and_the_triggers` expected 15 tables, found 16 |
| 6A | 2026-12-23 | Baseline with the dataset, `REQUIRE_DATASET=1` | 1,252 | 1 | The same migration test. The cart-state test passed by luck (coarse Windows clock) |
| 6A | 2026-12-23 | Baseline under the strictly-increasing clock plugin | 1,251 | 2 | Reproduced `test_cart_state.py::test_consumed_and_other_users_confirmations_are_untouched`: `CHECK constraint failed: ck_order_confirmations_consumed_after_creation` |
| 6A | 2026-12-23 | Probe: cart change after a confirmation stamped 2 s ahead | — | — | `500 internal_error` (`ck_order_confirmations_invalidated_after_creation`). Fixed (D-050); the regression test fails with the fix switched off and passes with it |
| 6A | 2026-12-23 | Probe: `Settings` loaded from `.env.example` | — | — | `ValidationError: log_format`: the README's "copy .env.example to .env" made the backend refuse to start. Fixed |
| 6A | 2026-12-23 | `pytest --cov` (SQLite, Python 3.12.7, `REQUIRE_DATASET=1`), final | 1,295 | 0 | 0 skipped (1,253 old + 42 new). Line coverage 98%; `cart_service` 98%, pricing and idempotency 100% |
| 6A | 2026-12-23 | `pytest` on PostgreSQL 16.9 (local throwaway cluster) with `REQUIRE_DATASET=1`, final | 1,295 | 0 | 0 skipped |
| 6A | 2026-12-23 | Full suite under the strictly-increasing clock, SQLite and PostgreSQL 16.9, final | 1,295 | 0 | On both databases |
| 6A | 2026-12-23 | `ruff check .` + `ruff format --check .` | — | — | All checks passed; 146 files formatted |
| 6A | 2026-12-23 | `alembic upgrade head` → `check` → `downgrade base` → `upgrade head` → seed twice, scratch SQLite and PostgreSQL 16.9 | — | — | OK at head `c4d7d33d632a`; no new operations; 2nd seed "nothing changed" |
| 6A | 2026-12-23 | Official-data tests with the dataset hidden | 0 | 0 | New file: 7 skipped; with `REQUIRE_DATASET=1` collection fails, as intended |
| 6A | 2026-12-23 | Live `uvicorn` (scratch database, port 8001) + the documented cart PowerShell examples | — | — | All as documented. At 02:00 IST every add was `409 restaurant_closed` (D-051 A); verified with `ENFORCE_OPENING_HOURS=false` for that process |
| 6A | 2026-12-23 | Frontend checks | — | — | **Not re-run**: no frontend change in Phase 6A |
| 6B | 2026-12-23 | `pytest --cov` (SQLite, `REQUIRE_DATASET=1`) after the main order code | 1,430 | 0 | Coverage 98%, `order_service` 97%; tests added afterwards for the uncovered refusal paths |
| 6B | 2026-12-23 | `pytest` on PostgreSQL 16.9 (local throwaway cluster), `REQUIRE_DATASET=1` | 1,434 | 0 | First PostgreSQL run of the order code |
| 6B | 2026-12-23 | Full suite under the strictly-increasing clock, SQLite and PostgreSQL 16.9 | 1,433 | 1 | On both: `test_db_constraints.py::test_high_value_confirmed_stage_needs_a_timestamp` broke the new CHECK `ck_order_confirmations_high_value_confirmed_after_creation` (fixture read the clock before the row existed). Fixture fixed (D-050), CHECK unchanged; 77/77 constraint tests then passed under the clock on both |
| 6B | 2026-12-23 | Migration schema diff, Phase 6A head → `629ce2d60047` → back, scratch SQLite and PostgreSQL 16.9 | — | — | On both: 6 triggers identical, 23 foreign keys identical, CHECKs 81 → 86 (+5, 2 status CHECKs replaced), +1 UNIQUE; the downgrade restores the Phase 6A schema exactly |
| 6B | 2026-12-23 | Upgrade of a seeded Phase 6A database to `629ce2d60047` + `alembic check` | — | — | OK; catalogue kept (120 / 3,000 / 3,133), 6 triggers, no new operations |
| 6B | 2026-12-23 | `pytest --cov` (SQLite, Python 3.12.7, `REQUIRE_DATASET=1`), final | 1,436 | 0 | 0 skipped (1,295 old + 141 new). Line coverage 98%; `order_service` 98%, `cart_service` 98% |
| 6B | 2026-12-23 | `pytest` on PostgreSQL 16.9 with `REQUIRE_DATASET=1`, final | 1,436 | 0 | 0 skipped |
| 6B | 2026-12-23 | Full suite under the strictly-increasing clock, SQLite, final | 1,436 | 0 | |
| 6B | 2026-12-23 | Full suite under the strictly-increasing clock, PostgreSQL 16.9, final | 1,436 | 0 | |
| 6B | 2026-12-23 | `ruff check .` + `ruff format --check .` | — | — | All checks passed; 157 files formatted |
| 6B | 2026-12-23 | Official-data tests with the dataset hidden (4 files) | 0 | 0 | 36 skipped; with `REQUIRE_DATASET=1` all 4 files fail at collection, as intended |
| 6B | 2026-12-23 | `alembic upgrade head` → `check` → `downgrade base` → `upgrade head` → seed twice, scratch SQLite and PostgreSQL 16.9 | — | — | OK at head `629ce2d60047` (4 migrations each way); no new operations; 1st seed 120 + 3,000 inserted, 3,133 allergen rows; 2nd "nothing changed" |
| 6B | 2026-12-23 | Live `uvicorn` (scratch database, port 8001) + the documented order PowerShell examples | — | — | All as documented (values in `API_CONTRACT.md`): preview, place, idempotent replay, reuse refused, timeline, history, cancel; high value: `budget_exceeded` without authorization, then `high_value_pending`, one approval refused, second approval, order placed. It was 03:00 IST, so that process ran with `ENFORCE_OPENING_HOURS=false`. No 500s and no confirmation id in the server log |
| 6B | 2026-12-23 | Frontend checks | — | — | **Not re-run**: no frontend change in Phase 6B |
