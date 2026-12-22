# Twiggy Genie

An AI-powered food delivery platform built for the **AccioJob India AI Open
2026 — AI Engineer Round 2** challenge. Users order food in natural language,
either through Twiggy's own web agent or through any external MCP-compatible
AI client connected to Twiggy's remote MCP server at `/mcp`.

> **Status: Phase 5 complete (catalogue search and ETA).** Done so far:
> - the backend and frontend start; `/health` and `/ready` work;
> - the official dataset is verified and seeded into a 15-table database;
> - users can register, log in, log out and manage their food profile;
> - `POST /api/eval/token` issues isolated evaluation users;
> - restaurant and dish search, menus, delivery ETA and opening hours
>   (Asia/Kolkata), with the user's diet, allergens and budget enforced.
>
> Carts and ordering, MCP and the agent arrive in later phases; see
> [`docs/PROGRESS.md`](docs/PROGRESS.md).

## What it will do

- Accounts with delivery address, diet, allergens and a default budget (M1)
- Restaurant search, menu filters, distance-based ETA, carts and a simulated
  order lifecycle (M2)
- A real remote MCP server (Streamable HTTP, bearer auth per user) exposing
  eight ordering tools (M3)
- A Gemini-powered conversational agent that orders through the same MCP
  tools (M4)
- Allergen, diet, budget and prompt-injection protection enforced in backend
  code, plus extra confirmation above ₹2,000 (M5)
- A reproducible evaluation script over the official sample intents (M6)

## Repository layout

```
backend/      FastAPI app (Python 3.12), Alembic migrations, pytest suites
frontend/     React + Vite + TypeScript + Material UI, Vitest suites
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
commit `.env`.**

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
alembic upgrade head           # creates/updates backend\twiggy_dev.db (15 tables, 2 migrations)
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

### 3. Frontend (in a second terminal)

```powershell
cd frontend
npm install
npm run dev                    # http://localhost:5173
```

The landing page shows a live **System status** card that calls `/health`
and `/ready`.

### 4. Run every check (lint, tests, build), as CI does

```powershell
powershell -ExecutionPolicy Bypass -File scripts\check.ps1
```

Or one at a time:

```powershell
cd backend;  .\.venv\Scripts\python.exe -m pytest          # backend tests
cd frontend; npm test                                      # frontend tests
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
purchases. Secrets (JWT secret, Gemini API key) live only in the backend's
environment and are never sent to the browser.
