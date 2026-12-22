# Progress

Status key: ⬜ not started · 🟨 in progress · ✅ done and tested · ⛔ blocked

**Current phase: Phase 5 complete (2026-12-22). Waiting for approval to start Phase 6.**

## Phase plan

| # | Phase | Covers | Status |
|---|---|---|---|
| 0 | Project setup: instructions and documentation skeleton | — | ✅ |
| 1 | Foundation: monorepo, FastAPI app, settings, logging, errors, CORS, DB sessions, Alembic, health/ready, React app, lint, tests, Docker, CI | groundwork | ✅ |
| 2 | Dataset: safe fetch, validation, canonical normalisation, manifest, safety vocabulary | M2, M5, M6 groundwork | ✅ |
| 3 | Database: all 15 tables, constraints, immutability triggers, migration, idempotent catalogue seed | M1–M5 groundwork | ✅ |
| 4 | Accounts: signup, login, logout, JWT tokens, profile, address, diet, allergens, default budget, per-user isolation, rate limits, `POST /api/eval/token` | M1, M3 (eval token), M5 | ✅ |
| 5 | Catalogue: restaurant and dish search, filters, menus, distance-based ETA, opening hours (Asia/Kolkata), profile-safe search | M2, M5 | ✅ |
| 6 | Cart and orders: cart, closed-restaurant rule, order lifecycle, allergen/diet/budget guards at order time | M2, M5 | ⬜ (cart ETA and closed guard ready) |
| 7 | MCP server at `/mcp`: eight tools, bearer auth (the Phase 4 tokens), confirmation IDs, ₹2,000 extra confirmation | M3, M5 | ⬜ |
| 8 | Gemini agent: manual tool calling through the MCP tools, multi-turn editing, clarifying questions, SSE streaming, tool traces, prompt-injection tests | M4, M5 | ⬜ needs Gemini API key |
| 9 | Frontend features: auth, profile, browse, cart, chat agent, live order tracking, Playwright | M1–M4 UI | ⬜ |
| 10 | Evaluation script over the official sample intents | M6 | ⬜ (intents ready) |
| 11 | Good-to-have and bonus features, time permitting | extras | ⬜ |
| 12 | Deployment (only with explicit approval), final docs | delivery | ⬜ |

On 2026-12-22 the user made Phase 2 the dataset phase (D-019) and then
Phase 3 the database phase (D-020), so accounts and every later phase moved
down by one each time. The Phase 4 request then moved `POST /api/eval/token`
from Phase 6 into Phase 4 (D-030). Forward references in the docs were updated; text
written into `manifest.json` now names phases instead of numbering them.
The Phase 5 request covered discovery, menus and ETA only, so carts and
orders became Phase 6 and every later phase moved down by one (D-037,
**proposed**: confirm or change the numbering when you request the next
phase).

---

## Phase 5: Catalogue search, menus, ETA and opening hours (2026-12-22)

### Done

- **Endpoints** (`docs/API_CONTRACT.md`, with curl and PowerShell
  examples): `GET /api/cities`, `/api/cuisines`, `/api/restaurants`,
  `/api/restaurants/{id}`, `/api/restaurants/{id}/menu`, `/api/dishes`,
  `/api/dishes/{id}`.
- **Login optional:** anonymous works. A valid token applies the profile;
  an invalid token is `401`, never anonymous.
- **Filters:**
  - name (`q`), cuisine, city;
  - diet, Jain suitability, exact veg type;
  - max price, min dish rating and min restaurant rating;
  - spice range, excluded allergens, max ETA;
  - restaurant availability (`include_closed`), dish availability
    (`include_unavailable`);
  - sorting and stable pagination (`next_offset`).
  
  Every filter applies to **the same dish** (D-038).
- **Profile + request (D-041):** the request can only make the rules
  stricter:
  - diet: the strictest;
  - allergens: the union; untracked ones block everything (P12);
  - price: the lower of the request and the budget;
  - city and delivery location: from the profile.
  
  Loosening attempts are reported in `notes`; `applied_filters` shows every
  rule's source.
