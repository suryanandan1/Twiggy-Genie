# Evaluation

## Phase 10 review (2026-12-24; incomplete)

The existing runner is a prototype, not a reliable M6 evaluator. Its scorer
does not check all expected outcomes, and it cannot establish all diet,
allergen, budget, injection, and confirmation violations from the data it
currently inspects. Do not use its reported success rate or violation count
as a competition result. It also assumes a model and price instead of
verifying the running server's configuration, and does not reliably follow
multiple confirmation steps. No real Groq intent evaluations were executed
in this review: no Groq API key was available in the environment.

The CSV export previously raised an exception because result records contain
fields outside the CSV columns. The export now ignores those extra fields;
the full records remain in the JSON report. An offline connection-failure
smoke run produced JSON, CSV and Markdown, but is not an intent evaluation.

The provider's [model list](https://console.groq.com/docs/models) lists
`qwen/qwen3.8-27b` at $0.80 per million input tokens and $4.00 per million
output tokens. These are list prices, not evidence of actual charges, and
must only be applied when the running model and token usage are known.

### Initial source review, not a complete verification

The dataset README was inspected; the original full competition problem
statement is not present in this repository, so its requirements could not
be independently compared with the project brief in `AGENTS.md`.

- M1 and M2: account, profile, catalogue, cart and order services exist;
  isolation and all required flows have not been fully audited in this review.
- M3: `app/mcp_server/server.py` uses the official SDK and identifies `/mcp`;
  the registry includes all eight mandatory tool names and Pydantic input and
  output schemas. Live authentication and each tool remain to be verified.
- M4: `app/agent/llm.py` uses Groq streaming and manual tool calls. The agent
  gateway uses the official MCP client. End-to-end conversation is unverified.
- M5: checkout contains backend checks and binds confirmations to snapshots
  of cart and profile data. Comprehensive adversarial validation is pending.
- M6: the current scorer is incomplete, as explained above; 25 real
  end-to-end evaluations have not been completed.
- The `POST /api/eval/token` route delegates to an evaluation-user service;
  the complete contract and its bearer interoperability remain to be verified.

The Groq adapter limits 429 retries and reads numeric `Retry-After`, but a
timeout immediately fails; bounded timeout retries, other provider retry
instructions and malformed/incomplete streams still need review and tests.

> **Status: not started (Phase 0).** No evaluation has been run. Every number
> in this file will come from an actual, reproducible run (rule 11).

## Requirement (M6)

A reproducible evaluation script that runs **at least 25 official sample
intents end to end** and reports:

- actual task success rate
- constraint violations
- average tool calls
- latency
- cost

## Planned method

1. For each official intent, call `POST /api/eval/token` with the intent's
   profile (diet, allergens, city, budget) to get a fresh, isolated user.
2. Run the intent through the real agent and MCP tools, with no mocked LLM
   responses.
3. Record every tool call, the token usage reported by the model, and
   wall-clock latency.
4. Score each run automatically from database state and tool traces.

## Metric definitions (draft, finalised in the evaluation phase)

| Metric | Definition |
|---|---|
| Task success rate | Intents whose final order meets the intent's goal ÷ total intents |
| Constraint violations | Count of orders or carts that break a diet, allergen or budget rule, or that were placed without valid confirmation |
| Average tool calls | Total MCP tool calls ÷ intents |
| Latency | Per-intent wall-clock time, reported as mean and p95 |
| Cost | Token usage reported by the model API × the configured per-token price (the price is a setting, not hardcoded) |

## Inputs

The **40 official sample intents** ship with the dataset
(`data/raw/twiggy_genie_v1/intents.json`, downloaded by
`backend/scripts/fetch_dataset.py`; not committed, see D-013). Their
normalised form is `data/processed/intents.json`. Each has a `profile`
(diet, allergens, city, optional budget), a `text` and an `expect` object.
The eight `expect` keys and what the data allows for each intent are
analysed in `docs/DATASET.md` section 8. The evaluation itself is a later phase.

## Results

None yet.
