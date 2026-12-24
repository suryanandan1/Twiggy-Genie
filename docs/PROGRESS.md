# Progress

## Phase 10 review in progress (2026-12-24)

The official dataset and preliminary evaluation runner are present. The
runner's CSV export was repaired and checked with an offline error-path smoke
run. Its task and safety scoring remains incomplete, so it must not be used
to claim M6 results. No official intent was evaluated against Groq because no
API key was available. Frontend unit tests passed (116 tests, thread pool).
The complete backend suite was rerun outside the restricted sandbox and passed
1,709 tests. After the matching Chromium headless browser was installed,
Playwright passed 34 tests and intentionally skipped 2 duplicate checks.
The earlier backend setup errors and browser startup failures were environment
problems. The full mandatory requirement/security audit and live Groq
evaluation remain incomplete; no Phase 10 completion is claimed.

Status key: ⬜ not started · 🟨 in progress · ✅ done and tested · ⛔ blocked

**Current phase: Phase 9 complete (2026-12-23): the web pages for everything built so far. Waiting for approval to start Phase 10 (evaluation). Before that: a Groq plan with a larger quota or another key is needed (open issue 6), and please check that the challenge rules allow a model other than Gemini (D-062). Also open: D-058; D-051 A, D, E and F.**

## Phase plan

| # | Phase | Covers | Status |
|---|---|---|---|
| 0 | Project setup: instructions and documentation skeleton | — | ✅ |
| 1 | Foundation: monorepo, FastAPI app, settings, logging, errors, CORS, DB sessions, Alembic, health/ready, React app, lint, tests, Docker, CI | groundwork | ✅ |
| 2 | Dataset: safe fetch, validation, canonical normalisation, manifest, safety vocabulary | M2, M5, M6 groundwork | ✅ |
| 3 | Database: all 15 tables, constraints, immutability triggers, migration, idempotent catalogue seed | M1–M5 groundwork | ✅ |
| 4 | Accounts: signup, login, logout, JWT tokens, profile, address, diet, allergens, default budget, per-user isolation, rate limits, `POST /api/eval/token` | M1, M3 (eval token), M5 | ✅ |
| 5 | Catalogue: restaurant and dish search, filters, menus, distance-based ETA, opening hours (Asia/Kolkata), profile-safe search | M2, M5 | ✅ |
| 6A | Cart: endpoints, guards (diet, Jain, allergens, quantity, city, closed, budget), pricing, idempotency, confirmation invalidation; audit and fixes | M2, M5 | ✅ |
| 6B | Orders: preview and confirmation ids, place order (re-checking every rule), ₹2,000 second confirmation, budget authorization, lifecycle, tracking, cancellation | M2, M3 groundwork, M5 | ✅ |
| 7 | MCP server at `/mcp`: eight tools, bearer auth (the Phase 4 tokens), confirmation IDs, ₹2,000 extra confirmation | M3, M5 | ✅ |
| 8 | Ordering agent (Groq, D-062): manual tool calling through the MCP tools, multi-turn editing, clarifying questions, SSE streaming, tool traces, prompt-injection tests | M4, M5 | ✅ |
| 9 | Frontend features: auth, profile, browse, cart, chat agent, live order tracking, Playwright | M1–M4 UI | ✅ |
| 10 | Evaluation script over the official sample intents | M6 | ⬜ (intents ready) |
| 11 | Good-to-have and bonus features, time permitting | extras | ⬜ |
| 12 | Deployment (only with explicit approval), final docs | delivery | ⬜ |

On 2026-12-22 the user made Phase 2 the dataset phase (D-019) and then
Phase 3 the database phase (D-020), so accounts and every later phase moved
down by one each time. The Phase 4 request then moved `POST /api/eval/token`
from Phase 6 into Phase 4 (D-030). Forward references in the docs were updated; text
written into `manifest.json` now names phases instead of numbering them.
The Phase 5 request covered discovery, menus and ETA only, so carts and
orders became Phase 6 and every later phase moved down by one (D-037).
The Phase 6A request then split Phase 6 into 6A (the cart) and 6B (orders);
the later numbers stay as they are (D-043).

---