- **ETA engine (D-039, `app/domain/eta.py`):**
  - Haversine distance;
  - travel at `DELIVERY_SPEED_KMH` (20 km/h straight-line), rounded up to
    whole minutes;
  - dish ETA = `prep_minutes` + travel;
  - cart ETA = slowest line, with portions of one dish cooked in batches of
    `ETA_PORTIONS_PER_BATCH` (4).
  
  Coordinates are validated: range, NaN, ∞, booleans.
- **Opening hours (D-040, `app/domain/opening_hours.py`):**
  - Asia/Kolkata, via IANA data (`tzdata==2026.6` pinned);
  - overnight 18:00–02:00 handled;
  - `closes_at` / `opens_next_at` returned;
  - `is_open=false` always closed;
  - `ENFORCE_OPENING_HOURS` (default `true`).
- **Untrusted text (D-042):** the raw description is never returned; only
  `listing_text {description: safe_description, trust:
  "untrusted_restaurant_text", suspicious_content_removed}`.
- **Direct lookups work across cities** (`get_menu("R001")` for anyone),
  marked `in_your_city: false` with no ETA.
- **Built for the next phase and tested now:** `cart_eta_minutes`;
  `catalog_service.ensure_accepting_orders` (`409 restaurant_closed`).
- **Fixed while testing:**
  - search text and cuisine accepted control characters (NUL, RTL
    override): now refused;
  - query prices accepted `1e3`: now plain decimals only;
  - **dish search matched restaurant names**, so "dosa" returned Rasmalai
    from "Dosa Junction 7" (Desserts). Now dish search uses the dish name
    and cuisine; restaurant names count only in restaurant search. The
    regression test is in `test_catalog_api.py`.
- **No schema change.** New settings `DELIVERY_SPEED_KMH`,
  `ETA_PORTIONS_PER_BATCH`, `ENFORCE_OPENING_HOURS` (in `.env.example`).
- **Docs:**
  - `API_CONTRACT.md` (catalogue, ETA model, opening hours, errors);
  - `ARCHITECTURE.md` 2f plus security model;
  - `DECISIONS.md` D-037 to D-042 (D-017 superseded);
  - `WALKTHROUGH.md`, `TESTING.md`, `DATASET.md`, `README.md`.

### Verified (actually run)

| Check | Result |
|---|---|
| `scripts\check.ps1` (SQLite), final | **1,041 backend passed, 0 failed** (733 old + 308 new); 14 frontend passed; all clean |
| Backend tests on **PostgreSQL 16.2** (local), `REQUIRE_DATASET=1`, final | **1,041 passed, 0 failed, 0 skipped** |
| `pytest --cov` | 98% overall; `catalog_service` 99%; ETA, hours and filter modules 100% |
| Official catalogue vs an independent oracle, all 40 intent profiles | Identical result sets |
| Intent 1 (Bengaluru, veg, no peanut, ≤ ₹300, ≤ 30 min, spice ≥ 3) | 6 dishes at 13:30 IST; 0 at 23:30 IST |
| Late night (23:30 IST) | Exactly the 12 overnight restaurants accept orders |
| `alembic check` on dev SQLite | No new operations (head `82750b543ae4`) |
| Live server: curl and the documented PowerShell examples | All work; smoke-test eval user deleted (dev DB: 0 users, 120 / 3,000) |

### Not verified

- **PostgreSQL 17** (CI/production): only 16.2 locally. CI has never run.
- **The frontend** has no catalogue screens yet (frontend phase).
- **MCP tools** do not exist yet. `search_restaurants` and `get_menu` will
  call these services.

### Known limitations

- ETA is a simulation: straight line, constant speed, no traffic, weather,
  road network or kitchen queue (documented).
- **With `ENFORCE_OPENING_HOURS=true`, night-time evaluation runs see few
  restaurants** (none in Bengaluru, Delhi or Pune between 23:00 and 10:00).
  The deployed value must be decided (D-040).
- Search loads a city's dishes (500) into Python per request. That is fine
  for this catalogue; a much larger one would need SQL-side filtering
  (D-038).
- Search words are prefix matches, without spelling correction ("biriyani"
  does not find "Biryani"). The agent can retry with other words.

