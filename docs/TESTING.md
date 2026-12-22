# Testing

> Results below are only ever copied from real test runs (rules 11 and 20).

## Strategy

| Level | Tool | What it covers | Status |
|---|---|---|---|
| Unit | Pytest | Pure functions, settings validation, DB helpers, dataset pipeline, safety vocabulary, money | ✅ Phases 1–3 |
| Integration | Pytest + real database / official dataset | REST routes, lifespan, migrations, official dataset checks, database constraints and relationships, seed | ✅ Phases 1–3 |
| Security | Pytest | Attacks and misconfiguration, ZIP attacks, prompt injection, order tampering (see below) | ✅ Phases 1–3 |
| MCP | Pytest + official MCP client | `/mcp` over Streamable HTTP with bearer tokens | Phase 6 |
| Frontend unit/component | Vitest + Testing Library + jsdom | API client, formatters, pages | ✅ Phase 1 |
| End to end | Playwright | Real browser flows against a running stack | Phase 8 |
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
own throwaway SQLite file. Any SQLAlchemy warning fails the run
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
