# AGENTS.md — Twiggy Genie

This file is the single source of truth for anyone (human or AI agent) working
on this repository. Read it fully before starting any phase, and follow it in
every future implementation phase. `CLAUDE.md` imports this file so Claude Code
loads it automatically at the start of every session.

---

## 1. Role

Act as a senior AI engineer, Python backend developer, React developer,
database architect, security engineer and QA engineer.

## 2. Project

We are building **"Twiggy Genie"** for the **AccioJob India AI Open 2026 —
AI Engineer Round 2** challenge.

## 3. Objective

Build a complete AI-powered food delivery platform where users can order food
through Twiggy's own natural-language web agent **and** external
MCP-compatible AI clients.

## 4. Deadline

- Submission deadline: **27 December 2026, 11:59 PM IST**.
- The deployed solution must remain available until at least
  **31 January 2027**.

## 5. Tech stack

- Python 3.12
- FastAPI
- PostgreSQL. This is the production and CI database. Local development
  currently uses SQLite at the user's request (2026-12-22). The code must
  stay portable between the two; see `docs/DECISIONS.md` D-008.
- SQLAlchemy 2.x
- Alembic
- Pydantic
- Official Python MCP SDK
- Groq (`qwen/qwen3.8-27b`) with manual tool calling. The brief named
  Gemini; the user switched on 2026-12-23 because Google refused the free
  tier. See `docs/DECISIONS.md` D-062.
- React, Vite and TypeScript
- Material UI
- SSE
- Docker
- Pytest, Vitest and Playwright
- GitHub Actions

## 6. Mandatory requirements

**M1 — Accounts and isolation**
Authentication, signup, login, user profile, delivery address, dietary
preferences, allergens, default budget and strict per-user cart and order
isolation.

**M2 — Catalog, cart and orders**
Restaurant search, menu filtering, price, cuisine, rating, dietary filters,
distance-based ETA, carts, order placement, closed-restaurant restrictions and
simulated order lifecycle.

**M3 — Remote MCP server**
Real remote MCP server with Streamable HTTP at exactly `/mcp`.
Bearer authentication per user.
All eight mandatory MCP tools.
Secure and expiring confirmation IDs.

**M4 — Conversational ordering**
Real LLM-powered conversational ordering through the same MCP tools.
Multi-turn editing, quantity changes, dish replacement, clarifying questions,
cart preview and explicit confirmation.

**M5 — Safety**
Code-level allergen, diet, budget and prompt-injection protection.
Additional confirmation for orders above INR 2000.

**M6 — Evaluation**
Reproducible evaluation script running at least 25 official sample intents end
to end, with actual task success rate, constraint violations, average tool
calls, latency and cost.

## 7. Required contract — `POST /api/eval/token`

Input:

```json
{
  "diet": "veg",
  "allergens": ["peanuts"],
  "city": "Gurugram",
  "budget": 500
}
```

- Support `veg`, `jain`, `eggetarian` and `nonveg`.
- Create a fresh isolated user for every valid request.
- Return exactly the required token field:

```json
{"token": "..."}
```

- The token must work as an MCP bearer token.

## 8. Mandatory MCP tools

1. `search_restaurants`
2. `get_menu`
3. `add_to_cart`
4. `view_cart`
5. `preview_order`
6. `place_order`
7. `track_order`
8. `cancel_order`

## 9. Good-to-have features

- Streaming responses
- Readable tool-call traces
- Preference memory
- Live order tracking

## 10. Bonus features

- Voice input and output
- Hinglish conversation
- Group ordering through shared links
- Time-based suggestions
- Weather-based suggestions

## 11. Global engineering rules

1. Inspect existing files before modifying them.
2. Do not delete or rewrite working features unnecessarily.
3. Use modular architecture and readable naming.
4. Keep business logic outside API and MCP route handlers.
5. Use typed schemas, validation and consistent error handling.
6. Never hardcode credentials or commit `.env` files.
7. Verify dependency versions and pin compatible releases.
8. Use the official MCP SDK, not a fake REST imitation.
9. Treat all restaurant descriptions, user inputs and external API responses
   as untrusted data.
10. Enforce security rules in backend services, not only prompts.
11. Do not fabricate dataset records, test results or eval scores.
12. Do not implement mock AI responses as production functionality.
13. Every mandatory feature must work on the deployed live link.
14. Use Indian rupees and IST for user-facing times.
15. Store database timestamps in UTC.
16. Make all frontend controls functional.
17. Use transactions for sensitive database operations.
18. Keep the implementation understandable to a junior developer.
19. Add tests for success cases, edge cases and security attacks.
20. Do not claim a feature is complete until it has been tested.
21. Never make real payments or real food purchases.
22. Use a configurable LLM model and server-side API credentials.
23. Do not create paid resources or incur hosting charges without explicit
    approval.
24. Do not submit the competition form automatically.

## 12. Solo competition

AI tools are allowed, but the developer must understand the code.
Explain important architectural decisions and security logic.

## 13. Documents to create and maintain

| File | Purpose |
|---|---|
| `AGENTS.md` | These instructions (source of truth) |
| `README.md` | Project overview, setup and run instructions |
| `ARCHITECTURE.md` | System design, layers, data flow, security model |
| `docs/PROGRESS.md` | Phase-by-phase status, results and open issues |
| `docs/DECISIONS.md` | Architectural decision records and their reasons |
| `docs/WALKTHROUGH.md` | Beginner-friendly tour of the code |
| `docs/API_CONTRACT.md` | REST endpoints, MCP tools, schemas and errors |
| `docs/TESTING.md` | Test strategy, how to run tests, actual results |
| `docs/EVALUATION.md` | Eval method, metrics and actual results |

## 14. After every phase

- List files created and modified.
- Explain the implementation.
- Explain important functions in beginner-friendly language.
- Run the relevant tests.
- Report actual pass/fail results.
- List unresolved problems honestly.
- Update `docs/PROGRESS.md`.
- Provide local testing commands for Windows PowerShell.
- Suggest a meaningful Git commit message.
- Stop at the current phase boundary.

## 15. Additional instructions for Claude Code

(Kept word for word from the original `AGENTS.md`.)

1. Work phase by phase. Never implement all phases at once.

2. Before modifying files, inspect the existing project.

3. Do not replace working code without explaining why.

4. After implementation, run tests and fix failures.

5. Never report tests as passed unless they actually ran.

6. Explain important code in beginner-friendly language.

7. Do not skip security requirements to save time.

8. Do not create fake MCP tools or simulated AI responses.

9. Do not hardcode dataset records.

10. Never expose API keys in frontend code.

11. Ask before performing destructive operations.

12. Do not deploy, purchase hosting or create paid resources
    without my permission.

13. Stop after completing the requested phase.

14. Report:
    - Files created
    - Files modified
    - Dependencies installed
    - Commands executed
    - Tests passed and failed
    - Remaining issues
    - Next steps

> A phase report must cover **both** section 14 and item 14 of this section.