---

## Phase 4: Accounts, profile and evaluation tokens (2026-12-22)

### Done

- **Endpoints** (all documented with curl and PowerShell examples in
  `docs/API_CONTRACT.md`):
  - `POST /api/auth/register` (201), `POST /api/auth/login`,
    `GET /api/auth/me`, `POST /api/auth/logout` (204);
  - `GET` / `PATCH /api/profile`;
  - `POST /api/eval/token` (200, exactly `{"token": ...}`).
- **Passwords:** Argon2id (argon2-cffi, RFC 9106 low-memory profile).
  - Never stored, logged or returned.
  - Common and trivial passwords, and passwords containing the email, are
    refused.
  - Old hashes are upgraded at login.
- **Tokens (D-031):** HS256 JWTs with `iss`, `aud`, `sub`, `iat`, `nbf`,
  `exp`, `jti`, `ver`, `acct` and `use`, and no personal data.
  - Verification allows exactly one algorithm and requires every claim.
  - The database then checks that the user exists and is active, and that
    `token_version` and the account type match.
  - Logout bumps `token_version`, revoking every token of the user.
  - No refresh tokens (reasons in D-031).
- **Isolation:** every protected route uses `CurrentUser`. No `/api` route
  takes a user id, and every body refuses unknown fields (`user_id`,
  `email`, `account_type`...). Services receive the authenticated `User`.
- **Profile:**
  - four diets plus synonyms; vegan refused;
  - allergens normalised conservatively; unknown words refused; fish,
    sesame and similar stored as `untracked_allergens` (D-034);
  - city checked against the dataset vocabulary **and** the restaurants
    actually in the database;
  - budget in rupees, stored in paise;
  - one default address within 40 km, or the city reference point (P05).
    A city change with a hand-entered address elsewhere is refused (D-036).
- **Eval endpoint (D-033):**
  - fresh `eval` user per request: no email, no password, no privileges
    (there is no admin role);
  - the profile is applied by the same code as `PATCH /api/profile`;
  - the address is the city's reference point (Gurugram → Delhi, D-016 now
    accepted);
  - `budget: null` and missing `allergens` accepted; unknown fields refused;
  - 24 h token; no cart created.
- **Abuse protection (D-032):** in-memory sliding-window limits.
  - login: 20/min per IP, and 5 failures per (IP, email) per 15 min;
  - registration: 20/h per IP;
  - eval tokens: 120/min per IP;
  - over the limit: 429 with `Retry-After` (exposed to the browser through
    CORS);
  - every limit is configurable.
- **Logging:** user ids only. No emails, passwords, tokens or addresses
  (tested on captured log output).
- **Migration `82750b543ae4`:** `users.token_version` and
  `user_profiles.untracked_allergens`, both with server defaults.
- **Bug found and fixed (D-035):** on SQLite, the downgrade deleted every
  profile, allergen and address through a batch-mode `DROP TABLE` cascade.
  `alembic/env.py` now migrates SQLite with foreign keys off, inside one
  transaction, ending with `PRAGMA foreign_key_check`. A regression test
  fails without the fix, which was checked.
- **Settings:** `JWT_ISSUER`, `JWT_AUDIENCE`, `EVAL_TOKEN_EXPIRE_MINUTES`
  and the four rate limits (in `.env.example`). The JWT secret must be at
  least as long as the algorithm's hash, in every environment.
- **Dependencies:** `PyJWT==2.15.1`, `argon2-cffi==25.1.0` (latest on PyPI,
  checked 2026-12-22).
- **Docs:**
  - `API_CONTRACT.md` (all endpoints, error codes, curl and PowerShell);
  - `ARCHITECTURE.md` (new 2e; section 3 is now the implemented security
    model);
  - `DECISIONS.md` (D-030 to D-036; D-016 accepted);
  - `WALKTHROUGH.md`, `TESTING.md`, `README.md`, `.env.example`.

### Verified (actually run)

