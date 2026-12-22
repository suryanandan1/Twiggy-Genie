# Testing

> Results below are only ever copied from real test runs (rules 11 and 20).

## Strategy

| Level | Tool | What it covers | Status |
|---|---|---|---|
| Unit | Pytest | Pure functions, settings validation, DB helpers, dataset pipeline, safety vocabulary, money, tokens, password hashing, rate limiter, request schemas, ETA, opening hours, dish filter | ✅ Phases 1–5 |
| Integration | Pytest + real database / official dataset | REST routes, lifespan, migrations, official dataset checks, database constraints and relationships, seed, accounts/profile/eval API, catalogue API, official-catalogue oracle | ✅ Phases 1–5 |
| Security | Pytest | Attacks and misconfiguration, ZIP attacks, prompt injection, order tampering, forged/expired/revoked tokens, cross-user access, secrets in logs, catalogue text and filter bypass | ✅ Phases 1–5 |
| MCP | Pytest + official MCP client | `/mcp` over Streamable HTTP with bearer tokens | MCP phase |
| Frontend unit/component | Vitest + Testing Library + jsdom | API client, formatters, pages | ✅ Phase 1 |
| End to end | Playwright | Real browser flows against a running stack | Frontend phase |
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
| `security/test_production_config.py` | Production rejects: dev JWT secret, short secret, SQLite, default DB passwords, missing Gemini config, `http://` public URLs, wildcard CORS, frontend origin missing from CORS. Validation errors never print secrets |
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