## Phase 9: the web pages (2026-12-23)

### Done

- **Audit (9.1).** Groq is called over plain HTTPS, without an SDK (D-062);
  the model supports the tool calls we need; SSE and `/mcp` work as
  documented. No code, script, test or CI file mentions Gemini any more, and
  `google-genai` is gone from the virtual environment. Kept on purpose: the
  history in these documents, `gemini_agent_backup.zip`, and two commented
  lines in your `.env.local`. The Groq key is read by the backend only.
- **Design (9.2).** One theme file, light and dark, an own look (a steel thali
  on a banana leaf) with own drawings, layouts for phone, tablet and
  desktop, notices, reusable parts.
- **Pages (9.3–9.9).** Sign-up, log in, log out; profile and address;
  restaurants, dishes, menus with every filter; cart page and panel; chat with
  streamed replies, tool traces, order card and saved chats; checkout with
  the second approval above ₹2,000; orders, tracking, cancelling. No rule is
  copied into the browser (D-064).
- **Tests (9.10).** Vitest for every page, Playwright with the real backend and
  a rule-based stand-in for the model (D-065), accessibility checks, a CI job
  and a step in `scripts\check.ps1`.
- **No new endpoint.** The pages use the API as it was.
- **New packages:** `@fontsource-variable/anek-latin` (the font, served by
  us); for tests `@playwright/test`, `@axe-core/playwright`.

### Backend changes, all from trying the pages

1. **Bug fixed (D-066):** on SQLite, people who signed up, saved a profile or
   logged out at the same moment could get a `500`, and a first look at the
   cart a `409`. PostgreSQL behaves as before.
2. When Groq's free quota is used up, the chat now says after how many minutes
   to try again, and that ordering from the cart still works.
3. **The agent opens only restaurants it has found (D-067).** The real model had
   made an id out of the number in a restaurant's name. That was right by luck;
   for a restaurant that does not exist it would have opened another one.
4. A clearer hint for the model: do not look for a dish and a restaurant in one
   search. It found nothing and wasted a call.

### Found and fixed while testing the pages

- "Try again" after a failed Confirm would have sent the text of the button to
  the AI.
- Unknown addresses said "Something went wrong" instead of "Page not found".
- "Search" with an empty box did nothing; now it puts the cursor there.
- A new chat was listed as "New chat" until its first reply was complete.
- Accessibility: links in sentences were recognisable only by colour, some
  greys were too pale, headings were missing or skipped a level.

### Verified (actually run)

| Check | Result |
|---|---|
| Full backend suite, SQLite, `REQUIRE_DATASET=1` | **1,709 passed, 0 failed, 0 skipped** (1,698 + 11 new), in 9 parts |
| Full backend suite, PostgreSQL 16.9 (throwaway) | **1,709 passed, 0 failed, 0 skipped**, in 9 parts |
| Vitest | **116 passed, 0 failed** |
| Playwright, desktop and phone, production build | desktop **18 passed**; phone **16 passed**, 2 skipped on purpose (they do not depend on the phone) |
| Frontend half of `scripts\check.ps1` in Windows PowerShell 5.1, with its new browser step | passed (116 Vitest, 34 Playwright) |
| `tsc`, ESLint, Prettier, `ruff check`, `ruff format --check` | clean |
| Production build | OK; largest files 318 kB (React) and 144 kB |
| A temporary script clicked every visible button and link, also in menus and dialogs, on desktop and phone (about 560 clicks) | one did nothing (the empty search, fixed) |
| **Real Groq model through the page:** a Hinglish search with a limit, "pehla wala do kar do", a suggestion, the order card, one simulated order placed | worked; replies took 5 to 84 s, mostly waiting for the free plan's limit per minute |

### Not verified

- **More conversations with the real model.** Groq's free quota ran out in the
  last two; it asked for waits of 14 and 17 minutes. The browser tests say
  nothing about how well a model understands people.
- Backend change 3 (no guessed restaurants) with the real model: only with a
  scripted one. Changes 2 and 4 were seen working with the real model.
- The second approval above ₹2,000 **with the real model** (tested with the
  stand-in; the approval itself never involves a model).
