# Governed Analytics Agent

**Question:** does a semantic layer make an AI agent's answers more trustworthy?

A user asks a business question in plain language. Two agents answer it with the same LLM and the same prompt:

- **A, free SQL:** writes its own SQL against the raw tables.
- **B, governed:** can only pick from 10 predefined metrics, with allowed filters, and must say when the data can't answer.

Both are scored on the same 50 questions with known answers, and every result is published, including the mistakes.

> **Synthetic data only.** The tables come from a fictional manufacturer in
> [supply-chain-planning-control-tower](https://github.com/YoussefSaeed1/supply-chain-planning-control-tower).
> No real company's data is used. See `data/SOURCE.md`.

## Status

| Step | State |
|---|---|
| Data loaded into DuckDB | done |
| 50 questions and gold answers locked (`eval/`) | done |
| 10 governed metrics, checked against gold (`semantic/`) | done, 34/34 |
| Agents A and B (`src/gaa/agents.py`), tested with a scripted LLM | done |
| Runs with a free LLM (3 repeats per question) | waiting for a Gemini API key |
| Recorded demo page | not started |

## Run it

```bash
pip install -r requirements.txt
python scripts/compute_gold.py   # recomputes eval/gold_answers.json from the gold SQL
python scripts/check_metrics.py  # each in-scope question answered through the metrics layer vs gold
pip install -r requirements-dev.txt && pytest -q   # agent plumbing, no LLM or key needed
```

Run the eval with a free Gemini key (from Google AI Studio, no billing):

```bash
cp .env.example .env               # then paste the key into .env; .env is git-ignored
python scripts/run_eval.py --provider gemini --model <model-id> --repeats 3
python scripts/summarize.py results/runs/gemini_<model-id>.jsonl
```

`run_eval.py` resumes where it stopped, so it can be re-run after a free-tier limit. A local model works the
same way with `--provider ollama --model <name>`.

## Agents

Both agents get the same LLM, the same instructions and the same business context (`docs/business_logic.md`),
and both must end with a `final_answer` call (answered or declined), so they are graded identically.

- **A, free SQL:** one tool, `run_sql`, limited to a single read-only SELECT. It sees every table's columns.
- **B, governed:** `list_metrics` and `query_metric` only. It cannot write SQL.

Every run saves the full trace: each tool call, its result, the final answer and where the number came from
(the SQL for A; the metric, filters and compiled SQL for B).

## Semantic layer

`semantic/metrics.yaml` defines the 10 metrics: final demand, planned production, plan attainment,
materials in shortage, shortage value (EGP), capacity utilization, over-capacity line-weeks, recommended
purchase value (EGP), overdue PO recommendations and late POs. Each one has a fixed fact table, joins,
filter and the dimensions it may be split or filtered by.

`src/gaa/semantic.py` turns a request (metric, group by, filters) into SQL. It rejects an unknown metric,
a dimension the metric doesn't allow, or a filter value that doesn't exist in the data, and it returns
the SQL it ran with every answer.

The 34/34 check shows the layer computes what the gold SQL says. It says nothing yet about the agents:
that is what the runs are for.