| Check | Result |
|---|---|
| Phase 3 suite after the Phase 4 code, before new tests | 448 passed (no regressions) |
| `scripts\check.ps1` (ruff, dataset validation, pytest on SQLite, eslint, prettier, tsc, vitest, build) | **733 backend passed, 0 failed** (448 old + 285 new); 14 frontend passed; all clean |
| `pytest --cov` (SQLite) | 98% line coverage (run at 719 tests; 14 tests added afterwards for uncovered paths) |
| Backend tests on **PostgreSQL 16.2** (local), `REQUIRE_DATASET=1` | **733 passed, 0 failed** (run twice; the second after the last code change) |
| All 40 official intent profiles through the eval service | accepted; each location equals `cities.json`'s reference point |
| `alembic upgrade head` + `alembic check`, dev SQLite (backed up first) and PostgreSQL | OK; dev catalogue intact (120 / 3,000 / 3,133) |
| Migration down/up with data | rows kept; the same test with the fix off fails with `(0, 0, 0)`, as it should |
| Live server, curl and the documented PowerShell examples | eval token → profile (Delhi 28.62248, 77.21457); 422 on bad city/budget; register; 409 duplicate; login; `/me`; `PATCH`; logout; old token → 401 with `WWW-Authenticate` |

### Not verified

- **PostgreSQL 17** (CI/production): only 16.2 locally. CI has still never
  run (no GitHub remote).
- **Behind a real proxy:** the client IP for rate limits relies on
  uvicorn's `--proxy-headers` and `FORWARDED_ALLOW_IPS`. This is set up in
  `scripts/start.sh` but untested until deployment (Phase 11).
- **`/mcp` accepting the token:** `/mcp` does not exist yet (Phase 6). The
  token is built to be checked by the same `user_from_token`.
- **The frontend** has no login or profile screens yet (Phase 8). Its
  checks were re-run and pass, unchanged.

### Known limitations

- Rate-limit counters are in memory and per process (D-032). With more than
  one worker each counts separately, and a restart resets them.
- Eval users accumulate in the database; a clean-up job for old eval users
  belongs to deployment (Phase 11).
- On **SQLite only**, two sign-ups with the same email at exactly the same
  moment can give the loser a `500 database is locked` (SQLite's WAL
  snapshot rule) instead of `409`. PostgreSQL gives `409`, which is tested
  through the database's UNIQUE constraint.
- One delivery address per user (D-036). The table already supports more.
- There is no password reset or email verification: there is no email
  service, and adding one would be a new external dependency.

---

## Phase 3: Database schema and catalogue seed (2026-12-22)

### Done

- **15 tables** as SQLAlchemy 2.x models (`backend/app/models/`):
  - accounts: `users`, `user_profiles`, `user_allergens`, `delivery_addresses`;
  - catalogue: `restaurants`, `dishes`, `dish_allergens`;
  - carts: `carts`, `cart_items`;
  - orders: `orders`, `order_items`, `order_status_events`, `order_confirmations`;
  - agent: `conversations`, `conversation_messages`.
- **One migration** (`alembic/versions/20261222_e8e96910069f_initial_schema.py`).
  It was autogenerated, reviewed by hand, and extended with immutability
  triggers written separately for SQLite and PostgreSQL. `alembic/env.py`
  renders `UTCDateTime` as plain `DateTime(timezone=True)`, so migrations
  never import app code.
- **Rules enforced by the database:**
  - 75 named CHECK constraints, 22 foreign keys with explicit `ON DELETE`;
  - unique constraints and partial unique indexes (one active cart, one
    default address);
  - composite foreign keys for the one-restaurant cart (D-022);
  - optimistic locking on carts;
  - the ₹2,000 stage rule on confirmations and orders.
- **Money:** integer paise only (`app/domain/money.py`, D-021).
- **Immutable orders:** an ORM `before_flush` guard plus database triggers;
  only the lifecycle columns can change (D-025).
- **Deletion policies:** user data cascades; orders restrict; catalogue rows
  in use restrict; group contributor `SET NULL` (D-024).
- **Extension points without new tables:** `user_profiles.preferences`
  (JSON) and `cart_items.added_by_user_id` (D-029).