- Other browsers than Chromium; real phones; a screen reader.
- The new CI job and PostgreSQL 17 (no GitHub remote yet); Docker images.

### Known limitations

- The login lasts 60 minutes, then the page asks to log in again (no refresh
  tokens, D-031).
- The token is in `localStorage` (D-063 explains why and what protects it).
- "Use my location" needs `https` or `localhost`: a rule of browsers.
- The dataset has no pictures, so dishes have drawings by kind of food.

---

## Phase 8, second part: Groq instead of Gemini (2026-12-23)

Google refused the free tier for the user's project, so the user chose Groq
(D-062). Where the older section below says Gemini, read Groq.

- `llm.py` rewritten for Groq; `google-genai` removed, `httpx2` pinned
  (it was already installed for MCP). Settings: `GROQ_API_KEY`, `GROQ_MODEL`.
- Found by talking to the real model, then fixed: "the first one" added the
  wrong dish; an invented order status; replies in the wrong language;
  garbled tool calls repeated up to 8 times; token usage counted twice;
  requests too big for the free plan.

| Check | Result |
|---|---|
| Full suite, SQLite and PostgreSQL 16.9, final | **1,698 passed, 0 failed** on each (170 agent tests) |
| `agent_chat.py --check`, Qwen, before the last fixes | all but one check passed; the failure (invented order status) was then fixed |
| Shorter live conversations after the fixes (Hinglish order, tracking in English and Hindi, cart) | worked as intended |
| `agent_chat.py --check` in full after the last fixes | **not run again**, to save the daily quota |

**Limits:** replies took 2 to 98 s before the requests were made smaller, and
up to about 60 s after it, because the free plan allows 8,000 tokens a
minute. About 100 model requests a day for **all** users together: not enough
for judges or for the Phase 10 evaluation. A backup of the Gemini version is
in `gemini_agent_backup.zip` (local only, ignored by Git).

---

## Phase 8, first part: the agent (2026-12-23)

### Done

- **`app/agent/`**: a manual tool-calling loop on `google-genai==3.12.0`
  that reaches our own `/mcp` with the official MCP client and the user's
  token (D-059). No new dependency. Key and model stay on the server.
- **Approval by code (D-060):** `place_order` and `confirm_high_value_order`
  are never offered to Gemini. Preview always first; a second approval above
  ₹2,000; approvals end when cart, limits, profile or address change.
- **Request limits by code (D-061):** total, ETA, diet and allergens are kept
  across turns, added to every search, checked before the preview, and
  loosened only by the user's latest message.
- **`/api/agent`**: conversations, messages and confirmation; SSE with 11
  event types (`docs/API_CONTRACT.md`). English, Hindi and Hinglish.
- **Migration `a41c0f6b72de`:** `state`, `context`, `busy_until` on
  `conversations`.
- `scripts/agent_chat.py`: chat in a terminal, `--models`, `--check`.
- Small changes: `.env.local` is read too; `profile_fingerprint` in
  `order_service`; `agent_messages` rate limit; five `AGENT_*` settings.
- **`.env.example` restored:** it had been renamed to `.env.local`, but the
  README and a test need it. `.env.local` was not changed.

### Verified (actually run)

| Check | Result |
|---|---|
| Full suite, SQLite, `REQUIRE_DATASET=1` | **1,685 passed, 0 failed, 0 skipped** (1,528 + 157 new) |
| Full suite, PostgreSQL 16.9 (throwaway) | **1,685 passed, 0 failed, 0 skipped** |
| Agent tests again after a last small change (TLS context loaded once) | SQLite: 92 passed; PostgreSQL: 92 passed |
| Migration up / check / down / up on both databases | OK, no new operations |
| Live server without a key | `503 agent_not_configured`; confirmation endpoint streams |
| `ruff check`, `ruff format --check` | clean (186 files) |

### Not verified

- **The real Gemini** (at that time). `GEMINI_API_KEY` and `GEMINI_MODEL` were empty. How
  well a model follows the prompt (asking versus acting, "less spicy", Hindi)
  is unknown until `agent_chat.py --check` runs. The tests prove the safety
  rules with a scripted model, nothing about understanding.
