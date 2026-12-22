# Evaluation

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