- **Seed:**
  - `app/dataset/processed.py` checks the processed files against
    `manifest.json`;
  - `app/services/catalog_seed.py` is idempotent: it inserts, updates
    changed values, never deletes, and never touches users or orders;
  - `scripts/seed_database.py` runs in one transaction, has `--dry-run`,
    and exits with 3 (not migrated), 2 (bad data) or 4 (production without
    the flag).
- **Tests:** 134 new (see `docs/TESTING.md`). Session-scoped
  `migrated_engine` and rolled-back `db_session` fixtures. SQLAlchemy
  warnings fail the run.
- **CI:** a new step runs `alembic upgrade head`, `alembic check` and the
  seed twice on both databases, and fails unless the second run changes
  nothing.
- **Docs:**
  - `ARCHITECTURE.md` section 2d (ER diagram, tables, rules, deletion
    policies, immutability, seed);
  - `DECISIONS.md` D-020 to D-029;
  - `WALKTHROUGH.md` Phase 3 section;
  - `TESTING.md`; README (migrate and seed commands).

  Phase references in the docs were renumbered.

### Verified (actually run)

| Check | Result |
|---|---|
| Backend tests, SQLite (`scripts\check.ps1`, `pytest --cov`) | **448 passed, 0 failed** (314 old + 134 new), 98% line coverage |
| Backend tests, **PostgreSQL 16.2** (local), `REQUIRE_DATASET=1` | **448 passed, 0 failed** |
| Frontend (`check.ps1`: eslint, prettier, tsc, vitest, build) | 14 passed; all clean |
| `ruff check` + `ruff format --check` | clean |
| Migration upgrade → check → downgrade → upgrade, SQLite and PostgreSQL | OK; same 15 tables, 75 CHECKs, 22 FKs, 6 triggers on both |
| Seed on dev SQLite, scratch SQLite and PostgreSQL | 1st run: 120 restaurants, 3,000 dishes, 3,133 allergen rows inserted. 2nd run: 0 inserted, 0 updated |
| Dev database (`backend/twiggy_dev.db`) | Was empty; now migrated and seeded (D0001 = Mysore Masala Dosa, 34,300 paise) |
| Official-data tests with the dataset hidden | 21 skipped; `REQUIRE_DATASET=1` fails, as designed |
| `manifest.json` regenerated | Only the two source-gap texts changed; data checksums identical |

### Not verified

- **PostgreSQL 17** (CI and production version): verified locally on
  PostgreSQL 16.2 only. CI will run 17.12 once the repository is on GitHub.
- The new CI step has not run (no GitHub remote yet).
- No API, MCP tool or UI uses the new tables yet. Their services come in
  Phases 4 to 6; the schema is ready for them.

### Known limitations

- On SQLite, a future migration that recreates `orders`, `order_items` or
  `order_status_events` (batch mode) drops their triggers and must recreate
  them. The migration test checks that they exist at head.
- Only the newest test catches a new `Order` column missing from the
  trigger's frozen-column list: `test_trigger_column_list_matches_the_order_model`.
- The Docker image does not contain the dataset. Seeding a deployed
  database is a deployment step for Phase 11.

---

## Phase 2: Official dataset (2026-12-22)

### Done

- **Fetch** (`backend/scripts/fetch_dataset.py`). No local ZIP existed, so it
  was downloaded from the official URL (HTTP 200, 87,361 bytes). The script
  refuses any ZIP whose SHA-256 differs from the pinned one, then extracts
  with `safe_extract_zip` (zip slip, symlink, bomb and file-list checks) and
  verifies all 6 files' checksums.
- **Not committed:** the dataset README has no licence or redistribution
  terms, so `data/raw/` and the processed files are git-ignored. Only
  `data/processed/manifest.json` is committable (D-013).
- **Validation** (`backend/scripts/validate_dataset.py`, `app/dataset/validate.py`):
  - strict schemas;
  - JSON vs CSV comparison;
  - counts, duplicate ids, foreign keys, missing values and ranges;
  - coordinates (valid, inside India, near the city);
  - opening hours, diet/allergen vocabulary, jain consistency, variant
    consistency and name audits;
  - prompt injections;
  - intent references and constraint-level candidates.