- Streaming through a hosting proxy (Phase 12); PostgreSQL 17; CI.
- Frontend checks: not re-run, nothing changed there.
- `backend\twiggy_dev.db` was not touched: it needs `alembic upgrade head`.

### Known limitations

- Run **one worker**: confirmation ids live in memory (a restart only means
  the user is asked again).
- `MCP_INTERNAL_URL` must match the server's real port.
- Limits in unusual wording depend on Gemini calling `set_request_limits`.
  The saved profile is enforced regardless.
- "ok" alone is not accepted as approval (deliberate).
- What users type goes to Groq, under the terms of the key you use.

---

## Phase 7: MCP server (2026-12-23)

A real Streamable HTTP MCP server at exactly `/mcp`, on the existing
services. No agent code was written; no schema change; no new dependency.

### Done

- **`mcp==2.4.0` kept.** Its source was read first (version 2 differs from
  older documentation).
- **13 tools:** the eight required names, plus `update_cart_item`
  (quantity, delta, atomic replacement), `remove_cart_item`, `clear_cart`,
  `confirm_high_value_order`, `list_orders`. Strict typed inputs, output
  schemas, documented errors (`docs/API_CONTRACT.md`).
- **Auth:** the Phase 4 tokens, checked on every request with the same
  `user_from_token`. Evaluation tokens work directly. Stateless: there is no
  session to confuse (D-056).
- **Consent (D-057):** required by instructions, descriptions and
  `next_step`; the server states that a token or id is not proof of it.
- **No tool can raise a budget (D-058).**
- `scripts/mcp_smoke.py` checks a local or deployed server.
- Small changes to existing code: `main.py` (mounts `/mcp`, MCP headers in
  CORS), `errors.py` (validation details as a shared function),
  `db/session.py` (`session_scope`).

### Verified (actually run)

| Check | Result |
|---|---|
| Baseline before changes (SQLite) | 1,436 passed |
| Full suite, SQLite, `REQUIRE_DATASET=1`, final | **1,528 passed, 0 failed, 0 skipped** (1,436 + 92 new) |
| Full suite, PostgreSQL 16.9 (throwaway), final | **1,528 passed, 0 failed, 0 skipped** |
| Protocol level: real HTTP to a live server, official MCP client plus hand-made requests | 90 of the new tests; both protocol generations |
| `mcp_smoke.py`, live server, official dataset | all 14 checks passed |
| MCP Inspector 2.13.0 command line, incl. the documented PowerShell | works |
| `ruff check`, `ruff format --check` | clean (166 files) |

### Not verified

- The Inspector **web interface**, Claude Code and VS Code configurations
  (documented, not run).
- `/mcp` behind a hosting proxy (Phase 12), PostgreSQL 17, CI (never run).
- Frontend checks: not re-run, nothing changed there.
- Your `backend\twiggy_dev.db` was not touched.

### Known limitations

- The server cannot know whether a human approved an order (D-057).
- `/mcp` has no rate limit of its own; tokens are needed for every call.
- Clients that only support OAuth sign-in cannot connect.
- The sample evaluation token (Gurugram → Delhi) cannot add D0001, a
  Bengaluru dish (D-051 E, still open).
- Search compares the dish price with the budget, the cart the payable total
  (D-051 F, still open). The tool descriptions say so.

---

## Phase 6B: Orders (2026-12-23)

Built on the Phase 6A cart, auth, pricing and safety code (reused, not
copied). No MCP server or agent code was written. Orders are simulated: no
payment, no real purchase.

### Done

- **`ACCEPTED` status** (`placed → accepted → preparing → out_for_delivery
  → delivered`; `cancelled` separate and terminal). Migration
  `629ce2d60047`:
  - replaces the two status CHECKs, adds UNIQUE `(order_id, status)`, the
    budget-authorization columns on `carts`, and `max_total_paise` +
    `section_digests` on `order_confirmations` (5 new CHECKs);
  - SQLite rebuilds `orders` and `order_status_events`, so it drops and
    re-creates the 6 immutability triggers with the initial migration's
    exact SQL inputs (a test compares them);
  - downgrade refuses while any row uses `accepted` (history is
    append-only, never rewritten silently).
