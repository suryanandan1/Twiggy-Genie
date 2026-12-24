# Twiggy Genie

Phase 10 evaluation is incomplete. The existing evaluation runner's task and
safety scoring has known gaps; its reported success rate and violation count
are not suitable as competition results. See [Evaluation](docs/EVALUATION.md).

An AI-powered food delivery platform built for the **AccioJob India AI Open
2026 — AI Engineer Round 2** challenge. Users order food in natural language,
either through Twiggy's own web agent or through any external MCP-compatible
AI client connected to Twiggy's remote MCP server at `/mcp`.

> **Status: Phase 9 complete (web pages).** Done so far:
> - the backend and frontend start; `/health` and `/ready` work;
> - the official dataset is verified and seeded into a 16-table database;
> - users can register, log in, log out and manage their food profile;
> - `POST /api/eval/token` issues isolated evaluation users;
> - restaurant and dish search, menus, delivery ETA and opening hours
>   (Asia/Kolkata), with the user's diet, allergens and budget enforced;
> - a per-user cart: add, change, replace and remove dishes, with diet,
>   Jain, allergen, quantity, delivery-city, opening-hours and budget rules
>   enforced in the backend, exact pricing (GST + delivery fee), ETA and safe
>   retries (`Idempotency-Key`);
> - simulated orders: preview with a one-time confirmation id, a second
>   confirmation above ₹2,000, placement that re-checks every rule, an
>   explicit per-order budget authorization, history, live tracking
>   (placed → accepted → preparing → out for delivery → delivered) and
>   cancellation. No payment is ever taken.
>
> - a remote MCP server at `/mcp`: 13 tools (all eight required ones) for any
>   MCP client, authenticated per request with the user's bearer token.
>
> - an AI ordering agent (`/api/agent`) in English, Hindi and Hinglish
>   that orders through the same `/mcp` tools, streams its replies, and can
>   never approve an order itself.
>
> - the web pages: accounts, restaurants and menus, cart, checkout, order
>   tracking, and a chat with streamed replies and visible tool calls, for
>   phone, tablet and desktop, light and dark.
>
> The evaluation (Phase 10) comes next; see
> [`docs/PROGRESS.md`](docs/PROGRESS.md). Open questions about the official
> intents are in [`docs/DECISIONS.md`](docs/DECISIONS.md) (D-051).

## What it will do

- Accounts with delivery address, diet, allergens and a default budget (M1)
- Restaurant search, menu filters, distance-based ETA, carts and a simulated
  order lifecycle (M2)
- A real remote MCP server (Streamable HTTP, bearer auth per user) exposing
  eight ordering tools (M3)
- An AI-powered conversational agent that orders through the same MCP
  tools (M4)
- Allergen, diet, budget and prompt-injection protection enforced in backend
  code, plus extra confirmation above ₹2,000 (M5)
- A reproducible evaluation script over the official sample intents (M6)

## Repository layout

```
backend/      FastAPI app (Python 3.12), Alembic migrations, pytest suites
frontend/     React + Vite + TypeScript + Material UI, Vitest and Playwright suites
data/         official dataset (raw/, downloaded) and generated files (processed/)
evals/        evaluation results (evaluation phase)
docs/         progress, decisions, walkthrough, API contract, testing, evaluation
scripts/      check.ps1 (run every check locally), PostgreSQL init script
.github/      CI workflow
```

## Prerequisites

| Tool | Version | Notes |
|---|---|---|
| Python | 3.12 | `uv` can download it for you (see below) |
| Node.js | 22.22+ (24 LTS recommended) | |
| Docker | optional | Only for PostgreSQL or the full container stack |

## Local setup (Windows PowerShell)