- **Canonical representation** (`app/dataset/normalize.py`, schema 1.0.0).
  Ids, names and descriptions are kept verbatim, with labelled derived fields
  (`safe_description`, `suitable_diets`, `allergen_status`, `*_source`, city
  reference points). There are 15 documented policies (P01 to P15).
- **Safety vocabulary** (`app/domain/`). Explicit allergen, diet and city
  tables that fail closed (D-015, D-016). Missing allergen data is "unknown",
  never "safe".
- **Prepare** (`backend/scripts/prepare_dataset.py`): writes 4 canonical
  files and `manifest.json` (counts, checksums, schema version, validation
  results, policies, source gaps). The output is deterministic.
- **Docs:**
  - new `docs/DATASET.md`;
  - DECISIONS D-013 to D-019;
  - WALKTHROUGH Phase 2 section;
  - ARCHITECTURE 2c;
  - TESTING;
  - README;
  - `data/README.md`, `evals/README.md`;
  - `docs/EVALUATION.md` inputs.

  Phase numbers in older docs were shifted to match the new plan.
- **CI:** the backend job caches, fetches, validates and prepares the dataset,
  checks that the committed manifest matches, and runs the tests with
  `REQUIRE_DATASET=1`. `scripts\check.ps1` validates the dataset when it is
  present.

### Measured facts (actual, not assumed)

| | Expected | Actual |
|---|---:|---:|
| Restaurants | 120 | 120 |
| Dishes | 3,000 | 3,000 |
| Sample intents | 40 | 40 |
| Cities | 6 | 6: Bengaluru, Chennai, Delhi, Hyderabad, Mumbai, Pune (20 restaurants each) |

Validation: **0 errors, 3 warnings, 6 infos (`passed_with_warnings`)**. CSV
and JSON are identical for all 3,120 records. There are no duplicate ids, no
broken references, no missing values, no invalid coordinates and no
non-positive prices.

### Discrepancies and findings (details in `docs/DATASET.md`)

1. **8 prompt-injected descriptions:** R007, R023, R041, R058, R077, R096,
   R111, R118. They are kept, flagged, and have a cleaned
   `safe_description`.
2. **`spice_level` is 0 to 5**, but the README says 1 to 5 (430 dishes are 0).
3. **`price_band` 4 is never used**, although the README allows 1 to 4.
4. **Intent 6 names "Spice House 7", which does not exist.** Spice House 64
   and 94 are in Hyderabad; the intent's city is Bengaluru, and R007 there is
   an injected restaurant. We do not guess which one was meant.
5. **Intent 5** asks for 10 paneer biryanis in Pune with a ₹400 budget.
   No Pune restaurant sells Paneer Biryani. The budget vs ₹2,000 confirmation
   interaction is an open design question.
6. **Several intents have no matching dish in their city:**
   - chicken biryani in Delhi (15) and Pune (29);
   - dessert in Mumbai (20) and Hyderabad (34). Intent 34 has 0 candidates
     even on constraints alone.
7. **No `fish` allergen exists.** The 93 "Fish Fry" dishes declare no
   allergens, so a fish allergy can never be confirmed safe (P12).
8. **739 menu entries repeat a dish name** with different ids and prices.
   Always use dish ids.
9. **"Gurugram"** (the eval-token example city) is not a dataset city. It is
   mapped to Delhi as a proposed decision (D-016).
10. Coordinates, opening hours and `is_open` are present for every
    restaurant, so the simulation policies (P04, P06, P07) are implemented and
    tested but not triggered. There are **no user addresses** in the data, so
    the default user location is the city reference point (P05).

### Verified (actually run)

| Check | Result |
|---|---|
| Backend tests (`pytest --cov`, SQLite, dataset present) | **314 passed, 0 failed** (67 old + 247 new), 97% line coverage |
| Official-dataset tests with the data hidden | 19 skipped with reason; `REQUIRE_DATASET=1` → collection error, as designed |
| `ruff check` + `ruff format --check` | clean |
| `validate_dataset.py` | exit 0; 0 errors, 3 warnings, 6 infos |
| `prepare_dataset.py` run twice | exit 0; byte-identical output |
| `fetch_dataset.py` second run | "already holds the verified original files. Nothing to do." |
| `git check-ignore` | raw files, ZIP and processed files ignored; `manifest.json` not ignored |
| CI workflow YAML | parses; backend job has the 5 new dataset steps |