- **`order_service.py` + `/api/orders`** (schemas in `schemas/order.py`):
  - `POST /api/orders/preview`: locks the cart, re-runs every cart rule,
    prices, ETA; issues `tgc_` + 256 random bits, stores only SHA-256, bound
    to user, cart id + version, total, expiry (`CONFIRMATION_TTL_SECONDS`),
    optional `max_total`, and digests of cart, prices, menu, profile and
    address (D-052). A new preview invalidates older ones;
  - `POST /api/orders/confirm-high-value`: above ₹2,000 (strictly), a
    separate request must repeat the exact total;
  - `POST /api/orders`: refuses missing, malformed, unknown, foreign,
    used, invalidated, expired, unconfirmed-high-value and stale ids, and
    any changed cart, address, profile, menu data or price, and re-runs
    every rule. A refusal after the cart lock invalidates the id (fail
    closed). Then one transaction: compare-and-set consume, immutable
    order + items + `placed` event, cart checked out. `Idempotency-Key`
    supported;
  - `GET /api/orders`, `GET /api/orders/{reference}`,
    `POST /api/orders/{reference}/cancel` (`Idempotency-Key`); another
    user's reference is `404`, like an unknown one.
- **Official intent 5 (D-053, resolves D-051 B):** the default budget stays
  hard and a quantity never raises it. `PUT /api/cart/budget-authorization
  {"max_total": …}` explicitly allows **this cart** a different payable
  total; it expires (`BUDGET_AUTHORIZATION_TTL_SECONDS`, 1,800 s), ends on
  clear, revoke or checkout, counts as a cart change (invalidates
  previews), and never raises a preview's `max_total` (D-054, resolves
  D-051 C for the API). Tested on the official data: intent 5 reaches the
  ₹2,000 step, and one approval cannot place it.
- **Lifecycle (D-055, implements D-004):** a pure schedule from the
  placement snapshot (+1 min, +2 min, prep, ETA); every due step is saved
  once, in order, with its scheduled time, under a row lock; cancel only
  while `placed` / `accepted`; terminal orders never move.
- **Docs:** `API_CONTRACT.md` (orders + budget authorization, PowerShell
  and curl), `ARCHITECTURE.md` 2h + security model, `DECISIONS.md`
  D-052–D-055 (D-004, D-005 accepted; D-051 B and C resolved),
  `WALKTHROUGH.md`, `TESTING.md`, `README.md`, `DATASET.md`,
  `.env.example`.

### Found and fixed while testing

1. **A Linux-only test failure my own new CHECK would have caused**
   (found with the strictly-increasing clock plugin, on SQLite and
   PostgreSQL): the Phase 3 test
   `test_high_value_confirmed_stage_needs_a_timestamp` read the clock
   before its row existed, so `high_value_confirmed_at < created_at` on a
   microsecond clock. The fixture now takes one reading (D-050); the CHECK
   is unchanged.
2. **Self-review:** invalidating a failed confirmation was an
   unconditional update; it is now a compare-and-set, so a concurrent
   consume could never turn a refusal into a `500` via the
   "never both consumed and invalidated" CHECK.

### Verified (actually run)

| Check | Result |
|---|---|
| `pytest --cov`, SQLite, `REQUIRE_DATASET=1`, final | **1,436 passed, 0 failed, 0 skipped** (1,295 + 141 new); coverage 98%, `order_service` 98% |
| `pytest`, **PostgreSQL 16.9** (local throwaway cluster), `REQUIRE_DATASET=1`, final | **1,436 passed, 0 failed, 0 skipped** |
| Full suite under the strictly-increasing clock, SQLite / PostgreSQL | 1,436 passed on both (before the fixture fix: 1 failed on both, see above) |
| Concurrency (8 threads, SQLite and PostgreSQL) | one confirmation → exactly one order; one key → one order; checkout vs cart change never orders unpreviewed food; each status stored once |
| Migration schema diff (6A head → `629ce2d60047` → back), SQLite and PostgreSQL | 6 triggers and 23 FKs identical; CHECKs 81 → 86; downgrade restores the 6A schema exactly; downgrade refused while `accepted` rows exist |
| `alembic upgrade head` → `check` → `downgrade base` → `upgrade head` → seed ×2 (scratch SQLite and PostgreSQL) | OK at `629ce2d60047` (4 steps down, 4 up); no new operations; 1st seed 120 / 3,000 / 3,133, 2nd "nothing changed" |
| `ruff check .`, `ruff format --check .` | clean (157 files) |
| Official-data tests, dataset hidden | 36 skipped; `REQUIRE_DATASET=1` fails all 4 files at collection |
| Live server (scratch DB, port 8001) + documented PowerShell | works as documented, incl. intent-5-style high value: `budget_exceeded` → authorize → `high_value_pending` → one approval refused → second approval → placed (values in `API_CONTRACT.md`) |