Run these from the repository root (`twiggy-genie\`).

### 1. Environment file

```powershell
Copy-Item .env.example .env
```

The defaults work as they are: SQLite database, development secrets. **Never
commit `.env`.** (`.env.local` is read too, and wins.)

For the ordering agent, create a free key at https://console.groq.com, set
`GROQ_API_KEY`, and restart the server. Try it with
`python scripts\agent_chat.py` (in `backend\`, with the virtual environment
active); add `--check` for an automatic check. The free plan allows about 100
model requests a day and is slow when messages follow each other quickly. If
the server does not run on port 8000, set `MCP_INTERNAL_URL` too: the agent
reaches `/mcp` through it.

### 2. Backend

**Option A: with `uv`** (installs Python 3.12 automatically if missing):

```powershell
uv venv backend\.venv --python 3.12
uv pip install --python backend\.venv\Scripts\python.exe -r backend\requirements-dev.txt
```

**Option B: with a normal Python 3.12 install**
(`winget install Python.Python.3.12`):

```powershell
py -3.12 -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
```

Then create the database and start the API:

```powershell
cd backend
.\.venv\Scripts\Activate.ps1   # if blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
alembic upgrade head           # creates/updates backend\twiggy_dev.db (16 tables, 5 migrations)
uvicorn app.main:app --reload  # http://localhost:8000
```

Check it: <http://localhost:8000/health>, <http://localhost:8000/ready>,
and the interactive API docs at <http://localhost:8000/docs>.

**Get the official dataset** (not committed; see
[`docs/DATASET.md`](docs/DATASET.md)):

```powershell
python scripts\fetch_dataset.py      # download (or reuse) + verify checksums + safe extract
python scripts\validate_dataset.py   # readable data-quality report
python scripts\prepare_dataset.py    # canonical files + data\processed\manifest.json
```

If you already have the ZIP: `python scripts\fetch_dataset.py --zip C:\path\to\twiggy_genie_v1.zip`.

**Load the restaurants and dishes into the database** (after
`alembic upgrade head` and `prepare_dataset.py`):

```powershell
python scripts\seed_database.py --dry-run   # show what would change, write nothing
python scripts\seed_database.py             # 120 restaurants, 3,000 dishes
python scripts\seed_database.py             # again: "Already up to date: nothing changed."
```

The seed is safe to repeat: it inserts missing rows, updates changed dataset
values, never deletes anything and never touches users or orders. It
refuses to run on a database that is not migrated, on processed files that
do not match `manifest.json`, and on production without
`--allow-production`. The data model is described in
[`ARCHITECTURE.md`](ARCHITECTURE.md#2d--database-model-phase-3).

**Try the accounts API** (server running, catalogue seeded). Full reference
with curl examples: [`docs/API_CONTRACT.md`](docs/API_CONTRACT.md).

```powershell
# An evaluation user (the challenge's required endpoint)
$body  = @{ diet = "veg"; allergens = @("peanuts"); city = "Gurugram"; budget = 500 } | ConvertTo-Json
$token = (Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/eval/token -ContentType "application/json" -Body $body).token
Invoke-RestMethod -Uri http://localhost:8000/api/profile -Headers @{ Authorization = "Bearer $token" }

# A normal account
$reg = @{ name = "Asha Rao"; email = "asha@example.com"; password = "mango lassi at noon"; city = "Bengaluru" } | ConvertTo-Json
$me  = Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/auth/register -ContentType "application/json" -Body $reg
$me.user
```

Tokens are signed with `JWT_SECRET` from `.env`. The development default is
fine locally; production refuses to start with it.

**Try the catalogue** (no login needed; with a token the profile's diet,
allergens, budget, city and address are applied and cannot be weakened):

```powershell
Invoke-RestMethod http://localhost:8000/api/cities | Select-Object -ExpandProperty items
# Veg, peanut-free, spicy, at most Rs 300 and 30 minutes, in Bengaluru
$q = "city=Bengaluru&diet=veg&exclude_allergens=peanut&min_spice=3&max_price=300&max_eta_minutes=30&sort=eta"
(Invoke-RestMethod "http://localhost:8000/api/dishes?$q").items | Select-Object id, name, price, spice_level, eta_minutes
# The same search as the evaluation user above (its profile adds the rules)
Invoke-RestMethod "http://localhost:8000/api/restaurants/R001/menu" -Headers @{ Authorization = "Bearer $token" }
```

Results depend on the time of day: restaurants are closed outside their
opening hours (Asia/Kolkata) unless `ENFORCE_OPENING_HOURS=false`. ETA =
preparation time + straight-line distance at `DELIVERY_SPEED_KMH` (20 km/h
by default); details in [`docs/API_CONTRACT.md`](docs/API_CONTRACT.md#eta-model).

**Try the cart** (login required; between 10:00 and 23:00 IST most
restaurants are open, outside those hours adds are `409 restaurant_closed`):

```powershell
$auth = @{ Authorization = "Bearer $token" }   # the evaluation user from above (Delhi)
$dish = (Invoke-RestMethod "http://localhost:8000/api/dishes?sort=price&limit=1" -Headers $auth).items[0]
$add  = @{ dish_id = $dish.id; quantity = 2 } | ConvertTo-Json
$cart = Invoke-RestMethod -Method Post http://localhost:8000/api/cart/items -Headers $auth -ContentType "application/json" -Body $add
$cart.pricing | Select-Object subtotal, taxes, delivery_fee, total   # rupees; *_paise fields are exact
$cart.issues; $cart.ready_for_checkout
```

**Then order it** (simulated; nothing is paid or bought):

```powershell
$preview = Invoke-RestMethod -Method Post http://localhost:8000/api/orders/preview -Headers $auth -ContentType "application/json" -Body '{}'
$preview.cart.pricing.total; $preview.stage; $preview.expires_at      # confirm with the user first
$order = Invoke-RestMethod -Method Post http://localhost:8000/api/orders -Headers $auth -ContentType "application/json" -Body (@{ confirmation_id = $preview.confirmation_id } | ConvertTo-Json)
(Invoke-RestMethod "http://localhost:8000/api/orders/$($order.reference)" -Headers $auth).timeline | Format-Table status, occurred_at
```

Orders above ₹2,000 need a second confirmation of the exact amount, and a
cart above the default budget needs an explicit budget authorization
(`PUT /api/cart/budget-authorization`); see
[`docs/API_CONTRACT.md`](docs/API_CONTRACT.md#-orders-phase-6b).

Every rule, error code and the `Idempotency-Key` header are in
[`docs/API_CONTRACT.md`](docs/API_CONTRACT.md#-cart-phase-6-audited-in-phase-6a).
Windows PowerShell 5.1 prints `₹` as `â¹` (a decoding quirk; the data is
correct; see the tip there).

**Use it from an AI client (MCP).** With the backend running:

```powershell
.\.venv\Scripts\python.exe scripts\mcp_smoke.py    # from backend\: calls all eight required tools
```

[`docs/API_CONTRACT.md`](docs/API_CONTRACT.md#try-it-mcp-inspector-powershell)
has the MCP Inspector commands and the configuration for Python, Claude Code
and VS Code.

### 3. Frontend (in a second terminal)

```powershell
cd frontend
npm install
npm run dev                    # http://localhost:5173
```

Open <http://localhost:5173>, create an account, and either browse the
restaurants or tell the genie what you want. The backend must be running, with
the dishes loaded (step 2); the genie also needs `GROQ_API_KEY`. If a page
says that the server cannot be reached, look at the **System status** card at
the bottom of the home page.

Between 23:00 and 10:00 IST nearly all restaurants are closed. To try ordering
at night, start the backend with `ENFORCE_OPENING_HOURS=false` in `.env`.

If the backend runs elsewhere, copy `frontend\.env.example` to
`frontend\.env.local` and change `VITE_API_BASE_URL`; the backend's
`CORS_ORIGINS` must then contain the address of the page.

### 4. Run every check (lint, tests, build), as CI does

```powershell
powershell -ExecutionPolicy Bypass -File scripts\check.ps1
```

Or one at a time:

```powershell
cd backend;  .\.venv\Scripts\python.exe -m pytest          # backend tests
cd frontend; npm test                                      # frontend tests
cd frontend; npx playwright install chromium               # once
cd frontend; npm run test:e2e                              # browser tests (own servers, no key)
```

## Using PostgreSQL locally (optional, needs Docker)

```powershell
docker compose up -d db
```

Then set this in `.env` and run `alembic upgrade head` and `python scripts\seed_database.py` again:

```
DATABASE_URL=postgresql+psycopg://twiggy:twiggy@localhost:5432/twiggy
```

To run the tests against PostgreSQL:
`$env:TEST_DATABASE_URL = "postgresql+psycopg://twiggy:twiggy@localhost:5432/twiggy_test"`

## Full container stack (optional, needs Docker)

```powershell
docker compose up --build
```

Frontend: <http://localhost:8080> · Backend: <http://localhost:8000>

## Documentation

| Document | What it covers |
|---|---|
| [AGENTS.md](AGENTS.md) | Project rules and requirements (source of truth) |
| [ARCHITECTURE.md](ARCHITECTURE.md) | System design and security model |
| [docs/PROGRESS.md](docs/PROGRESS.md) | Phase status, results, open issues |
| [docs/DECISIONS.md](docs/DECISIONS.md) | Architectural decisions and reasons |
| [docs/WALKTHROUGH.md](docs/WALKTHROUGH.md) | Beginner-friendly code tour |
| [docs/API_CONTRACT.md](docs/API_CONTRACT.md) | REST endpoints and MCP tools |
| [docs/DATASET.md](docs/DATASET.md) | Official dataset: schema, quality, policies |
| [docs/TESTING.md](docs/TESTING.md) | Test strategy, commands and results |
| [docs/EVALUATION.md](docs/EVALUATION.md) | Evaluation method and results |

## Safety note

This is a simulated platform. It never makes real payments or real food
purchases. Secrets (JWT secret, Groq API key) live only in the backend's
environment and are never sent to the browser.