### Not verified

- CI has still never run (no GitHub remote), so the dataset download from
  GitHub's runners and the PostgreSQL run are untested.
- The frontend was not changed in this phase, and its checks were not re-run.

---

## Phase 1: Foundation (2026-12-22)

**Change of plan during the phase:** at the user's request, local development
uses **SQLite** instead of PostgreSQL. PostgreSQL stays the production
database, and the code supports both (D-008).

### Done

- **Git** initialised on branch `main`. Nothing committed yet: that is the
  user's call.
- **Backend** (`backend/`): Python 3.12.13 virtual environment (via `uv`);
  pinned dependencies; Pydantic settings with production safety checks;
  structured text/JSON logging with request ids; one JSON error format;
  explicit-origin CORS; sync SQLAlchemy 2.1 sessions; SQLite hardening (foreign
  keys, WAL, real transactions); `UTCDateTime`; Alembic (URL from settings,
  batch mode on SQLite); lifespan startup/shutdown; `GET /health` and
  `GET /ready`; Ruff and Pytest configured.
- **Frontend** (`frontend/`): Vite 8 + React 19 + TypeScript 6 + MUI 9 +
  React Router 8; typed API client; landing page with a working **System
  status** card (**Check again** re-checks the backend); 404 page; ESLint,
  Prettier, Vitest.
- **Containers:** backend and frontend Dockerfiles (non-root backend user,
  nginx for the SPA); `docker-compose.yml` with PostgreSQL 17, backend and
  frontend, ports bound to 127.0.0.1.
- **CI** (`.github/workflows/ci.yml`): `.env` commit guard; backend lint and
  tests on SQLite **and** PostgreSQL; frontend lint, format, type-check, tests
  and build; Docker image builds. Read-only permissions.
- **Git hygiene:** `.gitignore` covers secrets, venvs, `node_modules`, logs
  and local databases. `.gitattributes` forces LF line endings for `.sh`.
  A dry run showed 114 files would be committed, none of them sensitive.
- **Docs:** README (Windows setup), ARCHITECTURE, DECISIONS (D-008 to D-012),
  WALKTHROUGH, API_CONTRACT, TESTING. `AGENTS.md` notes the SQLite decision.

### Verified (actually run)

| Check | Result |
|---|---|
| Backend tests (`pytest`, SQLite) | **67 passed, 0 failed**, 95% line coverage |
| Frontend tests (`vitest`) | **14 passed, 0 failed** |
| Ruff lint + format, ESLint, Prettier, `tsc` | all clean (0 warnings) |
| Frontend production build | OK (478 kB JS, 152 kB gzipped) |
| `alembic upgrade head` + `alembic check` on dev SQLite | OK, models match migrations |
| Live `uvicorn` server | `/health` 200, `/ready` 200, 404 in error format, CORS header for `http://localhost:5173` |
| Live Vite dev server | started on 5173, serves and compiles the app |
| `APP_ENV=production` with dev defaults | refuses to start and lists all 7 problems, with no secrets in the message |
| JSON log format | one JSON object per line with `request_id` |
| `scripts\check.ps1` on Windows PowerShell 5.1 | all checks passed |

### Not verified

- **PostgreSQL:** not run locally (no Docker). CI is set up to run the full
  backend suite on PostgreSQL 17 but has not run yet (no GitHub remote).
- **Docker images and `docker compose`:** not built locally (no Docker).
  YAML syntax was checked, and CI builds both images.
- **GitHub Actions workflow:** YAML parses. It will first really run when the
  repository is pushed to GitHub.
- **In-browser rendering:** checked through Vitest component tests (jsdom)
  and by fetching the dev server's output, not in a real browser. Playwright
  arrives in Phase 8 (renumbered by D-019 and D-020).

### Dependency versions (latest stable on 2026-12-22)