### Not verified

- **PostgreSQL 17** (CI/production): 16.9 locally only. CI has never run.
- **Frontend:** unchanged; its checks were not re-run.
- **Your running dev server** (`uvicorn --reload`, port 8000): untouched.
  Its `backend\twiggy_dev.db` had no tables at the end of Phase 6A; it now
  needs `alembic upgrade head` and the seed (commands in the report).

### Known limitations

- The lifecycle advances when an order is **read** (D-004): an order
  nobody reads stays `placed` in the database until the next read, which
  then records every step with its correct time.
- A stale budget authorization stays on the cart row after it expires
  (ignored, and cleared by the next authorize, revoke or clear).
- Changing the fee settings while confirmations are open refuses them
  (`prices_changed`): intended, but a deployment should not change fees
  mid-evaluation.
- Order placement is serialised per user (the cart lock), not globally:
  fine for this load; documented.

---

## Phase 6A: Cart audit, fixes and documentation (2026-12-23)

The cart had been implemented (Phase 6 code, 212 tests) but was not yet
documented or fully green. This phase audited it and the code it relies on,
fixed every reproducible problem, and documented it. No MCP server or agent
code was written.

### Fixed (each reproduced first, each with a regression test)

1. **`test_cart_state.py::test_consumed_and_other_users_confirmations_are_untouched`**:
   the fixture set `consumed_at = now` but let `created_at` default at
   flush time, a few µs later on Linux. The CHECK
   `consumed_at >= created_at` refused it. Windows' ~15 ms clock hid it.
   Fix: `created_at`, `updated_at` and `consumed_at` come from one reading.
   **No constraint weakened.**
2. **`test_migrations.py::test_head_creates_every_model_table_and_the_triggers`**:
   expected 15 tables; head has 16 (`idempotency_records`). It now checks
   the 16 tables **by name**, plus the model and trigger checks as before.
3. **A real `500` in the cart (found by the audit):** a confirmation whose
   `created_at` was slightly later than the request's clock reading (NTP
   step back, or another worker whose clock runs ahead) made the
   invalidation UPDATE break `invalidated_at >= created_at`. **Every** cart
   change of that user then failed until the clock caught up. Now
   `invalidated_at` is the later of the two times (SQL `CASE`); the
   constraint is unchanged (D-050).
4. **The backend refused to start with the documented `.env`:**
   `.env.example` has `LOG_FORMAT=` ("leave empty"), and `""` was neither
   `text` nor `json`. README step 1 copies that file. An empty value now
   means "automatic"; `xml` is still refused.
5. **`.env.example` lacked the five cart settings** (tax, three delivery
   fee settings, idempotency TTL). Added; a test now checks that every
   setting is documented and that the file loads with the code defaults.
6. **Stale phase numbers** in code comments (MCP said Phase 6, agent Phase 7,
   Gemini model "Phase 5") and in the docs.

### Audited (actual code read, then attacked with tests)

- **Atomicity:** one transaction per change; any refusal rolls everything
  back (replace is all-or-nothing, tested for 7 refusal kinds).
- **Concurrency:** the cart row is locked first (PostgreSQL
  `FOR UPDATE`, SQLite write lock); races are retried, then
  `409 cart_conflict`. Parallel tests pass on SQLite **and** PostgreSQL.
  Limitation: the profile is read, not locked (D-049), so `place_order`
  must re-check everything.
