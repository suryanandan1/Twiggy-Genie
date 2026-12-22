# Evaluations

The M6 evaluation runs the official sample intents end to end against the real
agent and MCP tools. See `docs/EVALUATION.md` for the method and metrics.

- `results/`: summaries of real evaluation runs, one file per run, named
  with the run date. Numbers are only ever copied from actual runs.

Status: not started (evaluation phase). The 40 official sample intents are in the
dataset (`data/raw/twiggy_genie_v1/intents.json`, downloaded by
`backend/scripts/fetch_dataset.py`, not committed). Their normalised form is
`data/processed/intents.json`. `docs/DATASET.md` section 8 analyses them.