Backend: fastapi 0.168.4 (Starlette 1.11.2) · uvicorn 0.58.0 · pydantic 2.14.4 ·
pydantic-settings 2.16.4 · sqlalchemy 2.1.10 · alembic 1.20.1 · psycopg 3.3.10 ·
mcp 2.4.0 · google-genai 3.12.0 · ruff 0.17.8 · pytest 9.2.0 · pytest-cov 7.1.0.

Frontend: react 19.3.1 · vite 8.4.5 · typescript 6.0.3 (see D-010) ·
@mui/material 9.6.0 · react-router 8.5.5 · vitest 5.1.2 · eslint 10.17.0 ·
typescript-eslint 8.77.0 · prettier 3.10.3.

Images: python:3.12.16-slim · node:24.24-alpine · nginx:1.30-alpine ·
postgres:17.12-alpine. Actions: checkout@v7, setup-python@v7, setup-node@v7.

---

## Phase 0: Project setup (2026-12-22)

- Merged the full project brief into `AGENTS.md`. The 14 "additional
  instructions" already in that file are kept word for word in section 15.
- Added `CLAUDE.md` (imports `AGENTS.md` and this file), `.gitignore`, and
  the documentation skeleton.
- Tests: none (no code).

---

## Open issues and blockers

1. ~~Official dataset and intents missing.~~ **Resolved in Phase 2:** the
   official dataset (120 restaurants, 3,000 dishes, 40 intents) is fetched
   and verified by script. The official problem statement itself is still
   not in the repo (the brief in `AGENTS.md` is what we work from).
2. **`mcp` 2.x and `google-genai` 3.x are new major versions,** newer than
   the assistant's training data. Their APIs must be read from the installed
   source before the MCP and agent phases, not assumed.
3. **Python 3.12 is not installed system-wide.** The project venv uses a
   `uv`-managed Python 3.12.13, which is enough to work. Option B in the README
   needs a system install.
4. **Docker is not installed,** so PostgreSQL and the images are verified
   only by CI.
5. **No GitHub remote yet,** so CI has never actually run.
6. **Gemini API key** is needed for the agent phase (local `.env` only).
7. **Hosting choice is undecided** (D-006). It must stay live until
   31 Jan 2027 at no cost unless you approve spending.
8. **Time:** the deadline is 27 Dec 2026, 11:59 PM IST (5 days) and 7 phases
   remain (6 to 12 in the proposed numbering).
9. **Minor:** the frontend bundle is 478 kB because of MUI and React Router.
   Code-splitting can come later if needed.
10. **Dataset design questions for later phases:**
    - Is the default budget a hard limit, or can an explicit order (intent 5)
      exceed it after confirmation? (Ordering phase. Search already uses it
      as a per-dish cap.)
    - ~~Should opening hours be enforced against IST time?~~ Yes, by
      default (D-040); the deployed value is still to confirm.
    - ~~Confirm Gurugram → Delhi~~: accepted in Phase 4 (D-016).
    - ~~What travel speed should the ETA use?~~ 20 km/h straight-line,
      configurable (D-039).
    - Taxes and delivery fee: the dataset has none. The `orders` columns
      exist (`taxes_paise`, `delivery_fee_paise`, both may be 0); the rule
      is decided in Phase 5.
11. **Local PostgreSQL is 16.2, CI is 17.12.** The local server was started
    for verification from a scratch folder (`pgserver`, not a project
    dependency) and is stopped at the end of Phase 3.
12. **Dataset licence unknown.** Not redistributed; if the organisers publish
    terms that allow it, D-013 can be revisited.
13. **Deployment notes from Phases 4–5** (for the deployment phase):
    - set a strong `JWT_SECRET`;
    - set `FORWARDED_ALLOW_IPS` to the host's proxy, so rate limits see
      real client IPs;
    - run a single worker, or move rate limits to a shared store;
    - decide a clean-up period for eval users;
    - decide `ENFORCE_OPENING_HOURS` (Phase 5): `true` closes most
      restaurants at night IST, including during evaluation runs.
14. **Git:** Phases 0–3 are committed (`599d771 initial commit`, made by
    you). Phases 4 and 5 are not committed yet.