- **Isolation:** item ids resolve only inside the caller's active cart;
  idempotency keys are per user.
- **Idempotency, versions, confirmations:** replay inside the lock; version
  exactly +1 per change (also within one clock tick), unchanged on replay
  or refusal; open confirmations invalidated, consumed ones untouched.
- **Guardrails cannot be bypassed** (new `test_cart_guardrails.py`, 27
  tests): after each of 6 rule changes (dish withdrawn, restaurant stops
  orders, city move, becomes Jain, new allergy, lower budget), each of 3 ways
  to add more (`delta`, absolute `quantity`, replacing the dish with itself)
  is refused and changes nothing; decreasing always works; merges cannot
  pass 50; query parameters cannot override rules.
- **Docs written for what the code already did:** D-043 to D-049 (the code
  cited them, `DECISIONS.md` stopped at D-042) and the cart section of
  `API_CONTRACT.md` (it had none).

### The 40 official intents vs the policies (D-051, **Open**)

Measured on the official data, through the real cart (new
`test_official_intent_policies.py`, 7 tests). Nothing was relaxed.

| | Finding |
|---|---|
| A | Opening hours on: **0 of 40** intents can order 02:00–10:00 IST; 21 of 40 (Bengaluru, Delhi, Pune) 23:00–02:00; all 40 from 10:00 to 23:00 |
| B | Intent 5 (₹400 budget, 10 portions, expects the ₹2,000 second confirmation): the hard budget refuses first; even the cheapest safe Pune dish ×10 is over ₹400; no veg biryani in Pune |
| C | Text budgets ("under 300") have no code-level cap: 39 of 40 intents have `budget: null` |
| D | Payable total (GST + ≥ ₹25 delivery) vs `max_total`: intent 20 has 21 dishes by food price, **0** by payable total; 13: 86 → 13; 27: 109 → 27 |
| E | `add_to_cart("D0001")` with the sample eval token (Gurugram → Delhi): `outside_delivery_city` |
| F | Search caps the dish price at the budget; the cart caps the payable total |

Recommendations are in D-051.

### Verified (actually run)

| Check | Result |
|---|---|
| Baseline before changes (SQLite, dataset present) | 1,252 passed, **1 failed** (migration); the cart-state failure reproduced only with a strictly-increasing clock |
| `pytest --cov`, SQLite, `REQUIRE_DATASET=1`, final | **1,295 passed, 0 failed, 0 skipped** (1,253 + 42 new); coverage 98% |
| `pytest`, **PostgreSQL 16.9** (local throwaway cluster), `REQUIRE_DATASET=1`, final | **1,295 passed, 0 failed, 0 skipped** |
| Full suite under the strictly-increasing clock, SQLite and PostgreSQL | 1,295 passed on both |
| `ruff check`, `ruff format --check` | clean (146 files) |
| `alembic upgrade head` → `check` → `downgrade base` → `upgrade head` → seed ×2 (scratch SQLite and PostgreSQL) | OK at `c4d7d33d632a`; no new operations; 2nd seed changes nothing |
| Each new regression test with its fix switched off | fails (the exact CHECK), passes with the fix |
| Live server (scratch DB, port 8001) + documented PowerShell | works; at 02:00 IST every add is `restaurant_closed` (finding A, live) |

### Not verified

- **PostgreSQL 17** (CI/production): 16.9 locally only. CI has never run.
- **Frontend:** unchanged; its checks were not re-run.
- **Your running dev server** (`uvicorn --reload` on port 8000, started
  01:35 IST): its `backend/twiggy_dev.db` was **empty, with no tables**, so
  its API calls fail until you migrate and seed (commands in the report). It
  was left untouched.

### Known limitations

- The profile is not locked during a cart write (D-049); `place_order`
  must re-check every rule.
- Windows PowerShell 5.1 shows `₹` as `â¹` (it decodes charset-less JSON
  as ISO-8859-1). Data is correct; documented workaround in
  `API_CONTRACT.md`. Server-side option: send
  `application/json; charset=utf-8` (a header change on every endpoint,
  not made without your approval).
- A no-op change (setting the same quantity) still counts as a change
  (version +1, confirmations invalidated). Conservative, documented.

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
- ~~On SQLite, two sign-ups with the same email at exactly the same moment can
  give the loser a `500 database is locked` instead of `409`.~~ Fixed in
  Phase 9 (D-066).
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
2. ~~`mcp` 2.x and `google-genai` 3.x are new major versions.~~ Done: `mcp`
   was read from its source before Phase 7, `google-genai` was removed (D-062).
3. **Python 3.12 is not installed system-wide.** The project venv uses a
   `uv`-managed Python 3.12.13, which is enough to work. Option B in the README
   needs a system install.
4. **Docker is not installed,** so PostgreSQL and the images are verified
   only by CI.
5. **No GitHub remote yet,** so CI has never actually run.
6. **AI quota (blocks Phase 10):** Groq's free plan is too small and too slow
   for judging and for the evaluation (D-062). In Phase 9 one reply took 84 s,
   and a few conversations used up the quota. Decide on a paid plan or another
   key before then.
7. **Hosting choice is undecided** (D-006). It must stay live until
   31 Jan 2027 at no cost unless you approve spending.
8. **Time:** the deadline is 27 Dec 2026, 11:59 PM IST (4 days) and 3 phases
   remain (10 to 12).
9. ~~The frontend bundle is 478 kB.~~ Split in Phase 9: every page is
   downloaded when it is first opened.
10. **Dataset design questions for later phases:**
    - ~~Is the default budget a hard limit, or can an explicit order (intent 5)
      exceed it after confirmation?~~ Hard, with an explicit per-order
      authorization (D-053, Phase 6B).
    - ~~Should opening hours be enforced against IST time?~~ Yes, by
      default (D-040); the deployed value is still to confirm.
    - ~~Confirm Gurugram → Delhi~~: accepted in Phase 4 (D-016).
    - ~~What travel speed should the ETA use?~~ 20 km/h straight-line,
      configurable (D-039).
    - ~~Taxes and delivery fee~~: 5% GST + distance fee, configurable
      (D-044). Whether the grader compares food or payable total: **D-051**.
11. **Local PostgreSQL is 16.x, CI is 17.12.** Phases 3–5 used 16.2 from a
    scratch `pgserver`; Phase 6A used a throwaway 16.9 cluster (the binaries
    of the PostgreSQL installed on this PC, its own data folder and port
    55433; your PostgreSQL service and its data were not touched). It is
    stopped.
12. **Dataset licence unknown.** Not redistributed; if the organisers publish
    terms that allow it, D-013 can be revisited.
13. **Deployment notes from Phases 4–5** (for the deployment phase):
    - set a strong `JWT_SECRET`;
    - set `FORWARDED_ALLOW_IPS` to the host's proxy, so rate limits see
      real client IPs;
    - run a single worker, or move rate limits to a shared store;
    - decide a clean-up period for eval users;
    - decide `ENFORCE_OPENING_HOURS` (Phase 5): `true` closes most
      restaurants at night IST, including during evaluation runs
      (measured in D-051: no intent can order 02:00–10:00 IST);
    - decide the fee settings (D-044, D-051 D), and do not change them
      while evaluation confirmations are open (they would be refused);
    - `BUDGET_AUTHORIZATION_TTL_SECONDS` (default 1,800 s) and
      `CONFIRMATION_TTL_SECONDS` (300 s) suit an interactive agent; adjust
      only if the evaluation harness is slower.
14. **Git:** Phases 0–3 are committed (`599d771 initial commit`, made by
    you). The Phase 6A working copy (`F:\projects\Twiggy-Genie-main`) has
    **no `.git` folder**, so nothing could be committed or diffed here.
15. ~~**Phase 6B requirements from the audit**~~: done. `place_order`
    re-checks every rule under the cart lock (D-049, D-052) and every row's
    timestamps come from one clock reading or are clamped (D-050).
16. ~~**Phase 7 (MCP) inputs from Phase 6B**~~: done. The second approval is
    the extra tool `confirm_high_value_order`; the budget authorization is
    **not** exposed (D-058, please confirm).
